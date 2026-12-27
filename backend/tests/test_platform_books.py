"""The platform accountant: opens a customer's books for a limited time and a written reason, corrects them, and nothing else."""
import datetime

import pytest
from django.utils import timezone

from apps.accounting.models import Account, JournalEntry
from apps.audit.models import AuditLog
from apps.identity.models import User
from apps.platform.models import SupportAccess
from apps.tenancy.context import tenant_context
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
