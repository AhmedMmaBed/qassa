"""The KUW1 management app: workspaces from permissions, alerts for the right people only, and the person's own devices."""
import json
import uuid
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal as D
from io import BytesIO
from urllib.error import HTTPError

import pytest
from django.contrib.sessions.models import Session
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import OutboxEvent
from apps.core.services.infra import process_outbox
from apps.features.models import Feature, TenantFeature
from apps.features.workspaces import ITEMS, WORKSPACES, offered
from apps.identity.models import AppDevice, TrustedDevice
from apps.inventory.models import PurchaseRequest, StockTask, Warehouse
from apps.notifications import alerts, push
from apps.notifications.models import Alert, AlertRead
from apps.pos.models import CashSession
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Membership
from apps.tenancy.permissions_catalog import ALL, ROLE_TEMPLATES
from tests.conftest import add_member, make_company
from tests.test_retail_handheld import code, limited, second_branch, shop  # noqa: F401
from tests.test_retail_products import API, client_for, product
from tests.test_retail_products import shop as base_shop  # noqa: F401


def ask_for_goods(branch, by, n=1):
    return PurchaseRequest.objects.create(branch=branch, number=f"PR-{n}", created_by=by)


def kinds(c, path="alerts"):
    r = c.get(API + path)
    assert r.status_code == 200, r.content
    return [a["kind"] for a in r.json()["results"]]


# ---------- workspaces ----------
def names(perms, company=("management_app", "pda", "purchasing"), branch=("management_app", "pda")):
    return [w["code"] for w in offered(set(perms), company=set(company), branch=set(branch))]


def test_workspaces_follow_permissions_and_features():
    t = {k: v["permissions"] for k, v in ROLE_TEMPLATES.items()}
    assert names(t["owner"])[0] == "owner" and "inventory" in names(t["owner"])
    assert names(t["branch_manager"]) == ["manager", "inventory"]
    assert names(t["accountant"]) == ["accounting"]
    assert names(t["inventory_officer"]) == ["inventory"]
    assert names(t["cashier"]) == ["reception", "inventory"]
    assert names(t["service_provider"], company=("management_app",), branch=("management_app",)) == []            # appointments are off here
    assert names(t["service_provider"], branch=("management_app", "appointments")) == ["reception"]
    assert names(ALL, company=(), branch=()) == []                                  # the plan has neither
    assert "inventory" not in names(ALL, branch=("management_app",))                # handhelds off at this branch
    # nobody loses what the app showed before there were workspaces: the day for whoever sees invoices, decisions, stock work
    for perms in t.values():
        items = {i for w in offered(set(perms), company={"management_app", "pda"}, branch={"pda"}) for i in w["items"]}
        assert ("day" in items) == ("pos.invoices.view" in perms)
        assert ("stock_work" in items) == ("inventory.view" in perms)


def test_money_screens_follow_the_books():
    def items(perms, company=("management_app", "purchasing", "purchase_orders")):
        return {i for w in offered(set(perms), company=set(company), branch=set(company)) for i in w["items"]}
    money = {"treasury", "expenses", "settlements", "statements"}
    t = {k: v["permissions"] for k, v in ROLE_TEMPLATES.items()}
    assert money | {"buying"} <= items(t["owner"]) and money <= items(t["accountant"])
    assert not (money | {"buying"}) & items(t["cashier"]) and not money & items(t["inventory_officer"])
    for perms in t.values():
        assert not {"expenses", "settlements", "statements"} & items(perms) or "accounting.view" in perms
    assert "buying" not in items(ALL, ("management_app", "purchasing"))           # orders are not in the plan
    assert not money & items(ALL, ("pda",))


def test_the_registry_only_names_real_permissions_and_features(db):
    from apps.features.catalogue import FEATURES
    features = {f[0] if isinstance(f, tuple) else f for f in FEATURES} | set(Feature.objects.values_list("code", flat=True))
    for i in ITEMS.values():
        assert set(i.any_of) | set(i.also) <= ALL and i.feature in features
    assert all(set(w.items) <= set(ITEMS) and set(w.all_of) <= ALL for w in WORKSPACES)
    for k in alerts.KINDS.values():
        assert set(k.any_of) <= ALL and set(k.features) <= features


