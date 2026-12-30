"""Platform console: subscription billing, support tickets, leads, read-only support access, dashboard."""
import datetime

from django.utils import timezone

from apps.identity.models import User
from apps.platform.models import Lead, PlatformInvoice, Subscription, SupportAccess
from apps.platform.services import billing
from apps.tenancy.models import Tenant

from .conftest import add_member, client_for


def _staff():
    return User.objects.create_user("ops@qassa.test", "Ops-Pass-2026!!", is_platform_staff=True)


def _owner(t):
    return User.objects.get(memberships__tenant=t, memberships__role__key="owner")


def test_billing_issues_once_marks_overdue_and_payment_reactivates(company_a):
    t, _, _ = company_a
    sub = Subscription.objects.get(tenant=t)
    sub.current_period_end = datetime.date(2026, 1, 31)
    sub.save()
    Tenant.objects.filter(id=t.id).update(status="active")
    today = datetime.date(2026, 3, 5)
    issued = billing.issue_due(today)
    assert [i.period_start for i in issued] == [datetime.date(2026, 2, 1), datetime.date(2026, 3, 1)]
    assert billing.issue_due(today) == []                                   # idempotent
    assert issued[0].amount == sub.plan.monthly_price and issued[0].due_on == datetime.date(2026, 2, 8)
    assert billing.mark_overdue(today) == 1
    t.refresh_from_db()
    assert t.status == "past_due"

    c = client_for(_staff())
    r = c.post(f"/api/v1/platform/invoices/{issued[0].id}/action", {"action": "pay", "reference": ""}, format="json")
    assert r.json()["error"]["code"] == "payment_reference_required"
    for inv in issued:
        assert c.post(f"/api/v1/platform/invoices/{inv.id}/action", {"action": "pay", "method": "bank", "reference": "TRX-9"},
                      format="json").json()["status"] == "paid"
    t.refresh_from_db()
    assert t.status == "active"
    again = c.post(f"/api/v1/platform/invoices/{issued[0].id}/action", {"action": "pay", "reference": "x"}, format="json")
    assert again.json()["error"]["code"] == "invoice_not_open"
    # the salon sees its own invoices only, not other companies'
    mine = client_for(_owner(t), t).get("/api/v1/subscription/invoices").json()
    assert {i["number"] for i in mine} == {i.number for i in issued}


def test_tickets_flow_and_isolation(company_a, company_b):
    ta, tb = company_a[0], company_b[0]
    a = client_for(_owner(ta), ta)
    tk = a.post("/api/v1/support/tickets", {"subject": "الطابعة مش بتطبع", "body": "من امبارح", "priority": "high"}, format="json").json()
    assert tk["status"] == "open" and len(tk["messages"]) == 1
    staff = client_for(_staff())
    r = staff.post(f"/api/v1/platform/tickets/{tk['id']}/reply", {"body": "جرب تعيد تعريفها"}, format="json").json()
    assert r["status"] == "pending" and r["messages"][-1]["from_platform"]
    assert a.post(f"/api/v1/support/tickets/{tk['id']}/reply", {"body": "لسه", "status": "pending"}, format="json").json()["status"] == "open"
    b = client_for(_owner(tb), tb)
    assert b.get("/api/v1/support/tickets").json() == []
    assert b.post(f"/api/v1/support/tickets/{tk['id']}/reply", {"body": "x"}, format="json").status_code == 404
    cashier = add_member(ta, "c@k.test", "cashier", branch=company_a[2]["HAW"])
    assert client_for(cashier, ta).get("/api/v1/support/tickets").status_code == 403
    assert client_for(_owner(ta)).get("/api/v1/platform/tickets").status_code == 403


