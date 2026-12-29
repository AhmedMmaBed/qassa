"""An account that already exists joins another company only when its own person accepts."""
from urllib.parse import parse_qs, urlparse

import pytest
from django.core import mail
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.identity.models import Join, User
from apps.platform.models import Plan
from apps.platform.services.onboarding import OnboardingSpec, onboard_tenant
from apps.tenancy.models import Membership
from tests.conftest import add_member, client_for

pytestmark = pytest.mark.django_db
OLD, NEW = "Staff-Pass-2026!", "Mine-Alone-2026!"


@pytest.fixture(autouse=True)
def by_hand(settings):
    settings.QASSA = {**settings.QASSA, "EMAIL_CONFIGURED": False, "WHATSAPP_ADAPTER": "disabled"}


def boss(t):
    return client_for(User.objects.get(memberships__tenant=t, memberships__role__key="owner"), t)


def invite(t, email, **more):
    r = boss(t).post("/api/v1/users", {"email": email, "full_name": "x", "phone": "55512345", "role": "accountant", "all_branches": True, **more}, format="json")
    assert r.status_code == 201, r.content
    return r.json()


def token(link):
    return parse_qs(urlparse(link).query)["join"][0]


def signed_in(email, password):
    cache.clear()      # these tests are not about the limit on attempts
    c = APIClient()
    r = c.post("/api/v1/auth/login", {"email": email, "password": password}, format="json")
    assert r.status_code == 200 and "id" in r.json(), r.content
    return c


def accept(c, tok, **more):
    return c.post("/api/v1/auth/join", {"token": tok, "password": NEW, **more}, format="json")


def code(r):
    return r.json()["error"]["code"]


def test_the_password_alone_or_the_link_alone_opens_nothing(company_a, company_b):
    a, b = company_a[0], company_b[0]
    u = add_member(a, "sara@x.test", "cashier")
    User.objects.filter(id=u.id).update(phone="96566600001")          # what the first company saved
    m = invite(b, "sara@x.test")
    assert m["waiting"] is True and m["is_active"] is False and m["delivery"]["channel"] == "manual" and m["phone"] == "96555512345"
    tok = token(m["delivery"]["link"])
    knows = signed_in("sara@x.test", OLD)
    assert [x["tenant_id"] for x in knows.get("/api/v1/auth/me").json()["memberships"]] == [a.id]
    assert knows.get("/api/v1/users", HTTP_X_TENANT=str(b.id)).status_code == 403
    anon = APIClient()
    info = anon.post("/api/v1/auth/join/info", {"token": tok}, format="json").json()
    assert info["needs"] == "signin" and info["company"] == b.name
    assert code(accept(anon, tok, current=OLD)) == "join_sign_in"
    assert code(accept(boss(b), tok, current=OLD)) == "join_sign_in"    # somebody else's session
    assert code(accept(knows, tok, current="wrong")) == "invalid_credentials"
    assert code(knows.post("/api/v1/auth/join", {"token": tok, "current": OLD, "password": OLD}, format="json")) == "password_same"
    assert code(accept(knows, tok[:-2] + "xx", current=OLD)) == "link_invalid"
    assert accept(knows, tok, current=OLD, phone="55599999").status_code == 204
    u.refresh_from_db()
    assert u.check_password(NEW) and u.phone == "96555599999" and not Join.objects.exists()
    assert code(accept(signed_in("sara@x.test", NEW), tok, current=NEW)) == "link_invalid"   # once
    assert {x["tenant_id"] for x in signed_in("sara@x.test", NEW).get("/api/v1/auth/me").json()["memberships"]} == {a.id, b.id}
    assert knows.get("/api/v1/auth/me").status_code in (401, 403)
    assert AuditLog.objects.filter(action="users.joined", tenant=b).count() == 1


def test_a_till_pin_session_is_not_signing_in(company_a, company_b):
    u = add_member(company_a[0], "pin@x.test", "cashier")
    tok = token(invite(company_b[0], "pin@x.test")["delivery"]["link"])
    c = signed_in("pin@x.test", OLD)
    s = c.session
    s["pin_scope"] = {"tenant": company_a[0].id, "branch": company_a[2]["HAW"].id}
    s.save()
    assert code(accept(c, tok, current=OLD)) == "join_sign_in"
    assert Membership.objects.filter(user=u, is_active=True).count() == 1