def test_workspaces_at_a_branch(shop):  # noqa: F811
    t, owner, branch = shop
    c = client_for(owner, t)
    assert [w["code"] for w in c.get(API + f"workspaces?branch_id={branch.id}").json()["workspaces"]] == ["owner", "inventory"]
    TenantFeature.objects.filter(tenant=t, feature__code="management_app").update(enabled=False)
    assert [w["code"] for w in c.get(API + f"workspaces?branch_id={branch.id}").json()["workspaces"]] == ["inventory"]
    other = second_branch()
    m = add_member(t, "one@shop.test", "branch_manager", branch)
    assert client_for(m, t).get(API + f"workspaces?branch_id={other.id}").status_code == 403


# ---------- alerts ----------
def test_a_request_is_told_once_to_those_who_decide_and_settles(shop):  # noqa: F811
    t, owner, branch = shop
    clerk = add_member(t, "clerk@shop.test", "inventory_officer", branch)
    r = ask_for_goods(branch, clerk)
    assert alerts.scan() == 1 and alerts.scan() == 0
    c = client_for(owner, t)
    body = c.get(API + "alerts").json()
    assert body["unread"] == 1 and body["results"][0]["kind"] == "approval.request" and body["results"][0]["object_id"] == r.id
    assert kinds(client_for(clerk, t)) == []                                          # may not decide
    PurchaseRequest.objects.filter(id=r.id).update(status="approved")
    alerts.scan()
    body = c.get(API + "alerts").json()
    assert body["unread"] == 0 and body["results"][0]["settled"] is True


def test_alerts_are_the_same_documents_as_the_approvals_screen(shop):  # noqa: F811
    t, owner, branch = shop
    clerk = add_member(t, "clerk@shop.test", "inventory_officer", branch)
    ask_for_goods(branch, clerk, 1)
    CashSession.objects.create(branch=branch, opened_by=clerk, closed_by=clerk, status="closed", variance="-1.500", variance_status="pending", closed_at=timezone.now(), opening_float="0")
    alerts.scan()
    c = client_for(owner, t)
    screen = {(f"approval.{a['kind']}", a["id"]) for a in c.get(API + "manage/approvals").json()}
    told = {(a["kind"], a["object_id"]) for a in c.get(API + "alerts").json()["results"]}
    assert screen == told and len(told) == 2
    assert "1.5" not in json.dumps([{**a.data, "at": ""} for a in Alert.objects.all()])  # no amounts, ever ("at" may hold any digits)


def test_branches_places_and_own_work(shop):  # noqa: F811
    t, owner, branch = shop
    other, mine = second_branch(), Warehouse.objects.create(branch=branch, name="Mine")
    manager = add_member(t, "m@shop.test", "branch_manager", branch)
    Membership.objects.filter(user=manager).update(extra_permissions=["inventory.order.approve"])
    ask_for_goods(other, owner, 1)
    ask_for_goods(branch, manager, 2)
    alerts.scan()
    assert kinds(client_for(manager, t)) == []                # another branch's, and their own
    assert kinds(client_for(owner, t)) == ["approval.request"]     # not their own either
    w = limited(t, "w@shop.test", branch, [mine.id])
    base = dict(tenant_id=t.id, kind="approval.count", severity="action", branch=branch)
    Alert.objects.create(**base, place=0, dedupe_key="floor")
    Alert.objects.create(**base, place=mine.id, dedupe_key="mine")
    rows = Alert.objects.filter(dedupe_key="mine").values_list("id", flat=True)
    assert [a["id"] for a in client_for(w, t).get(API + "alerts").json()["results"]] == list(rows)