def test_public_lead_honeypot_and_platform_follow_up(db):
    from rest_framework.test import APIClient
    c = APIClient()
    body = {"salon_name": "صالون نجوم", "contact_name": "أم سالم", "phone": "55512345", "business_type": "kids", "branches": 2}
    assert c.post("/api/v1/public/leads", body, format="json").status_code == 201
    assert c.post("/api/v1/public/leads", {**body, "website": "spam.example"}, format="json").status_code == 201
    assert Lead.objects.count() == 1 and Lead.objects.get().phone == "96555512345"
    staff = client_for(_staff())
    lead = staff.get("/api/v1/platform/leads").json()[0]
    assert staff.patch(f"/api/v1/platform/leads/{lead['id']}", {"status": "contacted", "notes": "اتصلت", "phone": "1"},
                       format="json").json()["phone"] == "96555512345"   # contact data is read-only


def test_a_shop_can_ask_for_a_trial(db):
    from rest_framework.test import APIClient
    body = {"salon_name": "بقالة", "contact_name": "سالم", "phone": "55512345"}
    for sent, kept in (("retail", "retail"), ("men", "men"), ("pharmacy", "kids")):
        assert APIClient().post("/api/v1/public/leads", {**body, "business_type": sent}, format="json").status_code == 201, sent
        assert Lead.objects.latest("id").business_type == kept


def test_lead_keeps_where_it_came_from(db):
    from rest_framework.test import APIClient
    c, staff = APIClient(), client_for(_staff())
    body = {"salon_name": "نجوم", "contact_name": "أم سالم", "phone": "55512345"}
    src = {"source_page": "/barber-pos", "source_referrer": "google.com", "source_campaign": "instagram / ramadan"}
    assert c.post("/api/v1/public/leads", {**body, **src}, format="json").status_code == 201
    lead = staff.get("/api/v1/platform/leads").json()[0]
    assert {k: lead[k] for k in src} == src
    changed = staff.patch(f"/api/v1/platform/leads/{lead['id']}", {"source_page": "/x", "status": "contacted"}, format="json").json()
    assert changed["source_page"] == "/barber-pos"   # read-only
    # odd values are cut or dropped, and the request still arrives; an older page or a form without JavaScript sends none
    assert c.post("/api/v1/public/leads", {**body, "source_page": "/" + "x" * 900, "source_referrer": None, "source_campaign": "a\0b"}, format="json").status_code == 201
    odd = staff.get("/api/v1/platform/leads").json()[0]
    assert len(odd["source_page"]) == 200 and odd["source_referrer"] == "" and odd["source_campaign"] == "ab"
    assert c.post("/api/v1/public/leads", body).status_code == 201   # plain form post
    assert staff.get("/api/v1/platform/leads").json()[0]["source_page"] == ""


def test_lead_deleted_for_good_leaves_no_personal_data(company_a):
    from rest_framework.test import APIClient
    from apps.audit.models import AuditLog
    for name in ("نجوم", "لمسة"):
        assert APIClient().post("/api/v1/public/leads", {"salon_name": name, "contact_name": "أم سالم", "phone": "55512345"}, format="json").status_code == 201
    lead, other = Lead.objects.get(salon_name="نجوم"), Lead.objects.get(salon_name="لمسة")
    url = f"/api/v1/platform/leads/{lead.id}"
    assert APIClient().delete(url).status_code in (401, 403)
    assert client_for(_owner(company_a[0]), company_a[0]).delete(url).status_code == 403   # a salon owner is not platform staff
    assert Lead.objects.count() == 2
    staff = client_for(_staff())
    assert staff.delete(url).status_code == 204
    assert list(Lead.objects.all()) == [other]
    assert staff.delete(url).status_code == 404
    row = AuditLog.objects.get(action="platform.lead_deleted")
    assert (row.object_type, row.object_id, row.data) == ("Lead", str(lead.id), {}) and row.actor.is_platform_staff


