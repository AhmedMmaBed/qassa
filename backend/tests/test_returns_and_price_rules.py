"""Returns never give back more than was sold, prices need the price permission, and small amounts add up exactly."""
from decimal import Decimal as D

import pytest
from django.db.models import Sum

from apps.accounting.services.integrity import check_books
from apps.core.money import allocate
from apps.inventory.models import StockMove
from apps.loyalty.models import Coupon, LoyaltySettings, PointsEntry
from apps.pos.models import CreditNote, CreditNoteLine, Invoice
from apps.pos.services import sales
from apps.staff.models import CommissionEntry, StaffMember
from apps.tenancy.context import tenant_context

from .conftest import add_member, client_for
from .test_accounting_review_fixes import base_salon, salon  # noqa: F401
from .test_phase3_operations import checkout, open_drawer
from .test_phase4 import make_product, receive

pytestmark = pytest.mark.django_db


def credit(s, inv, lines, refund=None, key="cn"):
    body = {"reason": "return", "lines": lines, **({"refund": {"method": "cash", "amount": refund}} if refund else {})}
    return client_for(s["manager"], s["t"]).post(f"/api/v1/pos/invoices/{inv['id']}/credit-notes", body, format="json", HTTP_IDEMPOTENCY_KEY=key)


def test_the_same_line_twice_cannot_return_more_than_was_sold(salon):  # noqa: F811
    s = salon
    open_drawer(s)
    checkout(s, s["cashier"], [{"service_id": s["wash"].id}, {"service_id": s["cut"].id}], [{"method": "cash", "amount": "20.000"}], key="other")
    inv = checkout(s, s["cashier"], [{"service_id": s["cut"].id}], [{"method": "cash", "amount": "5.000"}], key="sale").json()
    line = {"invoice_line_id": inv["lines"][0]["id"], "amount": "5.000", "restock_qty": 0}
    r = credit(s, inv, [line, line], "10.000")
    assert r.status_code == 422 and r.json()["error"]["code"] == "return_line_twice"
    with tenant_context(s["t"].id):
        assert not CreditNote.objects.exists()
    assert credit(s, inv, [line], "5.000", key="once").status_code == 201


def test_check_books_lists_a_return_above_its_line(salon):  # noqa: F811
    s = salon
    open_drawer(s)
    inv = checkout(s, s["cashier"], [{"service_id": s["cut"].id}], [{"method": "cash", "amount": "5.000"}], key="sale").json()
    line = {"invoice_line_id": inv["lines"][0]["id"], "amount": "5.000", "restock_qty": 0}
    assert credit(s, inv, [line], "5.000").status_code == 201
    with tenant_context(s["t"].id):
        assert not [x for x in check_books(s["entity"]) if x["check"] == "returned_more_than_sold"]
        cn = CreditNote.objects.get()
        CreditNoteLine.objects.create(credit_note=cn, invoice_line_id=line["invoice_line_id"], amount="5.000")   # as the old code left it
        assert [x["documents"] for x in check_books(s["entity"]) if x["check"] == "returned_more_than_sold"] == [[cn.number]]


def test_prices_need_the_price_permission(salon):  # noqa: F811
    s = salon
    p = make_product(s)
    url = f"/api/v1/inventory/products/{p['id']}"
    officer = client_for(add_member(s["t"], "stock@x.test", "inventory_officer", s["b"]["HAW"]), s["t"])
    for change in ({"sale_price": "0.100"}, {"open_price": True}, {"sale_price": None}):
        assert officer.patch(url, change, format="json").status_code == 403
    # the form sends the whole product: the unchanged price does not stop the other fields
    r = officer.patch(url, {"name_ar": "اسم جديد", "sale_price": p["sale_price"], "open_price": False}, format="json")
    assert r.status_code == 200 and r.json()["name_ar"] == "اسم جديد"
    assert client_for(s["owner"], s["t"]).patch(url, {"sale_price": "4.000"}, format="json").json()["sale_price"] == "4.000"


def test_what_the_salon_pays_is_not_open_to_everyone_who_sees_stock(salon):  # noqa: F811
    s = salon
    from apps.tenancy.models import Role
    u = add_member(s["t"], "looker@x.test", "service_provider", s["b"]["HAW"])
    with tenant_context(s["t"].id):
        Role.objects.filter(key="service_provider").update(permissions=["inventory.view"])
    c = client_for(u, s["t"])
    assert c.get(f"/api/v1/inventory/products?branch_id={s['b']['HAW'].id}").status_code == 200
    for path in ("receipts", "purchases", "payables"):
        assert c.get(f"/api/v1/inventory/{path}").status_code == 403
    cashier = client_for(s["cashier"], s["t"])   # records purchases, but does not see what every branch owes
    assert cashier.get("/api/v1/inventory/purchases").status_code == 200
    assert cashier.get("/api/v1/inventory/payables").status_code == 403