def test_another_company_sees_nothing_and_cannot_mark(shop):  # noqa: F811
    t, owner, branch = shop
    ask_for_goods(branch, add_member(t, "clerk@shop.test", "inventory_officer", branch))
    alerts.scan()
    a = Alert.objects.get()
    with tenant_context(None):
        t2, _, _ = make_company("Other", "owner@other.test")
    TenantFeature.objects.update_or_create(tenant=t2, feature=Feature.objects.get(code="management_app"), defaults={"enabled": True})
    owner2 = Membership.objects.get(tenant=t2).user
    c2 = client_for(owner2, t2)
    assert kinds(c2) == []
    assert c2.post(API + "alerts/read", {"ids": [a.id]}, format="json").status_code == 200
    assert not AlertRead.unscoped.exists()
    assert client_for(owner2, t).get(API + "alerts").status_code == 403


def test_a_taken_permission_takes_the_alerts_away(shop):  # noqa: F811
    t, owner, branch = shop
    m = add_member(t, "m@shop.test", "finance_manager")
    ask_for_goods(branch, owner)
    alerts.scan()
    c = client_for(m, t)
    assert kinds(c) == ["approval.request"]
    Membership.objects.filter(user=m).update(denied_permissions=["inventory.order.approve"])
    assert kinds(c) == []
    Membership.objects.filter(user=m).update(denied_permissions=[])
    TenantFeature.objects.filter(tenant=t, feature__code="management_app").update(enabled=False)
    assert kinds(c) == []


def test_reading_muting_and_tasks_for_one_person(shop):  # noqa: F811
    t, owner, branch = shop
    a, b = (add_member(t, f"{n}@shop.test", "inventory_officer", branch) for n in "ab")
    StockTask.objects.create(branch=branch, kind="other", title="Shelf 4", assigned_to=Membership.objects.get(user=a), created_by=owner)
    alerts.scan()
    ca = client_for(a, t)
    assert kinds(ca) == ["task.mine"] and kinds(client_for(b, t)) == [] and kinds(client_for(owner, t)) == []
    assert ca.get(API + "alerts/unread").json() == {"unread": 1}
    assert ca.post(API + "alerts/read", {}, format="json").json() == {"unread": 0}
    assert ca.get(API + "alerts").json()["results"][0]["read"] is True
    assert ca.patch(API + "alerts/preferences", {"muted": ["task.mine"]}, format="json").json()["muted"] == ["task.mine"]
    assert kinds(ca) == []
    assert ca.patch(API + "alerts/preferences", {"muted": ["nonsense"]}, format="json").status_code == 400


def test_the_morning(shop):  # noqa: F811
    t, owner, branch = shop
    product(owner, name="Low", qty=2, branch=branch, reorder_level="5")
    assert alerts.daily() == 1 and alerts.daily() == 0
    assert client_for(owner, t).get(API + "alerts").json()["results"][0]["data"] == {"count": 1}
    Alert.objects.update(created_at=timezone.now() - timedelta(days=61))
    old = Alert.objects.get().id
    alerts.daily()
    assert not Alert.objects.filter(id=old).exists()


# ---------- the phone's own notifications ----------
@pytest.fixture
def fcm(settings, monkeypatch):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    settings.QASSA = {**settings.QASSA, "FCM_SERVICE_ACCOUNT": json.dumps({"project_id": "p", "client_email": "x@p.test", "private_key": pem})}
    push._token.update(value="", until=0)
    sent, gone = [], set()

    def fake(url, body, headers):
        if "oauth2" in url:
            return {"access_token": "at", "expires_in": 3600}
        m = json.loads(body)["message"]
        if m["token"] in gone:
            raise HTTPError(url, 404, "gone", {}, BytesIO(b""))
        sent.append(m)
        return {}
    monkeypatch.setattr(push, "_post", fake)
    return sent, gone


def device(user, token, **kw):
    return AppDevice.objects.create(user=user, app="kuw1", install_id=uuid.uuid4().hex, push_token=token, last_seen_at=timezone.now(), **kw)