def test_support_access_is_read_only_audited_and_expires(company_a):
    from apps.audit.models import AuditLog
    t, e, _ = company_a
    staff = _staff()
    c = client_for(staff, t)
    assert c.get("/api/v1/org").status_code == 403                       # no access without a reason
    assert c.post(f"/api/v1/platform/tenants/{t.id}/support", {"reason": "قصير"}, format="json").status_code == 400
    assert c.post(f"/api/v1/platform/tenants/{t.id}/support", {"reason": "العميل بيشتكي من ميزان المراجعة"}, format="json").status_code == 201
    assert c.get("/api/v1/org").status_code == 200
    assert c.get(f"/api/v1/accounting/accounts?legal_entity_id={e.id}").status_code == 200
    assert c.post("/api/v1/customers", {"full_name": "x", "phone": "55554444"}, format="json").status_code == 403
    me = c.get("/api/v1/auth/me").json()
    assert [m["support"] for m in me["memberships"]] == [True]
    assert AuditLog.objects.filter(action="platform.support_access_started", acting_as_support=True).exists()
    SupportAccess.objects.update(expires_at=timezone.now() - datetime.timedelta(minutes=1))
    assert c.get("/api/v1/org").status_code == 403
    assert client_for(_owner(t), t).post(f"/api/v1/platform/tenants/{t.id}/support", {"reason": "x" * 20}, format="json").status_code == 403


def test_dashboard_uses_real_figures(company_a, company_b):
    Tenant.objects.filter(id=company_a[0].id).update(status="active")
    d = client_for(_staff()).get("/api/v1/platform/dashboard").json()
    assert d["tenants"]["active"] == 1 and d["tenants"]["trial"] == 1
    assert d["mrr"] == str(Subscription.objects.get(tenant=company_a[0]).plan.monthly_price)
    assert len(d["history"]) == 6 and PlatformInvoice.objects.count() == 0


def test_month_end_billing_keeps_its_day_and_unique_numbers(company_a):
    t, _, _ = company_a
    sub = Subscription.objects.get(tenant=t)
    sub.started_on, sub.current_period_end = datetime.date(2025, 12, 1), datetime.date(2025, 12, 31)
    sub.save()
    issued = billing.issue_due(datetime.date(2026, 5, 2))
    assert [(i.period_start.isoformat(), i.period_end.isoformat()) for i in issued] == [
        ("2026-01-01", "2026-01-31"), ("2026-02-01", "2026-02-28"), ("2026-03-01", "2026-03-31"), ("2026-04-01", "2026-04-30"),
        ("2026-05-01", "2026-05-31")]
    assert len({i.number for i in issued}) == 5


def test_renewal_follows_the_period_end_whatever_the_trial_length(company_a):
    t, _, _ = company_a
    sub = Subscription.objects.get(tenant=t)
    Tenant.objects.filter(id=t.id).update(status="active")
    sub.current_period_end = datetime.date(2026, 11, 15)        # e.g. a 14-day trial started Nov 1
    sub.save()
    issued = billing.issue_due(datetime.date(2027, 1, 20))
    assert [(i.period_start, i.period_end) for i in issued] == [
        (datetime.date(2026, 11, 16), datetime.date(2026, 12, 15)),
        (datetime.date(2026, 12, 16), datetime.date(2027, 1, 15)),
        (datetime.date(2027, 1, 16), datetime.date(2027, 2, 15))]
    assert billing.period_anchor(datetime.date(2027, 2, 28)) == 31 and billing.add_month(datetime.date(2027, 2, 28), 31) == datetime.date(2027, 3, 31)


def test_lead_keeps_what_was_asked_for(db):
    from rest_framework.test import APIClient
    c, staff = APIClient(), client_for(_staff())
    body = {"salon_name": "بقالة النور", "contact_name": "سالم", "phone": "+966501234567", "email": "s@k.test", "industry": "supermarket", "branches": 3, "product": "inventory",
            "current_system": "دفتر", "contact_method": "email", "language": "ar", "source_page": "/ar/demo", "source_landing": "/ar/solutions/supermarkets"}
    assert c.post("/api/v1/public/leads", body, format="json").status_code == 201
    lead = staff.get("/api/v1/platform/leads").json()[0]
    assert lead["phone"] == "966501234567" and {k: lead[k] for k in body if k != "phone"} == {k: v for k, v in body.items() if k != "phone"}
    # a salon keeps its type for onboarding; a code we do not know never costs the request
    assert c.post("/api/v1/public/leads", {**body, "industry": "salon_men", "product": "<x>", "contact_method": 5, "language": "fr"}, format="json").status_code == 201
    lead = staff.get("/api/v1/platform/leads").json()[0]
    assert (lead["business_type"], lead["industry"], lead["product"], lead["contact_method"], lead["language"]) == ("men", "salon_men", "", "", "")


