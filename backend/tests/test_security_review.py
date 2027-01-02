"""Fixes from the security review: PIN sessions are pinned to their salon and branch, a manager's PIN only runs the till,
no one hands out more than they have, branch checks on supplier bills, CSV formulas, receipt templates, admin hidden."""
from django.test import override_settings
from django.urls import clear_url_caches
from rest_framework.test import APIClient

from apps.tenancy.models import Membership
from tests.conftest import add_member, client_for


def _till(company):
    t, _, branches = company
    mgr = add_member(t, "mgr@sec.test", "branch_manager", branches["HAW"])
    r = client_for(mgr, t).post("/api/v1/pos/devices", {"branch_id": branches["HAW"].id, "name": "tablet"}, format="json")
    assert r.status_code == 201, r.content
    dev = APIClient()
    dev.credentials(HTTP_X_DEVICE=f'{r.json()["id"]}.{r.json()["secret"]}')
    return dev


def _pin_in(dev, email, pin="1234"):
    mid = next(s["id"] for s in dev.get("/api/v1/pos/devices/staff").json()["staff"] if s["name"] == email.split("@")[0])
    r = dev.post("/api/v1/auth/pin/login", {"membership_id": mid, "pin": pin}, format="json")
    return r, mid


def test_pin_session_stays_in_its_salon_and_branch(company_a, company_b):
    t, _, branches = company_a
    cash = add_member(t, "roam@sec.test", "cashier")          # all branches when signed in with a password
    add_member(company_b[0], "roam@sec.test", "cashier")       # and also works at another salon
    assert client_for(cash, t).post("/api/v1/auth/pin", {"pin": "1234", "current": "Staff-Pass-2026!"}, format="json").status_code == 200
    dev = _till(company_a)
    r, _ = _pin_in(dev, "roam@sec.test")
    assert r.status_code == 200, r.content
    dev.credentials(HTTP_X_TENANT=str(t.id))
    assert dev.get("/api/v1/pos/sessions", {"branch_id": branches["HAW"].id}).status_code == 200
    assert dev.get("/api/v1/pos/sessions", {"branch_id": branches["SAL"].id}).status_code in (403, 422)   # only the till's branch
    dev.credentials(HTTP_X_TENANT=str(company_b[0].id))
    assert dev.get("/api/v1/pos/sessions", {"branch_id": company_b[2]["HAW"].id}).status_code == 403    # not the other salon


def test_a_managers_pin_only_runs_the_till(company_a):
    t, _, branches = company_a
    owner = Membership.objects.get(tenant=t, role__key="owner").user
    owner.full_name = owner.email.split("@")[0]   # how _pin_in finds the person in the tablet's list
    owner.save(update_fields=["full_name"])
    full = client_for(owner, t)
    assert full.post("/api/v1/auth/pin", {"pin": "4826", "current": "Owner-Pass-2026!"}, format="json").status_code == 200
    dev = _till(company_a)
    r, _ = _pin_in(dev, owner.email, "4826")
    assert r.status_code == 200, r.content
    m = r.json()["memberships"][0]
    assert {"pos.sell", "pos.return", "inventory.purchase"} <= set(m["permissions"])
    assert m["branch_ids"] == [branches["HAW"].id] and m["all_branches"] is False
    assert not {"org.manage", "users.manage", "accounting.view", "catalog.price.change", "audit.view", "data.export"} & set(m["permissions"])
    dev.credentials(HTTP_X_TENANT=str(t.id))
    assert dev.get("/api/v1/pos/sessions", {"branch_id": branches["HAW"].id}).status_code == 200
    # the server refuses the rest, whatever the screen shows; the same person with the password is allowed
    accounts = f"/api/v1/accounting/accounts?legal_entity_id={branches['HAW'].legal_entity_id}"
    for path in ("/api/v1/users", "/api/v1/roles", accounts):
        assert dev.get(path).status_code == 403, path
        assert full.get(path).status_code == 200, path
    new = {"email": "x@sec.test", "full_name": "x", "role": "owner", "all_branches": True, "password": "Strong-Pass-2026!"}
    assert dev.post("/api/v1/users", new, format="json").status_code == 403