def test_push_goes_to_the_right_people_without_figures(shop, fcm):  # noqa: F811
    sent, gone = fcm
    t, owner, branch = shop
    clerk = add_member(t, "clerk@shop.test", "inventory_officer", branch)
    finance = add_member(t, "f@shop.test", "finance_manager")
    device(owner, "tok-owner"), device(clerk, "tok-clerk"), device(finance, "tok-gone")
    gone.add("tok-gone")
    ask_for_goods(branch, clerk)
    alerts.scan()
    process_outbox()
    assert [m["token"] for m in sent] == ["tok-owner"]
    assert "PR-1" not in json.dumps(sent) and sent[0]["notification"]["title"] == t.name
    assert AppDevice.objects.get(user=finance).push_token == ""       # Firebase no longer knows it
    alerts.scan()
    process_outbox()
    assert len(sent) == 1


def test_push_is_off_without_the_account_and_for_what_was_decided(shop, fcm, settings):  # noqa: F811
    sent, _ = fcm
    t, owner, branch = shop
    device(owner, "tok")
    clerk = add_member(t, "clerk@shop.test", "inventory_officer", branch)
    r = ask_for_goods(branch, clerk)
    alerts.scan()
    PurchaseRequest.objects.filter(id=r.id).update(status="rejected")
    alerts.scan()
    process_outbox()
    assert sent == []
    settings.QASSA = {**settings.QASSA, "FCM_SERVICE_ACCOUNT": ""}
    before = OutboxEvent.objects.filter(topic="push.alert").count()
    ask_for_goods(branch, clerk, 2)
    alerts.scan()
    assert OutboxEvent.objects.filter(topic="push.alert").count() == before
    assert client_for(owner, t).get(API + "alerts/unread").json() == {"unread": 1}    # the app's own list does not need it


# ---------- devices ----------
def signed_in(user, password="Staff-Pass-2026!"):
    c = APIClient()
    assert c.post(API + "auth/login", {"email": user.email, "password": password}, format="json").status_code == 200
    return c


def body(**kw):
    return {"app": "kuw1", "install_id": uuid.uuid4().hex, "platform": "android", "name": "Phone", "app_version": "1.1.0", **kw}


@pytest.fixture
def person(company_a):
    return add_member(company_a[0], "p@mykids.test", "branch_manager")


def test_a_device_is_listed_and_signed_out_from_another(person):
    a, b = signed_in(person), signed_in(person)
    lost = body(push_token="tok-1")
    raw = "secret"
    from apps.identity.services import second_factor as f2
    td = TrustedDevice.objects.create(user=person, token_hash=f2._hash(raw), expires_at=timezone.now() + timedelta(days=9))
    a.cookies[f2.COOKIE] = f"{person.id}:{raw}"
    dev = a.post(API + "auth/app-devices", lost, format="json").json()["id"]
    b.post(API + "auth/app-devices", body(), format="json")
    rows = b.get(API + "auth/app-devices").json()["devices"]
    assert len(rows) == 2 and [d["id"] for d in rows if d["current"]] != [dev]
    assert "session" not in json.dumps(rows) and "tok-1" not in json.dumps(rows)
    assert b.delete(API + f"auth/app-devices/{dev}").status_code == 204
    assert a.get(API + "auth/me").status_code in (401, 403) and b.get(API + "auth/me").status_code == 200
    td.refresh_from_db()
    d = AppDevice.objects.get(id=dev)
    assert td.revoked_at and (d.push_token, d.session_key) == ("", "")


def test_nobody_else_can_touch_a_device(person, company_b):
    dev = signed_in(person).post(API + "auth/app-devices", body(), format="json").json()["id"]
    other = signed_in(add_member(company_b[0], "x@gentle.test", "branch_manager"))
    assert other.delete(API + f"auth/app-devices/{dev}").status_code == 404
    assert other.get(API + "auth/app-devices").json() == {"devices": []}
    assert APIClient().get(API + "auth/app-devices").status_code in (401, 403)
    assert Session.objects.filter(session_key=AppDevice.objects.get(id=dev).session_key).exists()


