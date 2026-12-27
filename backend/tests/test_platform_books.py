"""The platform accountant: opens a customer's books for a limited time and a written reason, corrects them, and nothing else."""
import datetime

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounting.models import Account, JournalEntry
from apps.audit.models import AuditLog
from apps.core.errors import DomainError
from apps.identity.models import User
from apps.platform.models import SupportAccess
from apps.platform.services.onboarding import OnboardingSpec, onboard_tenant
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Membership, Role
from tests.conftest import client_for

pytestmark = pytest.mark.django_db
WHY = {"reason": "العميل طلب مراجعة قيد إيجار الشهر"}


def staff():
    return User.objects.create_user("ops@qassa.test", "Ops-Pass-2026!!", is_platform_staff=True)


def accountant(email="books@qassa.test"):
    return User.objects.create_user(email, "Ops-Pass-2026!!", is_platform_accountant=True, mfa_required=True)


def entry(e, t):
    with tenant_context(t.id):
        a, b = Account.objects.filter(legal_entity=e, is_postable=True, is_active=True, is_control=False).order_by("code")[:2]
    return {"legal_entity_id": e.id, "entry_date": str(timezone.localdate()), "memo": "تصحيح",
            "lines": [{"account_id": a.id, "debit": "5.000", "credit": "0", "description": ""}, {"account_id": b.id, "debit": "0", "credit": "5.000", "description": ""}]}


def test_corrects_the_books_of_the_company_it_opened(company_a, company_b):
    (t, e, _), (other, _, _) = company_a[:3], company_b[:3]
    u = accountant()
    c = client_for(u, t)
    assert c.get("/api/v1/org").status_code == 403                                     # nothing without an access
    assert c.post(f"/api/v1/platform/tenants/{t.id}/books", {"reason": "قصير"}, format="json").status_code == 400
    assert c.post(f"/api/v1/platform/tenants/{t.id}/books", WHY, format="json").status_code == 201
    r = c.post("/api/v1/accounting/journal-entries", entry(e, t), format="json", HTTP_IDEMPOTENCY_KEY="k1")
    assert r.status_code == 201, r.content
    back = c.post(f"/api/v1/accounting/journal-entries/{r.json()['id']}/reverse", {"reason": "قيد مكرر"}, format="json", HTTP_IDEMPOTENCY_KEY="k2")
    assert back.status_code == 201, back.content
    with tenant_context(t.id):
        assert JournalEntry.objects.filter(id=r.json()["id"], status="posted").exists()      # corrected by a reversal, never deleted
    rows = AuditLog.objects.filter(tenant_id=t.id, actor_id=u.id)
    assert set(rows.values_list("action", flat=True)) >= {"platform.books_access_started", "journal.posted", "journal.reversed"}
    assert not rows.filter(acting_as_support=False).exists()
    me = c.get("/api/v1/auth/me").json()
    assert me["is_platform_accountant"] and not me["is_platform_staff"] and [(m["tenant_id"], m["role"], m["support"]) for m in me["memberships"]] == [(t.id, "books", True)]
    assert client_for(u, other).get("/api/v1/org").status_code == 403


def test_writes_outside_the_accounts_are_refused(company_a):
    t, _, _ = company_a[:3]
    c = client_for(accountant(), t)
    c.post(f"/api/v1/platform/tenants/{t.id}/books", WHY, format="json")
    assert c.get("/api/v1/customers").status_code == 200
    for path, body in (("/api/v1/customers", {"full_name": "x", "phone": "55554444"}), ("/api/v1/auth/pin", {"pin": "1234"}), ("/api/v1/users", {}), ("/api/v1/pos/checkout", {}),
                       ("/api/v1/inventory/products", {})):
        r = c.post(path, body, format="json", HTTP_IDEMPOTENCY_KEY=path)
        assert r.status_code in (403, 404), (path, r.status_code)
    # every write the platform accountant could reach is one of the accounts
    from django.urls import get_resolver

    from apps.tenancy.api.base import BOOKS_WRITES, WRITE_METHODS, TenantAPIView
    open_to = set()
    for p in get_resolver().url_patterns:
        view = getattr(getattr(p, "callback", None), "view_class", None) or getattr(getattr(p, "callback", None), "cls", None)
        if view and issubclass(view, TenantAPIView):
            for m in WRITE_METHODS & set(view.required_permissions):
                need = view.required_permissions[m]
                if BOOKS_WRITES & set((need,) if isinstance(need, str) else need):
                    open_to.add(view.__module__.split(".")[1])
    assert open_to <= {"accounting", "finance"}, open_to