@pytest.mark.parametrize("total, weights", [("0.005", [1] * 10), ("0.007", ["0.001"] * 9), ("-0.005", [1] * 10), ("9.999", ["3.333"] * 3), ("0.001", ["5", "0.001"])])
def test_no_share_has_the_wrong_sign_or_exceeds_its_line(total, weights):
    parts = allocate(total, weights)
    assert sum(parts) == D(total)
    assert all(abs(p) <= D(str(w)) and p * D(total) >= 0 for p, w in zip(parts, weights))


def test_a_small_coupon_over_many_lines_sells(salon):  # noqa: F811
    s = salon
    open_drawer(s)
    with tenant_context(s["t"].id):
        from django.utils import timezone
        d = timezone.localdate()
        Coupon.objects.create(code="TINY", kind="amount", value="0.005", valid_from=d.replace(year=d.year - 1), valid_to=d.replace(year=d.year + 1, day=1))
    r = checkout(s, s["cashier"], [{"service_id": s["cut"].id}] * 10, [{"method": "cash", "amount": "49.995"}], key="tiny", coupon_code="TINY")
    assert r.status_code == 201, r.content
    assert all(D(ln["discount"]) >= 0 for ln in r.json()["lines"])


def test_small_returns_take_back_exactly_what_was_earned(salon):  # noqa: F811
    s = salon
    open_drawer(s)
    with tenant_context(s["t"].id):
        LoyaltySettings.objects.update_or_create(defaults={"enabled": True, "points_per_kd": 2, "welcome_points": 0, "tiers": []})
        staff = StaffMember.objects.first()
        StaffMember.objects.filter(id=staff.id).update(commission_percent="10.01")
        from apps.customers.models import Customer
        customer = Customer.objects.first() or Customer.objects.create(full_name="x", phone="96550001234")
    inv = checkout(s, s["cashier"], [{"service_id": s["cut"].id, "staff_id": staff.id}], [{"method": "cash", "amount": "5.000"}], key="sale", customer_id=customer.id).json()
    line = inv["lines"][0]["id"]

    def totals():
        with tenant_context(s["t"].id):
            return (PointsEntry.objects.filter(kind="earn").aggregate(s=Sum("points"))["s"], -(PointsEntry.objects.filter(kind="reverse").aggregate(s=Sum("points"))["s"] or 0),
                    CommissionEntry.objects.aggregate(s=Sum("amount"))["s"])
    assert totals()[0] == 10
    for i in range(4):   # 0.050 each: 0.200 of 5.000 in all, which is worth less than one point
        assert credit(s, inv, [{"invoice_line_id": line, "amount": "0.050"}], key=f"c{i}").status_code == 201
    assert totals()[1] == 1
    assert credit(s, inv, [{"invoice_line_id": line, "amount": "4.800"}], key="rest").status_code == 201
    assert totals()[1] == 10 and totals()[2] == 0


def test_points_are_not_earned_on_what_came_back_before_it_was_paid(salon):  # noqa: F811
    s = salon
    open_drawer(s)
    with tenant_context(s["t"].id):
        LoyaltySettings.objects.update_or_create(defaults={"enabled": True, "points_per_kd": 1, "welcome_points": 0, "tiers": []})
        from apps.customers.models import Customer
        customer = Customer.objects.create(full_name="y", phone="96550001235")
    inv = checkout(s, s["manager"], [{"service_id": s["cut"].id}, {"service_id": s["cut"].id}], [], key="credit", customer_id=customer.id).json()
    assert credit(s, inv, [{"invoice_line_id": inv["lines"][0]["id"], "amount": "5.000"}], key="half").status_code == 201
    with tenant_context(s["t"].id):
        sales.collect(Invoice.objects.get(id=inv["id"]), [sales.PaymentIn("cash", D("5"))], user=s["cashier"])
        assert PointsEntry.objects.get(kind="earn").points == 5
    assert credit(s, inv, [{"invoice_line_id": inv["lines"][1]["id"], "amount": "5.000"}], key="other-half").status_code == 201
    with tenant_context(s["t"].id):
        assert PointsEntry.objects.aggregate(s=Sum("points"))["s"] == 0


def test_stock_entries_equal_the_stock_moves_to_the_fils(salon):  # noqa: F811
    s = salon
    open_drawer(s)
    a, b = make_product(s, sku="A1"), make_product(s, sku="B1")
    for p in (a, b):
        receive(s, p["id"], "10", "0.333500", f"r{p['id']}")
    inv = checkout(s, s["cashier"], [{"product_id": a["id"]}, {"product_id": b["id"]}], [{"method": "cash", "amount": str(2 * D(a["sale_price"]))}], key="goods")
    assert inv.status_code == 201, inv.content
    inv = inv.json()
    assert credit(s, inv, [{"invoice_line_id": x["id"], "amount": x["line_total"], "restock_qty": 1} for x in inv["lines"]]).status_code == 201
    from apps.accounting.models import JournalLine
    with tenant_context(s["t"].id):
        for event, kind in (("invoice.cogs", "sale"), ("credit_note.restock", "return")):
            ledger = JournalLine.objects.filter(entry__event_type=event).aggregate(s=Sum("debit"))["s"]
            assert ledger == abs(StockMove.objects.filter(kind=kind).aggregate(s=Sum("value"))["s"]), event
