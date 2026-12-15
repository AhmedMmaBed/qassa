"""Instalments: split what a customer owes into dated parts; payments settle them oldest first; WhatsApp reminders
before the date and when late; nothing is sent once paid."""
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from apps.core.dates import business_date
from apps.core.services.infra import process_outbox
from apps.customers.models import Customer
from apps.notifications.auto import queue_installments
from apps.notifications.models import MessagingSettings, WhatsAppChannel
from apps.pos.services.installments import add_months, split
from apps.tenancy.context import tenant_context
from tests.conftest import client_for
from tests.test_feedback_winback import due_now
from tests.test_phase3_operations import balance, checkout, open_drawer, salon  # noqa: F401
from tests.test_whatsapp import FakeEvolution, gw  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture
def s(salon, gw):  # noqa: F811
    with tenant_context(salon["t"].id):
        WhatsAppChannel.objects.create(instance_name="qassa-in", state="open")
        salon["cust"] = Customer.objects.create(full_name="نورة سالم", phone="96555552222")
    gw.instances["qassa-in"] = "open"
    salon["gw"] = gw
    open_drawer(salon)
    return salon


def owed(s, paid="5.000"):
    """A 20.000 visit, 5.000 paid now, 15.000 owed."""
    r = checkout(s, s["manager"], [{"service_id": s["wash"].id}, {"service_id": s["cut"].id}],
                 [{"method": "cash", "amount": paid}], customer_id=s["cust"].id, key=f"o{paid}")
    assert r.status_code == 201, r.content
    return r.json()


def test_split_and_months():
    assert split(D("10.000"), 3) == [D("3.333"), D("3.333"), D("3.334")]
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)


def test_plan_payments_and_status(s):
    inv = owed(s)
    m = client_for(s["manager"], s["t"])
    url = f"/api/v1/pos/invoices/{inv['id']}/installments"
    first = business_date() + timedelta(days=10)
    # a cashier can't give credit
    assert client_for(s["cashier"], s["t"]).post(url, {"parts": 3, "first_due": first.isoformat()}, format="json",
                                                 HTTP_IDEMPOTENCY_KEY="x0").status_code == 403
    assert m.post(url, {"amounts": ["5.000", "5.000"], "first_due": first.isoformat()}, format="json",
                  HTTP_IDEMPOTENCY_KEY="x1").json()["error"]["code"] == "installments_must_add_up"
    assert m.post(url, {"parts": 3, "first_due": (business_date() - timedelta(days=1)).isoformat()}, format="json",
                  HTTP_IDEMPOTENCY_KEY="x2").json()["error"]["code"] == "installments_date_past"
    r = m.post(url, {"parts": 3, "first_due": first.isoformat()}, format="json", HTTP_IDEMPOTENCY_KEY="x3")
    assert r.status_code == 201, r.content
    p = r.json()
    assert [i["amount"] for i in p["items"]] == ["5.000", "5.000", "5.000"] and p["left"] == "15.000"
    assert [i["due_date"] for i in p["items"]] == [first.isoformat(), add_months(first, 1).isoformat(), add_months(first, 2).isoformat()]
    assert m.post(url, {"parts": 3, "first_due": first.isoformat()}, format="json", HTTP_IDEMPOTENCY_KEY="x4").json()["error"]["code"] == "installments_exist"
    # 7.000 paid: part 1 settled, part 2 partly
    m.post(f"/api/v1/pos/invoices/{inv['id']}/payments", {"payments": [{"method": "cash", "amount": "7.000"}]}, format="json",
           HTTP_IDEMPOTENCY_KEY="pay1")
    p = m.get(url).json()["plan"]
    assert [i["status"] for i in p["items"]] == ["paid", "partial", "due"] and p["left"] == "8.000"
    assert p["next"]["seq"] == 2 and p["next"]["left"] == "3.000"
    # the debt is the invoice's: nothing extra in the books
    assert balance(s, "AR_CUSTOMERS") == D("8.000")
    rows = m.get("/api/v1/pos/installments").json()
    assert [r["invoice_id"] for r in rows] == [inv["id"]]
    assert m.get("/api/v1/pos/installments", {"show": "late"}).json() == []
    # cancelling keeps the debt
    assert m.delete(url).status_code == 204
    assert m.get(url).json()["plan"] is None and balance(s, "AR_CUSTOMERS") == D("8.000")


def test_reminders_before_and_when_late_never_after_paid(s):
    inv = owed(s)
    m = client_for(s["manager"], s["t"])
    today = business_date()
    first = today + timedelta(days=5)
    m.post(f"/api/v1/pos/invoices/{inv['id']}/installments", {"parts": 2, "first_due": first.isoformat()}, format="json",
           HTTP_IDEMPOTENCY_KEY="r1")
    assert queue_installments(today) == 0                       # too early
    assert queue_installments(first - timedelta(days=2)) == 1   # default: 2 days before
    assert queue_installments(first - timedelta(days=2)) == 0   # once
    due_now(); process_outbox()
    msg = s["gw"].sent[-1][2]
    assert "القسط 1 من 2" in msg and "7.500" in msg and inv["number"] in msg
    assert queue_installments(first + timedelta(days=1)) == 1   # a day late
    due_now(); process_outbox()
    assert "لم يُسدَّد" in s["gw"].sent[-1][2]
    # paid in full: the 7-days-late reminder is queued by date but sends nothing
    m.post(f"/api/v1/pos/invoices/{inv['id']}/payments", {"payments": [{"method": "cash", "amount": "15.000"}]}, format="json",
           HTTP_IDEMPOTENCY_KEY="r2")
    n = len(s["gw"].sent)
    queue_installments(first + timedelta(days=7)); due_now(); process_outbox()
    assert len(s["gw"].sent) == n
    # switched off by the salon
    with tenant_context(s["t"].id):
        MessagingSettings.objects.update(installment_reminder=False)
    assert queue_installments(add_months(first, 1) - timedelta(days=2)) == 0


def test_remind_now_button(s):
    inv = owed(s)
    m = client_for(s["manager"], s["t"])
    p = m.post(f"/api/v1/pos/invoices/{inv['id']}/installments", {"parts": 2, "first_due": business_date().isoformat()},
               format="json", HTTP_IDEMPOTENCY_KEY="b1").json()
    r = m.post(f"/api/v1/pos/installments/{p['id']}/remind")
    assert r.status_code == 200 and r.json()["sent"] and "القسط 1 من 2" in s["gw"].sent[-1][2]