def test_ends_by_itself_by_hand_and_with_the_appointment(company_a):
    t, _, _ = company_a[:3]
    u, boss = accountant(), client_for(staff(), company_a[0])
    c = client_for(u, t)
    start = lambda: c.post(f"/api/v1/platform/tenants/{t.id}/books", WHY, format="json").status_code  # noqa: E731
    assert start() == 201 and c.get("/api/v1/org").status_code == 200
    SupportAccess.objects.update(expires_at=timezone.now() - datetime.timedelta(minutes=1))
    assert c.get("/api/v1/org").status_code == 403
    assert start() == 201 and c.delete(f"/api/v1/platform/tenants/{t.id}/books").status_code == 204 and c.get("/api/v1/org").status_code == 403
    assert start() == 201 and boss.delete(f"/api/v1/platform/books/accountants/{u.id}").status_code == 204
    assert c.get("/api/v1/org").status_code == 403 and start() == 403


def test_the_accountant_sees_nothing_else_of_the_platform(company_a):
    t, _, _ = company_a[:3]
    c = client_for(accountant(), t)
    for path in ("tenants", "invoices", "leads", "tickets", "settings", "dashboard"):
        assert c.get(f"/api/v1/platform/{path}").status_code == 403, path
    assert c.post(f"/api/v1/platform/tenants/{t.id}/support", WHY, format="json").status_code == 403
    assert c.post("/api/v1/platform/books/accountants", {"full_name": "x", "email": "x@x.co"}, format="json").status_code == 403
    page = c.get("/api/v1/platform/books").json()
    assert page["can_enter"] and not page["can_appoint"] and page["accountants"] == [] and t.id in {x["id"] for x in page["companies"]}


def test_staff_appoint_but_do_not_enter(company_a):
    t, _, _ = company_a[:3]
    s = staff()
    c = client_for(s, t)
    r = c.post("/api/v1/platform/books/accountants", {"full_name": "محاسب", "email": "New@Books.test"}, format="json")
    assert r.status_code == 201, r.content
    u = User.objects.get(email="new@books.test")
    assert u.is_platform_accountant and u.mfa_required and not u.is_platform_staff and not u.has_usable_password() and r.json()["invite"]
    owner = User.objects.get(memberships__tenant=t, memberships__role__key="owner")
    r = c.post("/api/v1/platform/books/accountants", {"full_name": "x", "email": owner.email}, format="json")
    assert r.json()["error"]["code"] == "accountant_email_used"
    assert c.post(f"/api/v1/platform/tenants/{t.id}/books", WHY, format="json").status_code == 403
    assert client_for(owner, t).get("/api/v1/platform/books").status_code == 403
    # a read-only access stays read-only, also for staff
    c.post(f"/api/v1/platform/tenants/{t.id}/support", WHY, format="json")
    assert c.post("/api/v1/accounting/journal-entries", {}, format="json").status_code == 403


def test_two_step_sign_in_cannot_be_turned_off(company_a):
    u = accountant()
    r = client_for(u, company_a[0]).post("/api/v1/auth/mfa/preference", {"enabled": False, "password": "Ops-Pass-2026!!"}, format="json")
    assert r.status_code == 400 and r.json()["error"]["code"] == "mfa_mandatory"


def _add(c, email, name="محاسب"):
    return c.post("/api/v1/platform/books/accountants", {"full_name": name, "email": email}, format="json")


