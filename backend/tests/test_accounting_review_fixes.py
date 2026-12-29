"""Accounting review, December 2026: one test per confirmed error. Each of them failed before its fix."""
from datetime import date, datetime
from decimal import Decimal as D
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from apps.accounting.models import Expense, FiscalPeriod, FiscalYear, JournalEntry
from apps.accounting.services import finance
from apps.accounting.services.ledger import create_fiscal_year
from apps.accounting.services.posting import Line, post_entry, resolve_role
from apps.catalog.models import ServicePrice
from apps.core.errors import DomainError
from apps.inventory.models import StockLevel, SupplierBill, SupplierPayment
from apps.inventory.services import purchasing
from apps.pos.models import CashSession, Invoice
from apps.pos.services import reports, sales
from apps.pos.services.sales import LineIn, PaymentIn
from apps.staff.models import StaffMember
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Membership

from .test_phase3_operations import balance, checkout, open_drawer
from .test_phase3_operations import salon as base_salon  # noqa: F401
from .test_phase4 import make_product, owner, receive

pytestmark = pytest.mark.django_db
KW = ZoneInfo("Asia/Kuwait")


@pytest.fixture
def salon(base_salon):  # noqa: F811
    from apps.customers.models import Customer
    with tenant_context(base_salon["t"].id):
        ServicePrice.objects.update(valid_from=date(2020, 1, 1))   # the tests travel back to the start of the year
        return {**base_salon, "cust": Customer.objects.create(full_name="هدى", phone="+96555512345")}


@pytest.fixture
def clock(monkeypatch):
    def at(*parts):
        monkeypatch.setattr(timezone, "now", lambda: datetime(*parts, tzinfo=KW))
    return at


def expense(s, amount="5", paid_from="cash", on=None):
    e = s["entity"]
    return finance.record_expense(entity=e, branch=s["b"]["HAW"], expense_date=on or timezone.localdate(), account=resolve_role(e.id, "RENT"),
                                  amount=amount, paid_from=paid_from, description="x", reference="", user=s["owner"])


def drawer(s):
    return CashSession.objects.get(branch=s["b"]["HAW"], status="open")


# ---------- the new fiscal year ----------
def test_books_go_on_in_the_new_year_without_anyone_opening_it(salon, clock):
    s, y = salon, timezone.localdate().year
    open_drawer(s)
    clock(y + 1, 1, 1, 1, 30)   # New Year's night, the 31 December shift is still open
    r = checkout(s, s["cashier"], [{"service_id": s["cut"].id}], [{"method": "cash", "amount": "5.000"}], key="ny")
    assert r.status_code == 201, r.content
    with tenant_context(s["t"].id):
        assert JournalEntry.objects.get(source_type="pos.invoice", event_type="invoice.issued").entry_date == date(y + 1, 1, 1)
        fy = FiscalYear.objects.get(name=str(y + 1))
        assert (fy.start_date, fy.end_date, fy.periods.count()) == (date(y + 1, 1, 1), date(y + 1, 12, 31), 12)


def test_only_years_that_have_started_are_opened_and_closed_periods_stay_closed(salon, clock):
    s, y = salon, timezone.localdate().year
    with tenant_context(s["t"].id):
        def post(on):
            return post_entry(legal_entity_id=s["entity"].id, entry_date=on, lines=[Line("CASH_DRAWER", debit="1"), Line("SERVICE_REVENUE", credit="1")])
        for on in (date(y + 1, 1, 1), date(y - 1, 12, 31), date(y + 50, 1, 1)):
            with pytest.raises(DomainError) as ei:
                post(on)
            assert ei.value.code == "no_fiscal_period"
        FiscalPeriod.objects.update(status="closed")
        clock(y + 2, 3, 1, 12, 0)   # nobody sold anything for a whole year
        post(date(y + 2, 3, 1))
        assert list(FiscalYear.objects.order_by("name").values_list("name", flat=True)) == [str(y), str(y + 1), str(y + 2)]
        with pytest.raises(DomainError) as ei:
            post(date(y, 12, 31))
        assert ei.value.code == "period_closed"


