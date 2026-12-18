"""R3 regression: coupon / package / points / stock / plan-limit concurrency.

Real parallel PostgreSQL connections (threads + `transaction=True`) so that
`select_for_update()` row locking is genuinely exercised — SQLite could not
prove any of this. Each test asserts a financial/resource invariant that must
hold no matter how many requests race:

* points      — a customer can never redeem more points than they hold (no negative balance)
* coupon      — a max_uses=1 coupon is accepted by exactly one of N racing sales
* package     — N racing redemptions of a 1-session package consume it at most once
* stock       — concurrent sales can never drive stock below zero (no oversell)
* plan limit  — concurrent branch creation can never exceed the subscription's max_branches
"""
import threading

import pytest
from django.db import connection

from apps.tenancy.context import tenant_context
from tests.conftest import client_for
from tests.test_phase3_operations import open_drawer, salon  # noqa: F401


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)


def _run(n, worker):
    """Start n threads aligned on a barrier so they contend together; join with a timeout."""
    barrier = threading.Barrier(n)

    def wrapped(i):
        barrier.wait()
        try:
            worker(i)
        finally:
            connection.close()

    ts = [threading.Thread(target=wrapped, args=(i,)) for i in range(n)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=40)


def _customer(s, points=0):
    from apps.customers.models import Customer
    from apps.loyalty.models import PointsEntry
    with tenant_context(s["t"].id):
        c = Customer.objects.create(full_name="عميل", phone="96550000001")
        if points:
            PointsEntry.objects.create(customer=c, points=points, kind="gift")
        return c


# --------------------------------------------------------------------------- points
@pytest.mark.django_db(transaction=True)
def test_concurrent_points_redemption_never_goes_negative(salon):
    """100 points, N sales each trying to redeem all 100 at once. The customer row lock must
    serialise the balance read + spend so the wallet never goes negative and points aren't
    redeemed twice."""
    from apps.loyalty.models import LoyaltySettings
    from apps.loyalty.services import points as pts
    s = salon
    with tenant_context(s["t"].id):
        LoyaltySettings.objects.create(enabled=True, points_per_kd=0, point_value="0.010",
                                       min_redeem=50, welcome_points=0)
    c = _customer(s, points=100)   # worth 1.000 KD; cut is 5.000 so each sale pays 4.000 cash
    open_drawer(s)

    N = 5
    results = {"ok": 0, "insufficient": 0, "other": []}
    guard = threading.Lock()

    def worker(i):
        body = {"branch_id": s["b"]["HAW"].id, "customer_id": c.id, "redeem_points": 100,
                "lines": [{"service_id": s["cut"].id, "staff_id": s["staff"][0].id, "qty": 1}],
                "payments": [{"method": "cash", "amount": "4.000"}]}
        r = client_for(s["cashier"], s["t"]).post("/api/v1/pos/checkout", body, format="json",
                                                   HTTP_IDEMPOTENCY_KEY=f"pts-{i}")
        with guard:
            if r.status_code == 201:
                results["ok"] += 1
            elif r.status_code in (400, 409, 422) and b"points_insufficient" in r.content:
                results["insufficient"] += 1
            else:
                results["other"].append((r.status_code, r.content[:200]))

    _run(N, worker)

    assert results["other"] == [], f"unexpected responses: {results['other']}"
    # exactly one sale may spend the 100 points; the rest must be rejected
    assert results["ok"] == 1, results
    assert results["insufficient"] == N - 1
    with tenant_context(s["t"].id):
        assert pts.balance(c) == 0            # never negative, never double-spent
        assert pts.balance(c) >= 0