def test_same_request_twice_is_saved_once(db):
    from rest_framework.test import APIClient
    c = APIClient()
    body = {"salon_name": "نجوم", "contact_name": "أم سالم", "phone": "55512345", "industry": "retail"}
    for phone in ("55512345", "+965 5551 2345"):
        assert c.post("/api/v1/public/leads", {**body, "phone": phone}, format="json").status_code == 201
    assert Lead.objects.count() == 1
    assert c.post("/api/v1/public/leads", {**body, "message": "عندي سؤال"}, format="json").status_code == 201
    assert Lead.objects.count() == 2


def test_sales_team_gets_the_request_itself(db, monkeypatch):
    from rest_framework.test import APIClient

    from apps.core.models import OutboxEvent
    from apps.core.services.infra import process_outbox
    from apps.platform.models import PlatformSettings
    sent = []
    monkeypatch.setattr("apps.notifications.whatsapp.send_platform_text", lambda to, text, *, kind: sent.append((to, text)))
    monkeypatch.setattr("apps.notifications.whatsapp.platform_available", lambda: True)
    c, body = APIClient(), {"salon_name": "نجوم", "contact_name": "أم سالم", "phone": "55512345", "language": "ar"}
    c.post("/api/v1/public/leads", body, format="json")
    assert not OutboxEvent.objects.filter(topic="platform.lead").exists()   # no sales number set: nothing to send
    s = PlatformSettings.get()
    s.sales_whatsapp = "+965 9999 0000"
    s.save()
    for _ in range(2):
        c.post("/api/v1/public/leads", {**body, "branches": 2, "industry": "retail", "plan_code": "pro", "contact_method": "whatsapp",
                                        "message": "عندي سؤال\nالجوال: +1 " + "ب" * 900}, format="json")
    event = OutboxEvent.objects.get(topic="platform.lead")
    assert event.payload == {"lead": Lead.objects.first().id, "more": False, "to": "96599990000"}               # nothing about the person waits in the queue
    process_outbox()
    assert [to for to, _ in sent] == ["96599990000"]
    lines = sent[0][1].split("\n")
    assert lines[0].endswith(str(Lead.objects.first().id))
    assert {"الاسم: أم سالم", "النشاط: نجوم", "الجوال: +96555512345", "نوع النشاط: تجزئة", "عدد الفروع: 2", "طريقة التواصل: واتساب", "لغة الطلب: العربية"} <= set(lines)
    assert not any(x.startswith(("البريد", "المدينة", "المنتج", "النظام الحالي")) for x in lines)      # left empty: no line
    assert sum(x.startswith("الجوال") for x in lines) == 1 and lines[-1].startswith("ملاحظات: عندي سؤال الجوال") and len(lines[-1]) < 520

    c.post("/api/v1/public/leads", {**body, "branches": 3}, format="json")
    Lead.objects.first().delete()
    process_outbox()
    assert len(sent) == 1                                                   # deleted before it was sent