# ---------- cash drawer ----------
def test_cash_expense_lowers_the_expected_cash(salon):
    s = salon
    open_drawer(s)   # float 20
    with tenant_context(s["t"].id):
        expense(s, "5")
        expense(s, "3", paid_from="bank")
        wrong = expense(s, "2")
        last = timezone.localdate().year - 1
        create_fiscal_year(s["entity"], last)
        expense(s, "1", on=date(last, 6, 1))   # paid long before this drawer was opened
        assert sales.expected_cash(drawer(s)) == D("13.000")
        finance.cancel_expense(wrong, reason="typo", user=s["owner"])
        assert sales.expected_cash(drawer(s)) == D("15.000")
        closed = sales.close_session(drawer(s), D("15"), s["owner"])
        assert closed.variance == 0
        assert expense(s, "4").cash_session is None   # no drawer open: recorded as before


# ---------- expenses ----------
def test_a_reversed_accrued_expense_cannot_be_paid_and_leaves_the_profit(salon):
    s, today = salon, timezone.localdate()
    with tenant_context(s["t"].id):
        e = expense(s, "450", paid_from="accrued")
        finance.cancel_expense(e, reason="twice", user=s["owner"])
        with pytest.raises(DomainError) as ei:
            finance.pay_accrued(e, paid_on=today, reference="T1", user=s["owner"])
        assert ei.value.code == "expense_reversed" and Expense.objects.get(id=e.id).paid_on is None
        assert reports.sales(d_from=today, d_to=today, branch_ids=None, show_cost=True)["profit"]["expenses"] == "0.000"


# ---------- depreciation ----------
def test_depreciation_starts_in_the_month_of_purchase_and_reaches_the_full_cost(salon):
    s, y = salon, timezone.localdate().year
    with tenant_context(s["t"].id):
        a = finance.add_asset(entity=s["entity"], branch=None, name="كرسي", acquired_on=date(y, 1, 10), cost="120", residual_value=0, life_months=12,
                              paid_from="bank", reference="", user=s["owner"])
        assert finance.run_depreciation(s["entity"], date(y, 1, 1), s["owner"])["total"] == "10.000"
        for m in range(1, 13):
            finance.run_depreciation(s["entity"], date(y, m, 1), s["owner"])
        assert finance.accumulated(a, date(y, 12, 31)) == D("120.000")


# ---------- year close ----------
def test_a_reopened_year_is_not_shown_as_closed(salon, clock):
    s = salon
    with tenant_context(s["t"].id):
        expense(s, "10", paid_from="bank")
        fy = FiscalYear.objects.get()
        clock(fy.end_date.year + 1, 1, 5, 12, 0)
        je = finance.close_year(fy, s["owner"])
    shown = lambda: owner(s).get(f"/api/v1/accounting/periods?legal_entity_id={s['entity'].id}").json()[0]["closing_entry"]  # noqa: E731
    assert shown() == je.number
    with tenant_context(s["t"].id):
        finance.reopen_year(fy, s["owner"], "late bill")
    assert shown() is None


# ---------- reports ----------
def test_a_later_collection_is_reported_on_the_day_it_was_collected(salon, clock):
    s, y = salon, timezone.localdate().year
    clock(y, 3, 10, 12, 0)
    open_drawer(s)
    with tenant_context(s["t"].id):
        m = Membership.objects.get(user=s["owner"], tenant=s["t"])
        inv = sales.checkout(sales.CheckoutIn(branch=s["b"]["HAW"], lines=[LineIn(service_id=s["cut"].id)], customer_id=s["cust"].id,
                                              payments=[PaymentIn("cash", D("1"))]), user=s["owner"], membership=m)
        clock(y, 4, 5, 12, 0)
        sales.collect(inv, [PaymentIn("cash", D("4"))], user=s["owner"])
        cash = lambda mon: {x["method"]: x["total"] for x in reports.sales(  # noqa: E731
            d_from=date(y, mon, 1), d_to=date(y, mon, 28), branch_ids=None, show_cost=False)["methods"]}
        assert cash(3) == {"cash": "1.000"} and cash(4) == {"cash": "4.000"}