# --------------------------------------------------------------------------- coupon
@pytest.mark.django_db(transaction=True)
def test_concurrent_single_use_coupon_accepted_once(salon):
    """A max_uses=1 coupon raced by N sales: the row lock + used_count check under it means
    exactly one sale may consume it."""
    from datetime import date, timedelta

    from apps.loyalty.models import Coupon
    s = salon
    today = date.today()
    with tenant_context(s["t"].id):
        Coupon.objects.create(code="ONCE", kind=Coupon.Kind.PERCENT, value=10, max_uses=1,
                              valid_from=today - timedelta(days=1), valid_to=today + timedelta(days=1),
                              min_total="0.000", is_active=True)
    c = _customer(s)
    open_drawer(s)

    N = 5
    res = {"ok": 0, "used_up": 0, "other": []}
    guard = threading.Lock()

    def worker(i):
        body = {"branch_id": s["b"]["HAW"].id, "customer_id": c.id, "coupon_code": "ONCE",
                "lines": [{"service_id": s["wash"].id, "staff_id": s["staff"][0].id, "qty": 1}],
                "payments": [{"method": "cash", "amount": "13.500"}]}  # 15.000 - 10%
        r = client_for(s["cashier"], s["t"]).post("/api/v1/pos/checkout", body, format="json",
                                                   HTTP_IDEMPOTENCY_KEY=f"cpn-{i}")
        with guard:
            if r.status_code == 201:
                res["ok"] += 1
            elif r.status_code in (400, 409, 422) and b"coupon_used_up" in r.content:
                res["used_up"] += 1
            else:
                res["other"].append((r.status_code, r.content[:200]))

    _run(N, worker)

    assert res["other"] == [], f"unexpected responses: {res['other']}"
    assert res["ok"] == 1, res
    assert res["used_up"] == N - 1
    with tenant_context(s["t"].id):
        assert Coupon.objects.get(code="ONCE").used_count == 1


# --------------------------------------------------------------------------- package
@pytest.mark.django_db(transaction=True)
def test_concurrent_package_redemption_consumed_once(salon):
    """A package with ONE session left raced by N redemptions: select_for_update on the package
    row means that last session is consumed at most once; sessions_left never goes negative."""
    from datetime import date, timedelta

    from apps.loyalty.models import CustomerPackage, PackagePlan
    s = salon
    c = _customer(s)
    with tenant_context(s["t"].id):
        plan = PackagePlan.objects.create(service=s["cut"], name_ar="باقة", sessions=2, price="10.000",
                                          validity_days=30, is_active=True)
        # sell the package to the customer, then leave exactly one session remaining
        from apps.pos.models import Invoice, InvoiceLine
        inv = Invoice.objects.create(legal_entity=s["entity"], branch=s["b"]["HAW"], number="PKG-1",
                                     customer=c, subtotal="10.000", discount_total="0.000", total="10.000",
                                     is_credit=False, business_date=date.today(), issued_by=s["cashier"])
        line = InvoiceLine.objects.create(invoice=inv, kind="package", package_plan=plan, name_ar="باقة",
                                          name_en="pkg", qty=1, unit_price="10.000", discount="0.000",
                                          line_total="10.000", unit_cost="0.000")
        pkg = CustomerPackage.objects.create(customer=c, plan=plan, service=s["cut"], sold_on_line=line,
                                             sessions_total=2, sessions_left=1, session_value="5.000",
                                             expires_on=date.today() + timedelta(days=30))
        pkg_id = pkg.id
    open_drawer(s)

    N = 5
    res = {"ok": 0, "used_up": 0, "other": []}
    guard = threading.Lock()

    def worker(i):
        body = {"branch_id": s["b"]["HAW"].id, "customer_id": c.id,
                "lines": [{"service_id": s["cut"].id, "staff_id": s["staff"][0].id, "qty": 1,
                           "redeem_package_id": pkg_id}],
                "payments": []}
        r = client_for(s["cashier"], s["t"]).post("/api/v1/pos/checkout", body, format="json",
                                                   HTTP_IDEMPOTENCY_KEY=f"pkg-{i}")
        with guard:
            if r.status_code == 201:
                res["ok"] += 1
            elif r.status_code in (400, 409, 422) and b"package_used_up" in r.content:
                res["used_up"] += 1
            else:
                res["other"].append((r.status_code, r.content[:200]))

    _run(N, worker)

    assert res["other"] == [], f"unexpected responses: {res['other']}"
    assert res["ok"] == 1, res
    assert res["used_up"] == N - 1
    with tenant_context(s["t"].id):
        assert CustomerPackage.objects.get(id=pkg_id).sessions_left == 0