def test_a_company_cannot_invite_or_send_a_link_to_a_platform_account(company_a):
    t, _, _ = company_a[:3]
    owner = client_for(User.objects.get(memberships__tenant=t, memberships__role__key="owner"), t)
    assert _add(client_for(staff(), t), "new@books.test").status_code == 201
    User.objects.create_superuser("root@qassa.test", "Ops-Pass-2026!!")
    for email in ("new@books.test", "New@Books.test", "ops@qassa.test", "root@qassa.test"):
        r = owner.post("/api/v1/users", {"email": email, "full_name": "x", "role": "accountant", "all_branches": True}, format="json", HTTP_IDEMPOTENCY_KEY=email)
        assert r.json()["error"]["code"] == "email_not_available", r.content
    assert not Membership.objects.filter(user__email__in=["new@books.test", "ops@qassa.test"]).exists()
    m = Membership.objects.create(user=User.objects.get(email="new@books.test"), tenant=t, role=Role.unscoped.get(tenant=t, key="accountant"))
    assert owner.post(f"/api/v1/users/{m.id}/resend").json()["error"]["code"] == "email_not_available"


def test_only_a_new_or_a_former_accountant_account_is_appointed(company_a):
    t, _, _ = company_a[:3]
    me = staff()
    c = client_for(me, t)
    User.objects.create_user("other@qassa.test", "Ops-Pass-2026!!", is_platform_staff=True)
    User.objects.create_superuser("root@qassa.test", "Ops-Pass-2026!!")
    User.objects.create_user("plain@qassa.test", "Ops-Pass-2026!!")
    for email in (me.email, "other@qassa.test", "root@qassa.test", "plain@qassa.test"):
        assert _add(c, email).json()["error"]["code"] == "accountant_email_used", email
    assert User.objects.filter(is_platform_accountant=True).count() == 0
    both = User.objects.create_user("both@qassa.test", "Ops-Pass-2026!!", is_platform_staff=True, is_platform_accountant=True)
    assert c.post(f"/api/v1/platform/books/accountants/{both.id}").status_code == 404                  # no link to a staff account
    b = client_for(both, t)
    assert b.post(f"/api/v1/platform/tenants/{t.id}/books", WHY, format="json").status_code == 403      # appointing and entering stay apart
    assert not b.get("/api/v1/platform/books").json()["can_enter"]


def test_appointed_again_starts_with_a_new_password_and_no_open_session(company_a):
    t, _, _ = company_a[:3]
    c = client_for(staff(), t)
    assert _add(c, "new@books.test").status_code == 201
    u = User.objects.get(email="new@books.test")
    assert _add(c, u.email).json()["error"]["code"] == "accountant_email_used"                         # already appointed
    assert c.delete(f"/api/v1/platform/books/accountants/{u.id}").status_code == 204
    u.refresh_from_db()
    u.set_password("Ops-Pass-2026!!")
    u.save()
    old = APIClient()
    old.force_login(u)
    assert old.get("/api/v1/auth/me").status_code == 200
    assert _add(c, u.email).json()["invite"]
    u.refresh_from_db()
    assert u.is_platform_accountant and u.mfa_required and not u.has_usable_password()
    assert old.get("/api/v1/auth/me").status_code in (401, 403)


def test_a_member_of_a_company_does_not_enter(company_a, company_b):
    t, other = company_a[0], company_b[0]
    u = accountant()
    c = client_for(u, t)
    assert c.post(f"/api/v1/platform/tenants/{t.id}/books", WHY, format="json").status_code == 201 and c.get("/api/v1/org").status_code == 200
    Membership.objects.create(user=u, tenant=other, role=Role.unscoped.get(tenant=other, key="accountant"))
    assert c.get("/api/v1/org").status_code == 403 and c.post(f"/api/v1/platform/tenants/{t.id}/books", WHY, format="json").status_code == 403


def test_a_platform_account_does_not_become_an_owner():
    u = accountant()
    with pytest.raises(DomainError) as e:
        onboard_tenant(OnboardingSpec(tenant_name="محل", owner_email=u.email, owner_name="x", legal_name_ar="محل", legal_name_en="Shop", business_type="retail",
                                      owner_password="Owner-Pass-2026!", plan_code="basic", branches=[]))
    assert e.value.code == "email_not_available" and not Membership.objects.filter(user=u).exists()