def test_a_return_changes_the_profit_of_its_own_month(salon, clock):
    s, y = salon, timezone.localdate().year
    p = make_product(s, price="3.000")
    receive(s, p["id"], "10", "1.000", "g1")
    clock(y, 3, 10, 12, 0)
    open_drawer(s)
    with tenant_context(s["t"].id):
        staff = StaffMember.objects.first()
        StaffMember.objects.filter(id=staff.id).update(commission_percent=20)
        m = Membership.objects.get(user=s["owner"], tenant=s["t"])
        inv = sales.checkout(sales.CheckoutIn(branch=s["b"]["HAW"], payments=[PaymentIn("cash", D("11"))],
                                              lines=[LineIn(service_id=s["cut"].id, staff_id=staff.id), LineIn(product_id=p["id"], qty=2)]),
                             user=s["owner"], membership=m)
        clock(y, 4, 5, 12, 0)
        sales.credit_note(inv, lines=[(ln.id, ln.line_total, ln.qty if ln.kind == "product" else 0) for ln in inv.lines.all()],
                          reason="r", refund=None, user=s["owner"])
        profit = lambda mon: reports.sales(d_from=date(y, mon, 1), d_to=date(y, mon, 28), branch_ids=None, show_cost=True)["profit"]  # noqa: E731
        mar, apr = profit(3), profit(4)
        assert (mar["cogs"], mar["commissions"], mar["net"]) == ("2.000", "1.000", "8.000")
        assert (apr["cogs"], apr["commissions"], apr["net"]) == ("-2.000", "-1.000", "-8.000")
        for mon, x in ((3, mar), (4, apr)):   # the same profit as the income statement
            assert finance.income_statement(s["entity"], date(y, mon, 1), date(y, mon, 28))["net_profit"] == x["net"]


# ---------- purchases ----------
def test_supplier_payment_after_midnight_has_its_calendar_date(salon, clock):
    s, y = salon, timezone.localdate().year
    p = make_product(s)
    clock(y, 5, 1, 1, 30)
    with tenant_context(s["t"].id):
        purchasing.purchase(branch=s["b"]["HAW"], supplier_name="A", pay="transfer", reference="T", user=s["owner"],
                            lines=[purchasing.PurchaseLineIn(product_id=p["id"], qty=D(1), unit_cost=D(4))])
        assert SupplierPayment.objects.get().paid_on == date(y, 5, 1)
        assert JournalEntry.objects.get(event_type="supplier.paid").entry_date == date(y, 5, 1)


def test_bill_difference_with_the_same_product_on_two_lines(salon):
    """2 lines of 5 at 1.000, 5 of the 10 sold, billed 4.000 more: half to stock, half to cost — not all of it to stock."""
    s = salon
    p = make_product(s)
    open_drawer(s)
    ln = {"product_id": p["id"], "qty": "5", "unit_cost": "1.000"}
    with tenant_context(s["t"].id):
        from apps.inventory.models import Supplier
        sup = Supplier.objects.create(name="A")
        grn = purchasing.receive_goods(branch=s["b"]["HAW"], supplier_id=sup.id, user=s["owner"],
                                       lines=[purchasing.ReceiptLineIn(ln["product_id"], D(5), D(1)) for _ in range(2)])
    assert checkout(s, s["cashier"], [{"product_id": p["id"], "qty": 5}], [{"method": "cash", "amount": "15.000"}]).status_code == 201
    with tenant_context(s["t"].id):
        purchasing.record_bill(receipt=grn, supplier_ref="1", amount="14", accept_difference=True, note="n", user=s["owner"])
        lvl = StockLevel.objects.get(product_id=p["id"])
        assert lvl.qty * lvl.avg_cost == D("7.000")
    assert balance(s, "INVENTORY_RETAIL") == D("7.000") and balance(s, "COGS_PRODUCTS") == D("7.000")


