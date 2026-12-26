"""Loyalty & Rewards — Phase 3 POS integration:
  * automatic earning on a finalised, fully-paid sale (idempotent per invoice; never blocks checkout),
  * proportional reversal of earned points on a return/credit note,
  * the staff scanner (scan / manual earn / redeem / adjust) with permissions, audit and idempotency,
  * tenant isolation of the scanner.
Runs against real PostgreSQL."""
import pytest
from rest_framework.test import APIClient

from apps.customers.models import Customer
from apps.loyalty.models import LoyaltyLedger, LoyaltyMembership, LoyaltySettings
from apps.loyalty.services import engine
from apps.tenancy.context import tenant_context
from tests.conftest import client_for
from tests.test_phase3_operations import checkout, open_drawer, salon  # noqa: F401

pytestmark = pytest.mark.django_db


def _enable(s):
    with tenant_context(s["t"].id):
        LoyaltySettings.objects.update_or_create(defaults={"rewards_enabled": True})


def _points_program(s, per_kd=10):
    _enable(s)
    c = client_for(s["owner"], s["t"])
    pid = c.post("/api/v1/loyalty/programs",
                 {"kind": "points", "name_ar": "نقاطي", "slug": "pts", "rules": {"points_per_kd": per_kd}},
                 format="json").json()["id"]
    assert c.post(f"/api/v1/loyalty/programs/{pid}/publish").status_code == 200
    return pid


def _customer(s, phone="55500111", name="عميل"):
    with tenant_context(s["t"].id):
        return Customer.objects.create(full_name=name, phone="965" + phone)


def _enroll(s, pid, customer):
    r = client_for(s["owner"], s["t"]).post("/api/v1/loyalty/memberships",
                                            {"program_id": pid, "customer_id": customer.id},
                                            format="json", HTTP_IDEMPOTENCY_KEY=f"en-{customer.id}")
    assert r.status_code == 201, r.content
    return r.json()


# ---------------- automatic earning ----------------
def test_checkout_earns_points_once_for_the_membership(salon):
    s = salon
    pid = _points_program(s)             # 10 points / KWD
    cust = _customer(s)
    mem = _enroll(s, pid, cust)
    open_drawer(s)
    # wash = 15.000 KWD, paid in full with the customer attached
    r = checkout(s, s["cashier"], [{"service_id": s["wash"].id}],
                 [{"method": "cash", "amount": "15.000"}], customer_id=cust.id, key="sale-1")
    assert r.status_code == 201, r.content
    inv = r.json()
    with tenant_context(s["t"].id):
        m = LoyaltyMembership.objects.get(id=mem["id"])
        assert m.points_balance == 150          # 15 KWD * 10
        earns = LoyaltyLedger.objects.filter(membership=m, entry_type="earn", invoice_id=inv["id"])
        assert earns.count() == 1               # exactly one EARN for this invoice
        assert earns.first().idempotency_key == f"earn:{inv['number']}"
        assert engine.reconcile(m)["ok"]


def test_checkout_without_membership_does_not_block_sale(salon):
    s = salon
    _points_program(s)
    cust = _customer(s)                          # enrolled in nothing
    open_drawer(s)
    r = checkout(s, s["cashier"], [{"service_id": s["wash"].id}],
                 [{"method": "cash", "amount": "15.000"}], customer_id=cust.id, key="sale-nm")
    assert r.status_code == 201                   # sale succeeds
    with tenant_context(s["t"].id):
        assert LoyaltyLedger.objects.filter(customer=cust).count() == 0


def test_credit_sale_earns_only_once_paid(salon):
    s = salon
    pid = _points_program(s)
    cust = _customer(s)
    mem = _enroll(s, pid, cust)
    open_drawer(s)
    # credit sale (no payment): manager can sell on credit; no points yet
    r = checkout(s, s["manager"], [{"service_id": s["wash"].id}], [], customer_id=cust.id, key="cr-1")
    assert r.status_code == 201, r.content
    inv = r.json()
    with tenant_context(s["t"].id):
        assert LoyaltyMembership.objects.get(id=mem["id"]).points_balance == 0
    # settle it -> now it earns
    pay = client_for(s["cashier"], s["t"]).post(f"/api/v1/pos/invoices/{inv['id']}/payments",
                                                {"payments": [{"method": "cash", "amount": "15.000"}]},
                                                format="json", HTTP_IDEMPOTENCY_KEY="coll-1")
    assert pay.status_code in (200, 201), pay.content
    with tenant_context(s["t"].id):
        assert LoyaltyMembership.objects.get(id=mem["id"]).points_balance == 150


