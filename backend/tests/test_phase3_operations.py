"""Phase 3 acceptance: booking without double-booking; POS with server-side prices; examples 1, 3, 4, 7 posted
correctly; cash drawer with segregated variance approval; immutability; permissions."""
import threading
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import connection, transaction
from django.db.models import Sum
from django.utils import timezone

from apps.core.dates import business_date
from apps.accounting.models import JournalEntry, JournalLine
from apps.accounting.services.posting import resolve_role
from apps.catalog.models import Service, ServiceCategory
from apps.catalog.services.pricing import set_price
from apps.identity.models import User
from apps.staff.models import StaffBranch, StaffMember, StaffSkill
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Membership
from tests.conftest import add_member, client_for

pytestmark = pytest.mark.django_db
D = Decimal


@pytest.fixture
def salon(company_a):
    """Kids company, branch HAW: two services with prices, two staff with skills, a cashier, a manager."""
    t, entity, b = company_a
    with tenant_context(t.id):
        cat = ServiceCategory.objects.create(name_ar="قصات", business_type="kids")
        cut = Service.objects.create(category=cat, name_ar="قص", duration_minutes=30)
        wash = Service.objects.create(category=cat, name_ar="غسيل", duration_minutes=15)
        set_price(cut, price="5.000")
        set_price(wash, price="15.000")
        staff = []
        for name in ["منى", "سارة"]:
            s = StaffMember.objects.create(full_name_ar=name)
            StaffBranch.objects.create(staff=s, branch=b["HAW"])
            StaffSkill.objects.create(staff=s, service=cut)
            StaffSkill.objects.create(staff=s, service=wash)
            staff.append(s)
    cashier = add_member(t, "cashier@k.test", "cashier", branch=b["HAW"])
    manager = add_member(t, "bm@k.test", "branch_manager", branch=b["HAW"])
    owner = User.objects.get(memberships__tenant=t, memberships__role__key="owner")
    return dict(t=t, entity=entity, b=b, cut=cut, wash=wash, staff=staff, cashier=cashier, manager=manager, owner=owner)


def balance(s, role):
    """Debit-positive balance of an account role across all posted entries."""
    with tenant_context(s["t"].id):
        acc = resolve_role(s["entity"].id, role)
        agg = JournalLine.objects.filter(account=acc).aggregate(d=Sum("debit"), c=Sum("credit"))
    return (agg["d"] or D(0)) - (agg["c"] or D(0))


def open_drawer(s, user=None, amount="20.000"):
    r = client_for(user or s["cashier"], s["t"]).post("/api/v1/pos/sessions", {"branch_id": s["b"]["HAW"].id,
                                                                              "opening_float": amount}, format="json")
    assert r.status_code == 201, r.content
    return r.json()


def checkout(s, user, lines, payments=(), key="k1", **extra):
    body = {"branch_id": s["b"]["HAW"].id, "lines": lines, "payments": list(payments), **extra}
    return client_for(user, s["t"]).post("/api/v1/pos/checkout", body, format="json", HTTP_IDEMPOTENCY_KEY=key)


def soon(minutes=60):
    return (timezone.now() + timedelta(minutes=minutes)).replace(second=0, microsecond=0)


# ---------- booking ----------
def book(s, start, staff=0, key=None, user=None, items=None):
    body = {"branch_id": s["b"]["HAW"].id, "starts_at": start.isoformat(), "walk_in_name": "يوسف",
            "items": items or [{"service_id": s["cut"].id, "staff_id": s["staff"][staff].id}]}
    return client_for(user or s["cashier"], s["t"]).post("/api/v1/booking/appointments", body, format="json",
                                                         HTTP_IDEMPOTENCY_KEY=key or f"b-{start.isoformat()}-{staff}")


def test_no_double_booking_and_cancel_frees_the_slot(salon):
    s = salon
    t0 = soon()
    r = book(s, t0)
    assert r.status_code == 201, r.content
    a1 = r.json()
    from datetime import datetime
    assert datetime.fromisoformat(a1["ends_at"]) == t0 + timedelta(minutes=30)
    clash = book(s, t0 + timedelta(minutes=15), key="clash")
    assert clash.status_code == 409 and clash.json()["error"]["code"] == "slot_taken"
    assert book(s, t0 + timedelta(minutes=15), staff=1, key="other").status_code == 201  # another person is free
    assert book(s, t0 + timedelta(minutes=30), key="after").status_code == 201          # back-to-back is fine
    c = client_for(s["cashier"], s["t"])
    assert c.post(f"/api/v1/booking/appointments/{a1['id']}/status", {"status": "cancelled"}, format="json").status_code == 422
    assert c.post(f"/api/v1/booking/appointments/{a1['id']}/status", {"status": "cancelled", "reason": "اتصل"},
                  format="json").status_code == 200
    assert book(s, t0, key="freed").status_code == 201