# --------------------------------------------------------------------------- stock
@pytest.mark.django_db(transaction=True)
def test_concurrent_product_sales_never_oversell(salon):
    """One unit in stock, N sales racing for it. The StockLevel row lock + under-lock check
    means exactly one sale succeeds; stock never goes negative."""
    from apps.inventory.models import Product
    from apps.inventory.services import stock
    s = salon
    with tenant_context(s["t"].id):
        p = Product.objects.create(name_ar="منتج", name_en="prod", sku="SKU1", sale_price="2.000", is_active=True)
        stock.receive(branch_id=s["b"]["HAW"].id, product_id=p.id, qty=1, unit_cost="1.000",
                      source=("test", "seed"))
        pid = p.id
    open_drawer(s)

    N = 5
    res = {"ok": 0, "insufficient": 0, "other": []}
    guard = threading.Lock()

    def worker(i):
        body = {"branch_id": s["b"]["HAW"].id,
                "lines": [{"product_id": pid, "qty": 1}],
                "payments": [{"method": "cash", "amount": "2.000"}]}
        r = client_for(s["cashier"], s["t"]).post("/api/v1/pos/checkout", body, format="json",
                                                   HTTP_IDEMPOTENCY_KEY=f"stk-{i}")
        with guard:
            if r.status_code == 201:
                res["ok"] += 1
            elif r.status_code in (400, 409, 422) and b"stock_insufficient" in r.content:
                res["insufficient"] += 1
            else:
                res["other"].append((r.status_code, r.content[:200]))

    _run(N, worker)

    assert res["other"] == [], f"unexpected responses: {res['other']}"
    assert res["ok"] == 1, res
    assert res["insufficient"] == N - 1
    with tenant_context(s["t"].id):
        from apps.inventory.models import StockLevel
        assert StockLevel.objects.get(branch_id=s["b"]["HAW"].id, product_id=pid).qty == 0


# --------------------------------------------------------------------------- plan limit
@pytest.mark.django_db(transaction=True)
def test_concurrent_branch_creation_respects_plan_limit(salon):
    """With exactly one free branch slot, N racing creations must yield exactly one new branch:
    the Subscription row lock serialises the count+create so the plan limit cannot be exceeded."""
    from apps.platform.models import Subscription
    from apps.tenancy.models import Branch
    s = salon
    with tenant_context(s["t"].id):
        active = Branch.objects.filter(is_active=True).count()   # 3 from onboarding
        sub = Subscription.objects.select_related("plan").get(tenant=s["t"])
        sub.plan.max_branches = active + 1   # leave exactly one free slot
        sub.plan.save(update_fields=["max_branches"])
        ent_id = s["entity"].id

    N = 5
    res = {"ok": 0, "limited": 0, "other": []}
    guard = threading.Lock()

    def worker(i):
        body = {"legal_entity": ent_id, "name_ar": f"فرع{i}", "name_en": f"Branch{i}",
                "code": f"BR{i}", "business_type": "kids"}
        r = client_for(s["owner"], s["t"]).post("/api/v1/org/branches", body, format="json")
        with guard:
            if r.status_code == 201:
                res["ok"] += 1
            elif r.status_code in (400, 409, 422) and b"plan_limit_branches" in r.content:
                res["limited"] += 1
            else:
                res["other"].append((r.status_code, r.content[:200]))

    _run(N, worker)

    assert res["other"] == [], f"unexpected responses: {res['other']}"
    assert res["ok"] == 1, res
    assert res["limited"] == N - 1
    with tenant_context(s["t"].id):
        assert Branch.objects.filter(is_active=True).count() == 4   # never 5+