# ---------------- reversal on return ----------------
def test_return_reverses_points_proportionally(salon):
    s = salon
    pid = _points_program(s)
    cust = _customer(s)
    mem = _enroll(s, pid, cust)
    open_drawer(s)
    inv = checkout(s, s["cashier"], [{"service_id": s["wash"].id}],
                   [{"method": "cash", "amount": "15.000"}], customer_id=cust.id, key="ret-sale").json()
    line_id = inv["lines"][0]["id"]
    # partial return of 5.000 of a 15.000 sale -> reverse floor(150 * 5/15) = 50
    cn = client_for(s["manager"], s["t"]).post(
        f"/api/v1/pos/invoices/{inv['id']}/credit-notes",
        {"reason": "رجع جزء", "lines": [{"invoice_line_id": line_id, "amount": "5.000"}],
         "refund": {"method": "cash", "amount": "5.000"}}, format="json", HTTP_IDEMPOTENCY_KEY="cn-1")
    assert cn.status_code in (200, 201), cn.content
    with tenant_context(s["t"].id):
        m = LoyaltyMembership.objects.get(id=mem["id"])
        assert m.points_balance == 100           # 150 - 50
        assert LoyaltyLedger.objects.filter(membership=m, entry_type="reversal").count() == 1
        assert engine.reconcile(m)["ok"]


def _return(s, inv, amount, key):
    r = client_for(s["manager"], s["t"]).post(f"/api/v1/pos/invoices/{inv['id']}/credit-notes", {
        "reason": "رجع جزء", "lines": [{"invoice_line_id": inv["lines"][0]["id"], "amount": amount}]}, format="json", HTTP_IDEMPOTENCY_KEY=key)
    assert r.status_code == 201, r.content


def test_many_small_returns_take_back_all_the_points(salon):
    s = salon
    cust = _customer(s)
    mem = _enroll(s, _points_program(s, per_kd=1), cust)
    open_drawer(s)
    inv = checkout(s, s["cashier"], [{"service_id": s["wash"].id}], [{"method": "cash", "amount": "15.000"}], customer_id=cust.id, key="sale").json()

    def balance():
        with tenant_context(s["t"].id):
            m = LoyaltyMembership.objects.get(id=mem["id"])
            assert engine.reconcile(m)["ok"]
            return m.points_balance
    assert balance() == 15
    for i in range(20):                      # 0.750 each: less than one point on its own
        _return(s, inv, "0.750", f"cn-{i}")
    assert balance() == 0


def test_spent_points_are_not_taken_from_later_ones(salon):
    s = salon
    cust = _customer(s)
    mem = _enroll(s, _points_program(s, per_kd=1), cust)
    open_drawer(s)
    inv = checkout(s, s["cashier"], [{"service_id": s["wash"].id}], [{"method": "cash", "amount": "15.000"}], customer_id=cust.id, key="sale").json()
    with tenant_context(s["t"].id):
        engine.redeem(LoyaltyMembership.objects.get(id=mem["id"]), points=15)
    _return(s, inv, "10.000", "cn-1")        # its 10 points are spent already
    with tenant_context(s["t"].id):
        engine.earn(LoyaltyMembership.objects.get(id=mem["id"]), points=100)
    _return(s, inv, "5.000", "cn-2")         # takes back its own 5 only
    with tenant_context(s["t"].id):
        assert LoyaltyMembership.objects.get(id=mem["id"]).points_balance == 95