def test_a_phone_that_changed_hands(person, company_a):
    phone = body(push_token="tok-1")
    first = signed_in(person)
    first.post(API + "auth/app-devices", phone, format="json")
    second = add_member(company_a[0], "q@mykids.test", "cashier")
    signed_in(second).post(API + "auth/app-devices", phone, format="json")
    assert AppDevice.objects.get(user=person).push_token == "" and AppDevice.objects.get(user=second).push_token == "tok-1"


def test_no_session_outlives_its_place_in_the_list(person, company_a):
    from apps.identity.services import second_factor as f2
    phone = body()
    first = signed_in(person)
    td = TrustedDevice.objects.create(user=person, token_hash=f2._hash("secret"), expires_at=timezone.now() + timedelta(days=9))
    first.cookies[f2.COOKIE] = f"{person.id}:secret"
    first.post(API + "auth/app-devices", phone, format="json")
    first.post(API + "auth/app-devices", phone, format="json")           # said again at every start: the session stays
    assert first.get(API + "auth/me").status_code == 200
    again = signed_in(person)                                            # the same person signs in anew on the same phone
    again.post(API + "auth/app-devices", phone, format="json")
    assert first.get(API + "auth/me").status_code in (401, 403) and again.get(API + "auth/me").status_code == 200
    td.refresh_from_db()
    assert td.revoked_at is None                                         # their own remembered phone stays remembered
    AppDevice.objects.filter(user=person).update(trusted=td)
    next_one = signed_in(add_member(company_a[0], "q@mykids.test", "cashier"))
    next_one.post(API + "auth/app-devices", phone, format="json")        # then someone else does
    assert again.get(API + "auth/me").status_code in (401, 403) and next_one.get(API + "auth/me").status_code == 200
    td.refresh_from_db()
    assert td.revoked_at


def test_signing_out_and_a_new_password_end_it(person):
    a, b = signed_in(person), signed_in(person)
    for c, tok in ((a, "t1"), (b, "t2")):
        c.post(API + "auth/app-devices", body(push_token=tok), format="json")
    r = a.post(API + "auth/password/change", {"current": "Staff-Pass-2026!", "new": "Another-Pass-2027!"}, format="json")
    assert r.status_code == 204
    assert list(AppDevice.objects.exclude(push_token="").values_list("push_token", flat=True)) == ["t1"]
    assert [d["current"] for d in a.get(API + "auth/app-devices").json()["devices"] if d["signed_in"]] == [True]
    a.post(API + "auth/logout")
    assert not AppDevice.objects.exclude(push_token="").exists()


def test_all_the_others_at_once_and_old_versions(person, settings):
    a, b = signed_in(person), signed_in(person)
    b.post(API + "auth/app-devices", body(), format="json")
    settings.QASSA = {**settings.QASSA, "APP_MIN_VERSIONS": {"kuw1": "1.10.0"}}
    assert a.post(API + "auth/app-devices", body(app_version="1.9.3+4"), format="json").json()["supported"] is False
    assert a.post(API + "auth/app-devices", body(app_version="1.10.0+5"), format="json").json()["supported"] is True
    assert a.delete(API + "auth/app-devices").status_code == 204
    assert a.get(API + "auth/me").status_code == 200 and b.get(API + "auth/me").status_code in (401, 403)


def test_a_till_pin_does_not_manage_devices(person):
    a = signed_in(person)
    s = a.session
    s["pin_scope"] = {"tenant": Membership.objects.get(user=person).tenant_id, "branch": 1}
    s.save()
    assert a.get(API + "auth/app-devices").status_code == 403