def test_each_listed_number_gets_the_request_once(db, monkeypatch):
    from rest_framework.test import APIClient

    from apps.core.models import OutboxEvent
    from apps.core.services.infra import process_outbox
    from apps.notifications.whatsapp import ChannelUnavailable
    sent, down = [], {"96555500002"}

    def send(to, text, *, kind):
        if to in down:
            raise ChannelUnavailable(message="down")
        sent.append(to)
    monkeypatch.setattr("apps.notifications.whatsapp.send_platform_text", send)
    monkeypatch.setattr("apps.notifications.whatsapp.platform_available", lambda: True)
    url, staff, c = "/api/v1/platform/settings", client_for(_staff()), APIClient()
    r = staff.patch(url, {"sales_whatsapp": "99990000", "lead_numbers": ["5550 0001", "", "+965 55500002", "55500001", "99990000", "966501234567"]}, format="json")
    assert r.json()["lead_numbers"] == ["96555500001", "96555500002", "96599990000", "966501234567"]
    assert staff.patch(url, {"lead_numbers": ["123"]}, format="json").json()["error"]["code"] == "phone_invalid"
    assert staff.patch(url, {"lead_numbers": ["55500001"] * 11}, format="json").status_code == 400
    assert c.patch(url, {"lead_numbers": []}, format="json").status_code in (401, 403)
    assert len(staff.get(url).json()["lead_numbers"]) == 4                  # none of the refused ones changed it
    assert "55500001" not in c.get("/api/v1/public/site").content.decode()

    body = {"salon_name": "نجوم", "contact_name": "أم سالم", "phone": "55512345", "language": "ar"}
    c.post("/api/v1/public/leads", body, format="json")
    process_outbox()
    assert sorted(sent) == ["96555500001", "96599990000", "966501234567"]   # one that fails does not stop the others
    down.clear()
    OutboxEvent.objects.update(available_at=timezone.now())
    process_outbox()
    assert sent.count("96555500002") == 1 and len(sent) == 4                # tried again alone

    c.post("/api/v1/public/leads", {**body, "branches": 2}, format="json")
    staff.patch(url, {"lead_numbers": []}, format="json")
    process_outbox()
    assert sent[4:] == ["96599990000"]                                      # taken off the list before it was sent


def test_a_long_list_gets_the_notice_sooner(db, monkeypatch):
    from django.core.cache import cache
    from rest_framework.test import APIClient

    from apps.core.models import OutboxEvent
    from apps.platform.models import PlatformSettings
    monkeypatch.setattr("apps.notifications.whatsapp.platform_available", lambda: True)
    PlatformSettings.get()
    PlatformSettings.objects.update(sales_whatsapp="96599990000", lead_numbers=[f"9655550000{n}" for n in range(9)])
    for n in range(1, 7):
        cache.clear()
        assert APIClient().post("/api/v1/public/leads", {"salon_name": "نجوم", "contact_name": "سالم", "phone": "55512345", "language": "ar", "branches": n},
                                format="json").status_code == 201
    more = list(OutboxEvent.objects.filter(topic="platform.lead").order_by("id").values_list("payload__more", flat=True))
    assert more == [False] * 30 + [True] * 10                               # three requests to ten numbers, one notice each, then silence


def test_requests_from_programs_are_kept_and_message_nobody(db, monkeypatch):
    from django.core.cache import cache
    from rest_framework.test import APIClient

    from apps.core.models import OutboxEvent
    from apps.core.services.infra import process_outbox
    from apps.platform.models import PlatformSettings
    from apps.platform.services import leads
    sent = []
    monkeypatch.setattr("apps.notifications.whatsapp.send_platform_text", lambda to, text, *, kind: sent.append(text))
    monkeypatch.setattr("apps.notifications.whatsapp.platform_available", lambda: True)
    monkeypatch.setattr(leads, "ALERTS_AN_HOUR", 2)
    s = PlatformSettings.get()
    s.sales_whatsapp = "96599990000"
    s.save()

    def post(**k):
        cache.clear()                                                       # the hourly limit for one address has its own test
        r = APIClient().post("/api/v1/public/leads", {"salon_name": "نجوم", "contact_name": "سالم", "phone": "55512345", "language": "ar", **k}, format="json")
        assert r.status_code == 201 and r.json() == {"ok": True}, r.content   # a program is not told that it was noticed
        return Lead.objects.first().status
    for odd in ({"language": ""}, {"plan_code": "غير متأكد بعد"}, {"phone": "50000000"}):
        assert post(**odd) == "suspect", odd
    assert not OutboxEvent.objects.filter(topic="platform.lead").exists()
    assert client_for(_staff()).get("/api/v1/platform/dashboard").json()["new_leads"] == 0
    for n in range(1, 6):
        assert post(plan_code="pro", branches=n) == "new"
    process_outbox()
    assert [("طلبات كثيرة" in x) for x in sent] == [False, False, True]     # two requests, one notice, then silence
    assert Lead.objects.count() == 8