# ---------------- staff scanner ----------------
def test_scan_then_manual_earn_redeem_adjust(salon):
    s = salon
    pid = _points_program(s)
    cust = _customer(s)
    mem = _enroll(s, pid, cust)
    owner = client_for(s["owner"], s["t"])
    # scan by token returns card state (read-only: no balance change)
    sc = owner.post("/api/v1/loyalty/scan", {"token": mem["token"]}, format="json")
    assert sc.status_code == 200 and sc.json()["id"] == mem["id"]
    # manual earn 100, idempotent by reference
    e1 = owner.post("/api/v1/loyalty/earn", {"membership_id": mem["id"], "points": 100, "reference": "r1"},
                    format="json", HTTP_IDEMPOTENCY_KEY="me-1")
    assert e1.status_code == 200 and e1.json()["points_balance"] == 100
    e2 = owner.post("/api/v1/loyalty/earn", {"membership_id": mem["id"], "points": 100, "reference": "r1"},
                    format="json", HTTP_IDEMPOTENCY_KEY="me-2")   # same reference -> no double award
    assert e2.json()["points_balance"] == 100
    # redeem 30 -> 70
    rd = owner.post("/api/v1/loyalty/redeem", {"membership_id": mem["id"], "points": 30, "reference": "rd1"},
                    format="json", HTTP_IDEMPOTENCY_KEY="mr-1")
    assert rd.status_code == 200 and rd.json()["points_balance"] == 70
    # adjust -20 -> 50 (signed)
    aj = owner.post("/api/v1/loyalty/adjust",
                    {"membership_id": mem["id"], "points_delta": -20, "reason": "تصحيح"},
                    format="json", HTTP_IDEMPOTENCY_KEY="ma-1")
    assert aj.status_code == 200 and aj.json()["points_balance"] == 50
    with tenant_context(s["t"].id):
        assert engine.reconcile(LoyaltyMembership.objects.get(id=mem["id"]))["ok"]


def test_manual_redeem_fails_closed_when_insufficient(salon):
    s = salon
    pid = _points_program(s)
    cust = _customer(s)
    mem = _enroll(s, pid, cust)
    r = client_for(s["owner"], s["t"]).post("/api/v1/loyalty/redeem",
                                            {"membership_id": mem["id"], "points": 10},
                                            format="json", HTTP_IDEMPOTENCY_KEY="ins-1")
    assert r.status_code in (400, 409, 422) and r.json()["error"]["code"] == "loyalty_insufficient_balance"


def test_adjust_requires_elevated_permission(salon):
    s = salon
    pid = _points_program(s)
    cust = _customer(s)
    mem = _enroll(s, pid, cust)
    # cashier may earn/redeem but NOT adjust (elevated)
    ok = client_for(s["cashier"], s["t"]).post("/api/v1/loyalty/earn",
                                               {"membership_id": mem["id"], "points": 5},
                                               format="json", HTTP_IDEMPOTENCY_KEY="ce-1")
    assert ok.status_code == 200, ok.content
    denied = client_for(s["cashier"], s["t"]).post("/api/v1/loyalty/adjust",
                                                   {"membership_id": mem["id"], "points_delta": 999, "reason": "x"},
                                                   format="json", HTTP_IDEMPOTENCY_KEY="ca-1")
    assert denied.status_code == 403


def test_scanner_cannot_reach_another_tenant(salon, company_b):
    s = salon
    pid = _points_program(s)
    cust = _customer(s)
    mem = _enroll(s, pid, cust)
    tb, entity_b, bb = company_b
    from tests.conftest import add_member
    owner_b = __import__("apps.identity.models", fromlist=["User"]).User.objects.get(
        memberships__tenant=tb, memberships__role__key="owner")
    with tenant_context(tb.id):
        LoyaltySettings.objects.update_or_create(defaults={"rewards_enabled": True})
    # tenant B scans tenant A's token -> 404 (no leak), and cannot earn onto A's membership
    sc = client_for(owner_b, tb).post("/api/v1/loyalty/scan", {"token": mem["token"]}, format="json")
    assert sc.status_code == 404
    e = client_for(owner_b, tb).post("/api/v1/loyalty/earn", {"membership_id": mem["id"], "points": 100},
                                     format="json", HTTP_IDEMPOTENCY_KEY="xt-1")
    assert e.status_code == 404
    with tenant_context(s["t"].id):
        assert LoyaltyMembership.objects.get(id=mem["id"]).points_balance == 0