def test_an_unused_invitation_of_another_company(company_a, company_b, settings):
    a, b = company_a[0], company_b[0]
    invite(a, "new@x.test")
    first = Membership.objects.get(tenant=a, user__email="new@x.test")
    old = boss(a).post(f"/api/v1/users/{first.id}/invite-link").json()["delivery"]["link"]
    m = invite(b, "new@x.test")
    anon = APIClient()
    tok = token(m["delivery"]["link"])
    assert anon.post("/api/v1/auth/join/info", {"token": tok}, format="json").json()["needs"] == "other"
    assert code(accept(anon, tok)) == "join_other_first"                 # the second company cannot take the first one's account
    settings.QASSA = {**settings.QASSA, "EMAIL_CONFIGURED": True}         # the account's own mailbox can
    assert boss(b).post(f"/api/v1/users/{m['id']}/resend").json()["delivery"] == {"channel": "email", "joining": True}
    assert mail.outbox[-1].to == ["new@x.test"]
    tok2 = token(mail.outbox[-1].body.split()[-1])
    assert code(accept(anon, tok)) == "link_invalid"                     # sent again: the one before stops
    assert accept(anon, tok2).status_code == 204
    q = parse_qs(urlparse(old).query)
    r = anon.post("/api/v1/auth/password/set", {"uid": q["uid"][0], "token": q["token"][0], "password": "Other-Pass-2026!"}, format="json")
    assert code(r) == "link_invalid"                                     # and so does the first company's


def test_two_step_accounts_sign_in_even_from_their_mailbox(company_a, company_b, settings):
    settings.QASSA = {**settings.QASSA, "EMAIL_CONFIGURED": True}
    add_member(company_a[0], "mfa@x.test", "cashier", mfa=True)
    add_member(company_a[0], "plain@x.test", "cashier")
    for email, needs in (("mfa@x.test", "signin"), ("plain@x.test", "password")):
        invite(company_b[0], email)
        tok = token(mail.outbox[-1].body.split()[-1])
        assert APIClient().post("/api/v1/auth/join/info", {"token": tok}, format="json").json()["needs"] == needs
        assert (accept(APIClient(), tok).status_code == 204) is (needs == "password")


def test_the_company_cannot_accept_for_them_and_can_stop_it(company_a, company_b):
    a, b = company_a[0], company_b[0]
    add_member(a, "x@x.test", "cashier")
    m = invite(b, "x@x.test")
    c = boss(b)
    assert code(c.patch(f"/api/v1/users/{m['id']}", {"is_active": True}, format="json")) == "member_waiting"
    shown = c.post(f"/api/v1/users/{m['id']}/invite-link").json()["delivery"]
    assert shown["joining"] and "join=" in shown["link"]
    assert c.patch(f"/api/v1/users/{m['id']}", {"role": "cashier"}, format="json").json()["waiting"] is True
    assert c.patch(f"/api/v1/users/{m['id']}", {"is_active": False}, format="json").status_code == 200
    assert code(accept(signed_in("x@x.test", OLD), token(shown["link"]), current=OLD)) == "link_invalid"
    assert code(c.patch(f"/api/v1/users/{m['id']}", {"is_active": True}, format="json")) == "member_waiting"
    assert c.post(f"/api/v1/users/{m['id']}/resend").json()["delivery"]["channel"] == "manual"


def test_the_owner_of_a_new_company_accepts_too(company_a):
    u = add_member(company_a[0], "own@x.test", "cashier")
    User.objects.filter(id=u.id).update(phone="96566600002")
    t = onboard_tenant(OnboardingSpec(tenant_name="New", owner_email=u.email, owner_name="O", owner_phone="55500011", legal_name_ar="ج", legal_name_en="New",
                                      business_type="kids", plan_code=Plan.objects.first().code))
    u.refresh_from_db()
    assert u.phone == "96566600002" and not Membership.objects.get(tenant=t).is_active
    staff = client_for(User.objects.create_user("ops@q.test", "Ops-Pass-2026!!", is_platform_staff=True))
    r = staff.post(f"/api/v1/platform/tenants/{t.id}/owner-invite").json()
    assert r["purpose"] == "join" and r["phone"] == "96555500011"
    assert accept(signed_in(u.email, OLD), token(r["link"]), current=OLD).status_code == 204
    assert Membership.objects.get(tenant=t).is_active


def test_accepting_signs_out_the_phones_signed_in_before(company_a, company_b):
    u = add_member(company_b[0], "phones@join.test", "accountant")
    u.set_password(OLD)
    u.save()
    lost, c = signed_in(u.email, OLD), signed_in(u.email, OLD)
    phone = {"install_id": "a" * 32, "app": "kuw1", "platform": "android", "name": "Old phone", "app_version": "1.1.0+2", "push_token": "tok-1"}
    r = lost.post("/api/v1/auth/app-devices", phone, format="json")
    assert r.status_code in (200, 201), r.content
    assert lost.get("/api/v1/auth/me").status_code == 200
    assert accept(c, token(invite(company_a[0], u.email)["delivery"]["link"]), current=OLD, phone="55598765").status_code == 204
    assert lost.get("/api/v1/auth/me").status_code in (401, 403)
    assert [(d.session_key, d.push_token) for d in u.app_devices.all()] == [("", "")]