def test_multi_service_visit_is_sequential(salon):
    s = salon
    t0 = soon()
    r = book(s, t0, items=[{"service_id": s["cut"].id, "staff_id": s["staff"][0].id},
                           {"service_id": s["wash"].id, "staff_id": s["staff"][1].id}])
    items = r.json()["items"]
    assert items[1]["starts_at"] == items[0]["ends_at"]
    assert r.json()["ends_at"] == items[1]["ends_at"]


def test_booking_validates_skill_branch_and_business_type(salon):
    s = salon
    with tenant_context(s["t"].id):
        newbie = StaffMember.objects.create(full_name_ar="جديد")
        StaffBranch.objects.create(staff=newbie, branch=s["b"]["HAW"])
        other = StaffMember.objects.create(full_name_ar="فرع آخر")
        StaffSkill.objects.create(staff=other, service=s["cut"])
        womens = Service.objects.create(category=ServiceCategory.objects.create(name_ar="نسائي", business_type="women"),
                                        name_ar="صبغة", duration_minutes=60)
    t0 = soon()
    for items, code in [([{"service_id": s["cut"].id, "staff_id": newbie.id}], "staff_lacks_skill"),
                        ([{"service_id": s["cut"].id, "staff_id": other.id}], "staff_not_in_branch"),
                        ([{"service_id": womens.id, "staff_id": s["staff"][0].id}], "service_not_for_branch")]:
        r = book(s, t0, items=items, key=code)
        assert r.status_code == 422 and r.json()["error"]["code"] == code


def test_status_flow_and_bad_transition(salon):
    s = salon
    a = book(s, soon()).json()
    c = client_for(s["cashier"], s["t"])
    url = f"/api/v1/booking/appointments/{a['id']}/status"
    for st in ["arrived", "in_service", "completed"]:
        assert c.post(url, {"status": st}, format="json").json()["status"] == st
    r = c.post(url, {"status": "booked"}, format="json")
    assert r.status_code == 422 and r.json()["error"]["code"] == "appointment_bad_transition"


@pytest.mark.django_db(transaction=True)
def test_concurrent_bookings_for_the_same_slot_only_one_wins():
    from tests.conftest import make_company
    t, entity, b = make_company("Race", "o@race.test")
    with tenant_context(t.id):
        cat = ServiceCategory.objects.create(name_ar="قصات", business_type="kids")
        cut = Service.objects.create(category=cat, name_ar="قص", duration_minutes=30)
        st = StaffMember.objects.create(full_name_ar="منى")
        StaffBranch.objects.create(staff=st, branch=b["HAW"])
        StaffSkill.objects.create(staff=st, service=cut)
    owner = User.objects.get(email="o@race.test")
    start = soon(120).isoformat()
    results = []

    def go(i):
        r = client_for(owner, t).post("/api/v1/booking/appointments", {
            "branch_id": b["HAW"].id, "starts_at": start, "walk_in_name": f"c{i}",
            "items": [{"service_id": cut.id, "staff_id": st.id}]}, format="json", HTTP_IDEMPOTENCY_KEY=f"race-{i}")
        results.append(r.status_code)
        connection.close()

    threads = [threading.Thread(target=go, args=(i,)) for i in range(6)]
    [th.start() for th in threads]
    [th.join() for th in threads]
    assert sorted(results) == [201, 409, 409, 409, 409, 409]


# ---------- POS + accounting ----------
def test_example_1_cash_service_posts_two_balanced_entries(salon):
    s = salon
    open_drawer(s)
    r = checkout(s, s["cashier"], [{"service_id": s["cut"].id, "staff_id": s["staff"][0].id}],
                 [{"method": "cash", "amount": "5.000"}], expected_total="5.000")
    assert r.status_code == 201, r.content
    inv = r.json()
    assert inv["number"].startswith("INV-") and inv["total"] == "5.000" and inv["state"]["balance"] == "0.000"
    assert balance(s, "CASH_DRAWER") == D("5.000")
    assert balance(s, "SERVICE_REVENUE") == D("-5.000")
    assert balance(s, "AR_CUSTOMERS") == D("0.000")
    with tenant_context(s["t"].id):
        events = set(JournalEntry.objects.filter(source_type__startswith="pos.").values_list("event_type", flat=True))
    assert events == {"invoice.issued", "payment.received"}