def test_free_goods_can_be_received_and_billed_later(salon):
    s = salon
    p = make_product(s)
    with tenant_context(s["t"].id):
        def buy():
            return purchasing.purchase(branch=s["b"]["HAW"], supplier_name="A", user=s["owner"],
                                       lines=[purchasing.PurchaseLineIn(product_id=p["id"], qty=D(3), unit_cost=D(0))])
        buy()
        assert StockLevel.objects.get(product_id=p["id"]).qty == 3 and SupplierBill.objects.get().amount == 0
        assert not JournalEntry.objects.exists()
        grn = purchasing.receive_goods(branch=s["b"]["HAW"], supplier_id=SupplierBill.objects.get().receipt.supplier_id, user=s["owner"],
                                       lines=[purchasing.ReceiptLineIn(p["id"], D(3), D(0))])
        purchasing.record_bill(receipt=grn, supplier_ref="2", amount="6", accept_difference=True, note="not free", user=s["owner"])
        lvl = StockLevel.objects.get(product_id=p["id"])
        assert lvl.qty * lvl.avg_cost == D("6.000")
    assert balance(s, "INVENTORY_RETAIL") == D("6.000") and balance(s, "AP_SUPPLIERS") == D("-6.000")


# ---------- packages ----------
@pytest.fixture
def package(salon):
    """Sells a package of the service and returns (package, redeem(*quantities))."""
    from apps.loyalty.models import CustomerPackage, PackagePlan
    s = salon
    open_drawer(s)

    def sell(price, sessions):
        with tenant_context(s["t"].id):
            plan = PackagePlan.objects.create(name_ar="p", service=s["cut"], sessions=sessions, price=price)
        r = checkout(s, s["cashier"], [{"package_plan_id": plan.id}], [{"method": "cash", "amount": price}], customer_id=s["cust"].id)
        assert r.status_code == 201, r.content
        with tenant_context(s["t"].id):
            pkg = CustomerPackage.objects.get()

        def redeem(*quantities, key="use"):
            return checkout(s, s["cashier"], [{"service_id": s["cut"].id, "qty": q, "redeem_package_id": pkg.id} for q in quantities],
                            key=key, customer_id=s["cust"].id)
        return pkg, redeem
    return sell


def test_a_package_cannot_be_used_twice_on_one_invoice(salon, package):
    pkg, redeem = package("20.000", 2)
    assert redeem(1).status_code == 201
    r = redeem(1, 1, key="two")   # one session left, two asked for
    assert r.status_code == 422 and r.json()["error"]["code"] == "package_used_up"
    assert redeem(1, key="last").status_code == 201
    with tenant_context(salon["t"].id):
        pkg.refresh_from_db()
        assert pkg.sessions_left == 0 and Invoice.objects.count() == 3
    assert balance(salon, "CONTRACT_LIABILITY_PACKAGES") == 0


@pytest.mark.parametrize("uses", [[(6,)], [(2, 4)], [(1,), (5,)], [(1,), (1,), (1, 3)]])
def test_a_finished_package_leaves_no_liability(salon, package, uses):
    pkg, redeem = package("10.000", 6)   # 1.667 a session; 6 x 1.667 = 10.002
    for i, quantities in enumerate(uses):
        assert redeem(*quantities, key=f"u{i}").status_code == 201
    with tenant_context(salon["t"].id):
        pkg.refresh_from_db()
        assert pkg.sessions_left == 0
    assert balance(salon, "CONTRACT_LIABILITY_PACKAGES") == 0 and balance(salon, "SERVICE_REVENUE") == D("-10.000")