# ---------- the day, and longer periods ----------
def test_a_period_is_the_sum_of_its_days(shop, monkeypatch):  # noqa: F811
    from apps.core.dates import business_date
    from apps.pos.services import sales
    from tests.test_retail_products import sell
    t, owner, branch = shop
    p = product(owner, qty=50, branch=branch)
    today = business_date()
    for back, qty in ((0, 1), (3, 2), (6, 4), (7, 8), (13, 16)):
        monkeypatch.setattr(sales, "business_date", lambda *a, _d=today - timedelta(days=back): _d)
        sell(t, owner, branch, [{"product_id": p.id, "qty": D(qty)}])
    c = client_for(owner, t)
    week = c.get(API + "manage/summary?days=7").json()
    assert week["sales"]["sales"] == week["compare"]["today"] == "3.500" and week["compare"]["before"] == "12.000"
    assert "week_ago" not in week["compare"] and week["branches"][0]["today"] == "3.500"
    day = c.get(API + "manage/summary").json()
    assert day["days"] == 1 and day["compare"] == {"today": "0.500", "before": "0.000", "week_ago": "4.000"}
    for bad in ("0", "93", "-1", "x", "9999", "²"):
        assert c.get(API + f"manage/summary?days={bad}").status_code == 422, bad


# ---------- findings ----------
def test_a_finding_is_told_with_its_own_permissions():
    from apps.reporting.insights import INSIGHTS
    for k, v in alerts.KINDS.items():
        if k.startswith("insight."):
            x = INSIGHTS[k.removeprefix("insight.")]
            assert set(v.any_of) == set(x.perms) and {"management_app", "insights"} | ({x.feature} if x.feature else set()) == set(v.features), k
    every = {p for x in INSIGHTS.values() for p in x.perms}
    assert set(ITEMS["insights"].any_of) == every            # whoever could find something there is offered the screen


def test_findings_go_once_a_week_to_who_may_open_them(shop, monkeypatch):  # noqa: F811
    from apps.reporting import insights
    t, owner, branch = shop
    other, asked = second_branch(), []

    def loss(ctx):
        asked.append(ctx.branch_ids)
        return insights.Findings([], [{"name": "secret"}, {}] if ctx.branch_ids == [branch.id] else [], insights.URGENT)
    quiet = {c: replace(x, fn=lambda ctx: insights.Findings([], [])) for c, x in insights.INSIGHTS.items()}
    monkeypatch.setattr(insights, "INSIGHTS", quiet | {"margin": replace(quiet["margin"], fn=loss), "cost_up": replace(quiet["cost_up"], fn=lambda ctx: insights.Findings([], [{}], insights.LOOK))})
    monday = date(2026, 10, 12)
    assert alerts.findings(t.id, monday) == 1 and sorted(asked) == sorted([[branch.id], [other.id]])
    a = Alert.objects.get(kind="insight.margin")
    assert (a.branch_id, a.data) == (branch.id, {"count": 2})        # no name and no amount; what is only worth a look is not told
    assert alerts.findings(t.id, monday + timedelta(days=6)) == 0
    assert alerts.findings(t.id, monday + timedelta(days=7)) == 1
    here, there, clerk = (add_member(t, f"{n}@shop.test", r, b) for n, r, b in (("h", "branch_manager", branch), ("o", "branch_manager", other), ("c", "cashier", branch)))
    Alert.objects.update(created_at=timezone.now() + timedelta(minutes=1))
    Membership.objects.filter(user__in=[here, there]).update(extra_permissions=["report.view.cost_profit"])
    assert "insight.margin" in kinds(client_for(here, t)) and "insight.margin" not in kinds(client_for(there, t)) + kinds(client_for(clerk, t))
    TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code="insights"), defaults={"enabled": False})
    assert "insight.margin" not in kinds(client_for(here, t)) and alerts.findings(t.id, monday + timedelta(days=14)) == 0


def test_a_finding_that_breaks_does_not_stop_the_morning(shop, monkeypatch):  # noqa: F811
    from apps.reporting import insights
    t, owner, branch = shop
    product(owner, name="Low", qty=2, branch=branch, reorder_level="5")
    monkeypatch.setattr(insights, "INSIGHTS", {})
    assert alerts.daily() == 1