def test_example_3_mixed_cash_and_knet(salon):
    s = salon
    open_drawer(s)
    r = checkout(s, s["cashier"], [{"service_id": s["wash"].id}, {"service_id": s["cut"].id}],
                 [{"method": "cash", "amount": "5.000"}, {"method": "knet", "amount": "15.000", "reference": "AUTH77"}])
    assert r.status_code == 201, r.content
    assert balance(s, "CASH_DRAWER") == D("5.000") and balance(s, "KNET_CLEARING") == D("15.000")
    assert balance(s, "SERVICE_REVENUE") == D("-20.000") and balance(s, "AR_CUSTOMERS") == 0
    # card without an approval code is refused
    r = checkout(s, s["cashier"], [{"service_id": s["cut"].id}], [{"method": "knet", "amount": "5.000"}], key="k2")
    assert r.status_code == 422 and r.json()["error"]["code"] == "payment_reference_required"
    # the salon can turn the approval number off: then KNET is accepted without it (transfer still needs one)
    assert client_for(s["owner"], s["t"]).patch("/api/v1/salon-settings", {"knet_reference": False}, format="json").json()["knet_reference"] is False
    r = checkout(s, s["cashier"], [{"service_id": s["cut"].id}], [{"method": "knet", "amount": "5.000"}], key="k3")
    assert r.status_code == 201, r.content
    # returns are refunded in cash only (the salon's rule): KNET is refused, cash from the drawer is accepted
    inv = r.json()
    body = {"reason": "غير راضية", "lines": [{"invoice_line_id": inv["lines"][0]["id"], "amount": "5.000", "restock_qty": 0}],
            "refund": {"method": "knet", "amount": "5.000", "reference": ""}}
    mgr = client_for(s["manager"], s["t"])
    r = mgr.post(f"/api/v1/pos/invoices/{inv['id']}/credit-notes", body, format="json", HTTP_IDEMPOTENCY_KEY="ret-k3")
    assert r.status_code == 422 and r.json()["error"]["code"] == "refund_cash_only"
    body["refund"] = {"method": "cash", "amount": "5.000"}
    r = mgr.post(f"/api/v1/pos/invoices/{inv['id']}/credit-notes", body, format="json", HTTP_IDEMPOTENCY_KEY="ret-k4")
    assert r.status_code == 201, r.content
    out = r.json()
    assert out["credit_notes"][-1]["total"] == "5.000" and out["state"]["balance"] == "0.000"
    assert any(p["direction"] == "out" and p["method"] == "cash" for p in out["payments"])


def test_example_4_credit_sale_then_collection(salon):
    s = salon
    open_drawer(s)
    c = client_for(s["manager"], s["t"])
    cust = c.post("/api/v1/customers", {"full_name": "أم يوسف", "phone": "55551111"}, format="json").json()
    # cashier may not sell on credit
    r = checkout(s, s["cashier"], [{"service_id": s["wash"].id}], customer_id=cust["id"], key="c0")
    assert r.status_code == 422 and r.json()["error"]["code"] == "credit_sale_forbidden"
    # manager may, but only for a known customer
    assert checkout(s, s["manager"], [{"service_id": s["wash"].id}], key="c1").json()["error"]["code"] == "credit_sale_needs_customer"
    r = checkout(s, s["manager"], [{"service_id": s["wash"].id}], customer_id=cust["id"], key="c2")
    inv = r.json()
    assert r.status_code == 201 and inv["is_credit"] and inv["state"]["balance"] == "15.000"
    assert balance(s, "AR_CUSTOMERS") == D("15.000")
    unpaid = c.get("/api/v1/pos/invoices", {"unpaid": "true"}).json()
    assert [x["id"] for x in unpaid] == [inv["id"]]
    r = c.post(f"/api/v1/pos/invoices/{inv['id']}/payments", {"payments": [{"method": "transfer", "amount": "16.000", "reference": "T1"}]},
               format="json", HTTP_IDEMPOTENCY_KEY="p0")
    assert r.status_code == 422 and r.json()["error"]["code"] == "overpayment"
    r = c.post(f"/api/v1/pos/invoices/{inv['id']}/payments", {"payments": [{"method": "transfer", "amount": "15.000", "reference": "T1"}]},
               format="json", HTTP_IDEMPOTENCY_KEY="p1")
    assert r.status_code == 201 and r.json()["state"]["balance"] == "0.000"
    assert balance(s, "AR_CUSTOMERS") == 0 and balance(s, "BANK") == D("15.000")


def test_example_7_partial_return_with_cash_refund(salon):
    s = salon
    open_drawer(s)
    inv = checkout(s, s["cashier"], [{"service_id": s["wash"].id}], [{"method": "cash", "amount": "15.000"}]).json()
    line = inv["lines"][0]["id"]
    # the cashier role has no pos.return
    r = client_for(s["cashier"], s["t"]).post(f"/api/v1/pos/invoices/{inv['id']}/credit-notes",
                                             {"lines": [{"invoice_line_id": line, "amount": "2.000"}], "reason": "x"},
                                             format="json", HTTP_IDEMPOTENCY_KEY="r0")
    assert r.status_code == 403
    m = client_for(s["manager"], s["t"])
    body = {"lines": [{"invoice_line_id": line, "amount": "2.000"}], "reason": "الخدمة ناقصة",
            "refund": {"method": "cash", "amount": "2.000"}}
    r = m.post(f"/api/v1/pos/invoices/{inv['id']}/credit-notes", body, format="json", HTTP_IDEMPOTENCY_KEY="r1")
    assert r.status_code == 201, r.content
    got = r.json()
    assert got["credit_notes"][0]["number"].startswith("CN-") and got["lines"][0]["returned"] == "2.000"
    assert balance(s, "SALES_RETURNS") == D("2.000") and balance(s, "CASH_DRAWER") == D("13.000")
    assert balance(s, "AR_CUSTOMERS") == 0
    # cannot return more than what is left on the line, nor refund more than was paid
    r = m.post(f"/api/v1/pos/invoices/{inv['id']}/credit-notes", {"lines": [{"invoice_line_id": line, "amount": "13.500"}],
                                                                  "reason": "x"}, format="json", HTTP_IDEMPOTENCY_KEY="r2")
    assert r.json()["error"]["code"] == "return_exceeds_line"