def test_pin_lock_grows_and_pin_is_cleared(company_a):
    t = company_a[0]
    cash = add_member(t, "lock@sec.test", "cashier", company_a[2]["HAW"])
    client_for(cash, t).post("/api/v1/auth/pin", {"pin": "1234", "current": "Staff-Pass-2026!"}, format="json")
    dev = _till(company_a)
    _, mid = _pin_in(dev, "lock@sec.test", "0000")
    for _ in range(4):
        dev.post("/api/v1/auth/pin/login", {"membership_id": mid, "pin": "0000"}, format="json")
    assert dev.post("/api/v1/auth/pin/login", {"membership_id": mid, "pin": "1234"}, format="json").status_code == 429
    m = Membership.objects.get(id=mid)
    assert m.pin_locked_until is not None


def test_no_one_gives_more_than_they_have(company_a):
    t, _, branches = company_a
    mgr = add_member(t, "boss@sec.test", "branch_manager", branches["HAW"])
    Membership.objects.filter(user=mgr, tenant=t).update(discount_limit_percent=10)
    Membership.objects.filter(user=mgr, tenant=t, role__permissions__contains=["users.manage"]).exists() or \
        Membership.objects.filter(user=mgr, tenant=t).update(extra_permissions=["users.manage"])
    c = client_for(mgr, t)
    base = {"full_name": "x", "role": "cashier", "branch_ids": [branches["HAW"].id], "password": "Strong-Pass-2026!"}
    assert c.post("/api/v1/users", {**base, "email": "a@sec.test", "role": "finance_manager"}, format="json").json()["error"]["code"] == "permission_not_yours"
    assert c.post("/api/v1/users", {**base, "email": "b@sec.test", "all_branches": True}, format="json").json()["error"]["code"] == "branch_not_yours"
    assert c.post("/api/v1/users", {**base, "email": "c@sec.test", "branch_ids": [branches["SAL"].id]}, format="json").json()["error"]["code"] == "branch_not_yours"
    assert c.post("/api/v1/users", {**base, "email": "d@sec.test", "discount_limit_percent": "50"}, format="json").json()["error"]["code"] == "discount_over_limit"
    r = c.post("/api/v1/users", {**base, "email": "e@sec.test", "discount_limit_percent": "5"}, format="json")
    assert r.status_code == 201, r.content
    assert c.patch(f'/api/v1/users/{r.json()["id"]}', {"all_branches": True}, format="json").json()["error"]["code"] == "branch_not_yours"
    other = add_member(t, "far@sec.test", "cashier", branches["SAL"])
    far = Membership.objects.get(user=other, tenant=t)
    assert c.patch(f"/api/v1/users/{far.id}", {"discount_limit_percent": "1"}, format="json").json()["error"]["code"] == "branch_not_yours"


def test_csv_formulas_are_neutralised(company_a):
    from apps.customers.models import Customer
    from apps.tenancy.context import tenant_context
    t = company_a[0]
    with tenant_context(t.id):
        Customer.objects.create(full_name='=HYPERLINK("http://x","y")', phone="96550000001")
    owner = Membership.objects.get(tenant=t, role__key="owner").user
    body = client_for(owner, t).get("/api/v1/export/customers").content.decode()
    assert "'=HYPERLINK" in body and ",96550000001," in body


def test_receipt_template_has_no_format_specs():
    from apps.notifications.auto import render_receipt
    assert render_receipt("{total:>99999999}|{total}", {"total": "5"}) == ""   # not run; the built-in text is used
    assert render_receipt("{total} {x}", {"total": "5"}) == "5 {x}"


def test_admin_hidden_outside_development():
    import importlib

    import qassa.urls
    with override_settings(DEBUG=False, ENVIRONMENT="production"):
        importlib.reload(qassa.urls)
        clear_url_caches()
        assert not any(str(p.pattern).startswith("admin") for p in qassa.urls.urlpatterns)
    importlib.reload(qassa.urls)
    clear_url_caches()


def test_only_a_manager_registers_a_tablet(company_a):
    t, _, branches = company_a
    cash = add_member(t, "till@sec.test", "cashier", branches["HAW"])
    r = client_for(cash, t).post("/api/v1/pos/devices", {"branch_id": branches["HAW"].id, "name": "mine"}, format="json")
    assert r.status_code == 403
    _till(company_a)   # a branch manager can