def test_prices_come_from_the_server_and_old_invoices_keep_their_price(salon):
    s = salon
    open_drawer(s)
    r = checkout(s, s["cashier"], [{"service_id": s["cut"].id}], [{"method": "cash", "amount": "5.000"}], expected_total="4.000")
    assert r.status_code == 409 and r.json()["error"]["code"] == "price_changed" and r.json()["error"]["details"]["total"] == "5.000"
    inv = checkout(s, s["cashier"], [{"service_id": s["cut"].id}], [{"method": "cash", "amount": "5.000"}], key="k2").json()
    with tenant_context(s["t"].id):
        from apps.catalog.models import ServicePrice
        ServicePrice.objects.filter(service=s["cut"]).update(valid_from=business_date() - timedelta(days=5))
        set_price(s["cut"], price="7.000", valid_from=business_date() + timedelta(days=1))
    again = client_for(s["cashier"], s["t"]).get(f"/api/v1/pos/invoices/{inv['id']}").json()
    assert again["lines"][0]["unit_price"] == "5.000"


def test_cash_requires_open_drawer_and_one_drawer_per_branch(salon):
    s = salon
    r = checkout(s, s["cashier"], [{"service_id": s["cut"].id}], [{"method": "cash", "amount": "5.000"}])
    assert r.status_code == 422 and r.json()["error"]["code"] == "no_open_session"
    open_drawer(s)
    r = client_for(s["manager"], s["t"]).post("/api/v1/pos/sessions", {"branch_id": s["b"]["HAW"].id, "opening_float": "0"}, format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "session_already_open"


def test_drawer_close_variance_needs_another_person_and_posts_over_short(salon):
    s = salon
    sess = open_drawer(s, amount="20.000")
    checkout(s, s["cashier"], [{"service_id": s["cut"].id}], [{"method": "cash", "amount": "5.000"}])
    c = client_for(s["cashier"], s["t"])
    assert c.get("/api/v1/pos/sessions", {"branch_id": s["b"]["HAW"].id}).json()[0]["expected_now"] == "25.000"
    closed = c.post(f"/api/v1/pos/sessions/{sess['id']}/close", {"counted_cash": "24.500"}, format="json").json()
    assert closed["expected_cash"] == "25.000" and closed["variance"] == "-0.500" and closed["variance_status"] == "pending"
    # the cashier has no approval permission; a manager who did not run the drawer approves
    assert c.post(f"/api/v1/pos/sessions/{sess['id']}/approve").status_code == 403
    m = client_for(s["manager"], s["t"])
    r = m.post(f"/api/v1/pos/sessions/{sess['id']}/approve")
    assert r.status_code == 200 and r.json()["variance_status"] == "approved"
    assert balance(s, "CASH_OVER_SHORT") == D("0.500") and balance(s, "CASH_DRAWER") == D("4.500")


def test_manager_cannot_approve_own_drawer(salon):
    s = salon
    sess = open_drawer(s, user=s["manager"], amount="10.000")
    m = client_for(s["manager"], s["t"])
    m.post(f"/api/v1/pos/sessions/{sess['id']}/close", {"counted_cash": "11.000"}, format="json")
    r = m.post(f"/api/v1/pos/sessions/{sess['id']}/approve")
    assert r.status_code == 422 and r.json()["error"]["code"] == "variance_self_approval"


def test_discount_limit_and_override(salon):
    s = salon
    open_drawer(s)
    line = [{"service_id": s["wash"].id, "discount": "3.000"}]  # 20%
    r = checkout(s, s["cashier"], line, [{"method": "cash", "amount": "12.000"}])
    assert r.status_code == 422 and r.json()["error"]["code"] == "discount_over_limit"
    Membership.objects.filter(user=s["cashier"]).update(discount_limit_percent=20)
    r = checkout(s, s["cashier"], line, [{"method": "cash", "amount": "12.000"}], key="k2")
    assert r.status_code == 201 and r.json()["discount_total"] == "3.000"
    assert balance(s, "SERVICE_REVENUE") == D("-12.000")  # revenue is net of the discount
    r = checkout(s, s["manager"], [{"service_id": s["wash"].id, "discount": "10.000"}], [{"method": "cash", "amount": "5.000"}], key="k3")
    assert r.status_code == 201  # branch manager has pos.discount.override


def test_appointment_to_invoice_once(salon):
    s = salon
    open_drawer(s)
    a = book(s, soon()).json()
    # not yet served: no invoice (revenue would be recognised before the service — accountant's review)
    r = checkout(s, s["cashier"], [{"service_id": s["cut"].id, "staff_id": s["staff"][0].id}],
                 [{"method": "cash", "amount": "5.000"}], appointment_id=a["id"], key="k0")
    assert r.json()["error"]["code"] == "appointment_not_billable"
    m = client_for(s["manager"], s["t"])
    for st in ("in_service", "completed"):
        m.post(f"/api/v1/booking/appointments/{a['id']}/status", {"status": st}, format="json")
    r = checkout(s, s["cashier"], [{"service_id": s["cut"].id, "staff_id": s["staff"][0].id}],
                 [{"method": "cash", "amount": "5.000"}], appointment_id=a["id"])
    assert r.status_code == 201
    got = client_for(s["cashier"], s["t"]).get(f"/api/v1/booking/appointments/{a['id']}").json()
    assert got["status"] == "invoiced" and got["invoice_id"] == r.json()["id"]
    r = checkout(s, s["cashier"], [{"service_id": s["cut"].id}], [{"method": "cash", "amount": "5.000"}],
                 appointment_id=a["id"], key="k2")
    assert r.status_code == 409 and r.json()["error"]["code"] == "appointment_already_invoiced"


def test_checkout_is_idempotent_and_overpayment_refused(salon):
    s = salon
    open_drawer(s)
    args = (s, s["cashier"], [{"service_id": s["cut"].id}], [{"method": "cash", "amount": "5.000"}])
    r1, r2 = checkout(*args, key="same"), checkout(*args, key="same")
    assert r1.json()["id"] == r2.json()["id"] and r2.headers.get("Idempotent-Replay") == "true"
    assert balance(s, "CASH_DRAWER") == D("5.000")
    r = checkout(s, s["cashier"], [{"service_id": s["cut"].id}], [{"method": "cash", "amount": "6.000"}], key="over")
    assert r.status_code == 422 and r.json()["error"]["code"] == "overpayment"


def test_issued_documents_are_immutable_in_the_database(salon):
    s = salon
    open_drawer(s)
    inv = checkout(s, s["cashier"], [{"service_id": s["cut"].id}], [{"method": "cash", "amount": "5.000"}]).json()
    for sql in ["UPDATE pos_invoice SET total = 1 WHERE id = %s", "DELETE FROM pos_payment WHERE invoice_id = %s",
                "UPDATE pos_invoiceline SET unit_price = 0 WHERE invoice_id = %s"]:
        with pytest.raises(Exception, match="immutable"), transaction.atomic(), connection.cursor() as cur:
            cur.execute(sql, [inv["id"]])


def test_branch_scope_on_pos_and_booking(salon):
    s = salon
    other = s["b"]["SAL"].id
    c = client_for(s["cashier"], s["t"])
    r = c.post("/api/v1/pos/checkout", {"branch_id": other, "lines": [{"service_id": s["cut"].id}]}, format="json",
               HTTP_IDEMPOTENCY_KEY="x")
    assert r.status_code == 403
    assert c.get("/api/v1/booking/appointments", {"branch_id": other}).status_code == 403


def test_close_by_counting_notes_and_coins(salon):
    s = salon
    sess = open_drawer(s, amount="20.000")
    checkout(s, s["cashier"], [{"service_id": s["cut"].id}], [{"method": "cash", "amount": "5.000"}])
    c = client_for(s["cashier"], s["t"])
    # 1×20 + 4×1 + 1×0.500 + 4×0.100 + 2×0.050 = 25.000; a typed total is ignored when a count is sent
    count = {"20.000": 1, "1.000": 4, "0.500": 1, "0.100": 4, "0.050": 2}
    r = c.post(f"/api/v1/pos/sessions/{sess['id']}/close", {"denominations": count, "counted_cash": "999"}, format="json")
    assert r.status_code == 200, r.content
    assert r.json()["counted_cash"] == "25.000" and r.json()["variance"] == "0.000" and r.json()["variance_status"] == "none"
    assert r.json()["denominations"] == count


def test_count_rejects_unknown_denomination(salon):
    s = salon
    sess = open_drawer(s)
    r = client_for(s["cashier"], s["t"]).post(f"/api/v1/pos/sessions/{sess['id']}/close", {"denominations": {"3.000": 1}}, format="json")
    assert r.status_code == 422 and r.json()["error"]["code"] == "denomination_unknown"


def test_sale_after_midnight_is_booked_on_its_calendar_date_not_the_shift(salon, monkeypatch):
    """Accountant's review: 02:00 on 1 January belongs to the 31 December shift but to January in the books."""
    import datetime as dt
    from django.utils import timezone as tz
    from apps.accounting.models import JournalEntry
    from apps.accounting.services.ledger import create_fiscal_year
    from apps.pos.models import Invoice
    s = salon
    y = business_date().year   # the new year is always the next one, so the prices and the books already exist
    with tenant_context(s["t"].id):
        from apps.accounting.models import FiscalYear
        for n in (y, y + 1):
            if not FiscalYear.objects.filter(legal_entity=s["entity"], start_date__year=n).exists():
                create_fiscal_year(s["entity"], n)
    moment = tz.make_aware(dt.datetime(y + 1, 1, 1, 2, 0))
    monkeypatch.setattr(tz, "now", lambda: moment)
    open_drawer(s)
    r = checkout(s, s["cashier"], [{"service_id": s["wash"].id}], [{"method": "cash", "amount": "15.000"}], key="nye")
    assert r.status_code == 201, r.content
    with tenant_context(s["t"].id):
        inv = Invoice.objects.get(id=r.json()["id"])
        assert inv.business_date == dt.date(y, 12, 31)                       # the shift
        dates = set(JournalEntry.objects.filter(source_id=str(inv.id), source_type="pos.invoice").values_list("entry_date", flat=True))
        assert dates == {dt.date(y + 1, 1, 1)}                                   # the books


def test_knet_refund_after_settlement_is_owed_to_the_provider_until_deducted(salon):
    """Accountant's review: once the provider has paid the bank, a refund can't come out of the old clearing balance."""
    s = salon
    open_drawer(s)
    inv = checkout(s, s["cashier"], [{"service_id": s["wash"].id}], [{"method": "knet", "amount": "15.000", "reference": "K1"}]).json()
    o = client_for(s["owner"], s["t"])
    q = f"?legal_entity_id={s['entity'].id}"
    today = timezone.localdate().isoformat()   # entries are dated by the calendar, not the shift
    st = o.post(f"/api/v1/accounting/settlements{q}", {"channel": "knet", "settled_on": today, "gross": "15.000", "fees": "0.150",
                                                       "reference": "ST1"}, format="json", HTTP_IDEMPOTENCY_KEY="st1")
    assert st.status_code == 201, st.content
    assert balance(s, "KNET_CLEARING") == 0
    m = client_for(s["manager"], s["t"])
    r = m.post(f"/api/v1/pos/invoices/{inv['id']}/credit-notes", {"lines": [{"invoice_line_id": inv["lines"][0]["id"], "amount": "5.000"}],
                                                                   "reason": "x", "refund": {"method": "knet", "amount": "5.000", "reference": "RF1"}},
               format="json", HTTP_IDEMPOTENCY_KEY="rk")
    assert r.status_code == 422 and r.json()["error"]["code"] == "refund_cash_only"   # new returns: cash only
    # a KNET refund recorded before that rule (or by the gateway) still books against the provider correctly
    from apps.core.dates import business_date
    from apps.pos.models import Invoice, Payment
    from apps.pos.services import ledger
    from apps.tenancy.context import tenant_context
    with tenant_context(s["t"].id):
        iv = Invoice.objects.get(id=inv["id"])
        p = Payment.objects.create(branch_id=iv.branch_id, invoice=iv, direction="out", method="knet", amount=D("5.000"),
                                   reference="RF1", business_date=business_date(), received_by=s["manager"])
        ledger.post_payment(p, iv, s["manager"])
    assert balance(s, "KNET_CLEARING") == 0 and balance(s, "PSP_PAYABLE") == D("-5.000")     # owed to the provider
    # next settlement: 20 of new sales, provider deducts the 5 refund and 0.200 fees -> bank gets 14.800
    checkout(s, s["cashier"], [{"service_id": s["wash"].id}, {"service_id": s["cut"].id}],
             [{"method": "knet", "amount": "20.000", "reference": "K2"}], key="k2")
    assert o.post(f"/api/v1/accounting/settlements{q}", {"channel": "knet", "settled_on": today, "gross": "20.000", "fees": "0.200",
                                                         "refunds": "6.000", "reference": "ST2"}, format="json", HTTP_IDEMPOTENCY_KEY="st2x").json()["error"]["code"] == "settlement_refunds_exceed"
    assert o.post(f"/api/v1/accounting/settlements{q}", {"channel": "knet", "settled_on": today, "gross": "20.000", "fees": "0.200",
                                                         "refunds": "5.000", "reference": "ST2"}, format="json", HTTP_IDEMPOTENCY_KEY="st2").status_code == 201
    assert balance(s, "PSP_PAYABLE") == 0 and balance(s, "KNET_CLEARING") == 0
    assert balance(s, "BANK") == D("14.850") + D("14.800")


def test_invoice_lines_carry_the_staff_name_for_the_receipt(salon):
    s = salon
    open_drawer(s)
    stylist = s["staff"][0]
    r = checkout(s, s["cashier"], [{"service_id": s["cut"].id, "staff_id": stylist.id}], [{"method": "cash", "amount": "5.000"}], key="rcpt")
    line = r.json()["lines"][0]
    assert line["staff_name_ar"] == stylist.full_name_ar and line["staff_name_en"]


def test_shift_report_totals_payments_and_per_staff(salon):
    s = salon
    sess = open_drawer(s)
    a, b = s["staff"][0], s["staff"][1]
    c = client_for(s["cashier"], s["t"])
    checkout(s, s["cashier"], [{"service_id": s["cut"].id, "staff_id": a.id}], [{"method": "cash", "amount": "5.000"}], key="r1")
    lines = [{"service_id": s["cut"].id, "staff_id": a.id}, {"service_id": s["wash"].id, "staff_id": b.id}]
    total = c.post("/api/v1/pos/quote", {"branch_id": s["b"]["HAW"].id, "lines": lines}, format="json").json()["total"]
    r2 = checkout(s, s["cashier"], lines, [{"method": "knet", "amount": total, "reference": "A1"}], key="r2")
    assert r2.status_code == 201, r2.content
    r = c.get(f"/api/v1/pos/sessions/{sess['id']}/report").json()
    assert r["invoices"] == 2 and r["transactions"] == 2
    assert D(r["sales_total"]) == D("5.000") + D(total)
    by = {x["staff_id"]: x for x in r["staff"]}
    assert by[a.id]["invoices"] == 2 and by[b.id]["invoices"] == 1
    assert {p["method"]: p["in"] for p in r["payments"]} == {"cash": "5.000", "knet": total}
    da = {x["staff_id"]: x for x in r["staff_detail"]}[a.id]
    assert da["count"] == 2 and sorted(x["method"] for x in da["sales"]) == ["cash", "knet"]
    assert {t["method"]: t["amount"] for t in da["totals"]}["cash"] == "5.000"


def test_no_sale_of_any_kind_while_the_shift_is_closed(salon):
    s = salon
    r = checkout(s, s["cashier"], [{"service_id": s["cut"].id}], [{"method": "knet", "amount": "5.000", "reference": "A9"}], key="ns")
    assert r.status_code == 422 and r.json()["error"]["code"] == "no_open_session"


def test_shift_without_any_cash_closes_without_a_count(salon):
    s = salon
    sess = open_drawer(s, amount="0")
    lines = [{"service_id": s["cut"].id}]
    checkout(s, s["cashier"], lines, [{"method": "knet", "amount": "5.000", "reference": "K1"}], key="nc")
    r = client_for(s["cashier"], s["t"]).post(f"/api/v1/pos/sessions/{sess['id']}/close", {}, format="json")
    assert r.status_code == 200, r.content
    assert r.json()["counted_cash"] == "0.000" and r.json()["variance_status"] == "none"
    sess2 = open_drawer(s, amount="10")
    r = client_for(s["cashier"], s["t"]).post(f"/api/v1/pos/sessions/{sess2['id']}/close", {}, format="json")
    assert r.status_code == 422 and r.json()["error"]["code"] == "count_required"


def test_open_price_service_takes_the_price_typed_at_the_till(salon):
    s = salon
    open_drawer(s)
    svc = s["cut"]
    svc.open_price = True
    svc.save(update_fields=["open_price"])
    a = s["staff"][0]
    r = checkout(s, s["cashier"], [{"service_id": svc.id, "staff_id": a.id}], [{"method": "cash", "amount": "5.000"}], key="os0")
    assert r.status_code == 422 and r.json()["error"]["code"] == "price_required"
    r = checkout(s, s["cashier"], [{"service_id": svc.id, "staff_id": a.id, "unit_price": "12.500"}], [{"method": "cash", "amount": "12.500"}], key="os1")
    assert r.status_code == 201, r.content
    assert r.json()["lines"][0]["unit_price"] == "12.500" and r.json()["total"] == "12.500"
    # a fixed-price service ignores a typed price
    r = checkout(s, s["cashier"], [{"service_id": s["wash"].id, "unit_price": "0.100"}], [{"method": "cash", "amount": "15.000"}], key="os2")
    assert r.status_code == 201, r.content
    assert r.json()["lines"][0]["unit_price"] != "0.100"


def test_salon_payment_methods(salon):
    """The owner adds a method (e.g. Tabby); the till sells with it; it books to 'other payment methods' clearing."""
    s = salon
    sess = open_drawer(s)
    o = client_for(s["owner"], s["t"])
    assert client_for(s["cashier"], s["t"]).post("/api/v1/pos/payment-methods", {"name_ar": "تابي"}, format="json").status_code == 403
    tabby = o.post("/api/v1/pos/payment-methods", {"name_ar": "تابي", "name_en": "Tabby"}, format="json").json()
    deema = o.post("/api/v1/pos/payment-methods", {"name_ar": "ديمة", "needs_reference": True}, format="json").json()
    assert [m["name_ar"] for m in client_for(s["cashier"], s["t"]).get("/api/v1/pos/payment-methods").json()] == ["تابي", "ديمة"]
    r = checkout(s, s["cashier"], [{"service_id": s["cut"].id}], [{"method": "custom", "method_id": tabby["id"], "amount": "5.000"}], key="tb1")
    assert r.status_code == 201, r.content
    pay = r.json()["payments"][0]
    assert pay["method"] == "custom" and pay["name_ar"] == "تابي" and pay["name_en"] == "Tabby"
    assert balance(s, "OTHER_PAYMENTS_CLEARING") == D("5.000")
    # a method that asks for a transaction number
    r = checkout(s, s["cashier"], [{"service_id": s["cut"].id}], [{"method": "custom", "method_id": deema["id"], "amount": "5.000"}], key="dm1")
    assert r.json()["error"]["code"] == "payment_reference_required"
    # unknown or switched-off methods are refused
    assert checkout(s, s["cashier"], [{"service_id": s["cut"].id}], [{"method": "custom", "amount": "5.000"}], key="x1").json()["error"]["code"] == "payment_method_unknown"
    o.patch(f"/api/v1/pos/payment-methods/{tabby['id']}", {"is_active": False}, format="json")
    r = checkout(s, s["cashier"], [{"service_id": s["cut"].id}], [{"method": "custom", "method_id": tabby["id"], "amount": "5.000"}], key="tb2")
    assert r.json()["error"]["code"] == "payment_method_unknown"
    # the shift report shows it by name
    rep = client_for(s["manager"], s["t"]).get(f"/api/v1/pos/sessions/{sess["id"]}/report").json()
    row = next(p for p in rep["payments"] if p["method"].startswith("custom:"))
    assert row["name_ar"] == "تابي" and row["net"] == "5.000"


def test_a_forgotten_refund_is_recorded_later_once(salon):
    s = salon
    open_drawer(s)
    inv = checkout(s, s["cashier"], [{"service_id": s["wash"].id}], [{"method": "cash", "amount": "15.000"}]).json()
    url, m = f"/api/v1/pos/invoices/{inv['id']}", client_for(s["manager"], s["t"])

    def give(amount, key, c=m, method="cash"):
        return c.post(f"{url}/refunds", {"method": method, "amount": amount}, format="json", HTTP_IDEMPOTENCY_KEY=key)

    def code(r):
        return r.json()["error"]["code"]
    assert code(give("1", "g0")) == "refund_more_than_owed"            # nothing was returned
    assert m.post(f"{url}/credit-notes", {"lines": [{"invoice_line_id": inv["lines"][0]["id"], "amount": "15.000"}], "reason": "x"},
                  format="json", HTTP_IDEMPOTENCY_KEY="cn").json()["state"]["balance"] == "-15.000"
    assert balance(s, "CASH_DRAWER") == D("15") and balance(s, "AR_CUSTOMERS") == D("-15")
    assert give("5", "g1", client_for(s["cashier"], s["t"])).status_code == 403
    assert code(give("15.001", "g2")) == "refund_more_than_owed" and code(give("0", "g3")) == "payment_empty"
    assert give("5", "g4", method="knet").status_code == 400 and code(give("5", "g5", method="gift")) == "refund_no_gift_card"
    first, again = give("5", "g6"), give("5", "g6")                     # the same press twice
    assert first.status_code == again.status_code == 201 and again.json()["state"]["balance"] == "-10.000"
    assert give("10", "g7").json()["state"]["balance"] == "0.000" and code(give("0.001", "g8")) == "refund_more_than_owed"
    assert balance(s, "CASH_DRAWER") == 0 and balance(s, "AR_CUSTOMERS") == 0
    with tenant_context(s["t"].id):
        from apps.pos.models import Payment
        from apps.pos.services import sales
        back = Payment.objects.filter(direction="out")
        assert back.count() == 2 and all(p.credit_note_id and p.cash_session_id for p in back)
        shift = sales.open_session_for(back[0].branch_id)
        assert sales.expected_cash(shift) == shift.opening_float           # the count will not show a shortage


def test_a_later_refund_needs_an_open_drawer_and_the_same_company(salon):
    s = salon
    open_drawer(s)
    inv = checkout(s, s["cashier"], [{"service_id": s["wash"].id}], [{"method": "cash", "amount": "15.000"}]).json()
    m = client_for(s["manager"], s["t"])
    m.post(f"/api/v1/pos/invoices/{inv['id']}/credit-notes", {"lines": [{"invoice_line_id": inv["lines"][0]["id"], "amount": "5.000"}], "reason": "x"},
           format="json", HTTP_IDEMPOTENCY_KEY="cn")
    with tenant_context(s["t"].id):
        from apps.pos.models import Invoice
        from apps.pos.services import sales
        sales.close_session(sales.open_session_for(Invoice.objects.get(id=inv["id"]).branch_id), D("15"), s["owner"])
    r = m.post(f"/api/v1/pos/invoices/{inv['id']}/refunds", {"method": "cash", "amount": "5"}, format="json", HTTP_IDEMPOTENCY_KEY="g")
    assert r.json()["error"]["code"] == "no_open_session" and balance(s, "AR_CUSTOMERS") == D("-5")
    assert m.post("/api/v1/pos/invoices/99999999/refunds", {"method": "cash", "amount": "5"}, format="json", HTTP_IDEMPOTENCY_KEY="g9").status_code == 404
