"""D-024: cash to the nearest 5 fils. The invoice never changes; the drawer, the customer's balance and the books always agree."""
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.db import DatabaseError, IntegrityError, transaction

from apps.accounting.models import JournalEntry
from apps.accounting.services import finance, treasury
from apps.accounting.services.integrity import check_books
from apps.core.dates import accounting_date, business_date
from apps.customers.models import Customer
from apps.features.models import Feature, TenantFeature
from apps.finance.services.reports import cash_flow
from apps.pos.models import Invoice, Payment
from apps.pos.services import bad_debts, receivables, rounding, sales
from apps.pos.services.shift_report import shift_report
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Membership, SalonSettings
from tests.conftest import add_member
from tests.test_concurrency import run_parallel
from tests.test_features import code
from tests.test_offline import receipt, sync
from tests.test_retail_products import API, balance, product, sell, shop  # noqa: F401 -- fixture
from tests.test_retail_till import client_for

Pay = sales.PaymentIn


def turn(on=True):
    SalonSettings.objects.update_or_create(defaults={"cash_rounding": on})


@pytest.fixture
def till(shop):  # noqa: F811
    t, owner, branch = shop
    for f in ("retail_pos", "exchanges", "store_credit", "credit_limits", "bad_debts"):
        TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code=f), defaults={"enabled": True})
    turn()
    sales.open_session(branch, "0", owner)
    return t, owner, branch


def cash(settled):
    r = rounding.nearest(D(settled)) - D(settled)
    return Pay("cash", D(settled) + r, rounding=r)


def buy(till, price, pays=None, **kw):
    t, owner, branch = till
    p = product(owner, price=price, qty=10, branch=branch, name=f"P{price}{Invoice.objects.count()}")
    data = sales.CheckoutIn(branch=branch, lines=[sales.LineIn(product_id=p.id)], payments=pays if pays is not None else [cash(price)], **kw)
    return sales.checkout(data, user=owner, membership=Membership.objects.get(user=owner, tenant=t))


def give(till, inv, amount, how="cash"):
    return sales.credit_note(inv, lines=[(inv.lines.get().id, D(amount))], reason="x", refund=Pay(how, D(amount)) if how else None, user=till[1])


def right(till, drawer):
    """The drawer counts what really moved, and the books agree with every document."""
    s = sales.open_session_for(till[2].id)
    assert sales.expected_cash(s) == D(drawer) == treasury.drawer_in_books(till[2].id)
    assert [x for x in check_books(till[2].legal_entity) if x["check"] not in {"INVENTORY_RETAIL"}] == []      # the shelf was filled without a document


def refused(name, fn):
    with pytest.raises(Exception) as x, transaction.atomic():
        fn()
    assert x.value.code == name


@pytest.mark.parametrize("price,paid", [("1.001", "1.000"), ("1.002", "1.000"), ("1.003", "1.005"), ("1.004", "1.005"), ("1.005", "1.005"),
                                        ("1.006", "1.005"), ("1.007", "1.005"), ("1.008", "1.010"), ("1.009", "1.010"), ("0.005", "0.005"), ("0.006", "0.005")])
def test_every_ending_sold_then_returned(till, price, paid):
    inv = buy(till, price)
    p, extra = inv.payments.get(), D(paid) - D(price)
    assert (inv.total, p.amount, p.rounding, p.settled) == (D(price), D(paid), extra, D(price))
    assert sales.invoice_state(inv) == {"paid": D(price), "credited": 0, "balance": 0, "refundable": D(price), "written_off": 0} and sales.fully_paid(inv)
    assert (balance("CASH_DRAWER"), balance("AR_CUSTOMERS"), balance("PRODUCT_REVENUE"), balance("CASH_ROUNDING")) == (D(paid), 0, -D(price), -extra)
    je = JournalEntry.objects.get(source_type="pos.payment", source_id=str(p.id))
    assert je.lines.count() == (3 if extra else 2)
    right(till, paid)
    give(till, inv, price)
    assert inv.payments.get(direction="out").amount == D(paid) and sales.invoice_state(inv)["balance"] == 0
    assert (balance("CASH_DRAWER"), balance("AR_CUSTOMERS"), balance("CASH_ROUNDING")) == (0, 0, 0)
    right(till, "0")


@pytest.mark.parametrize("price", ["1.001", "1.002", "1.003", "1.004", "1.006", "1.007", "1.008", "1.009"])
@pytest.mark.parametrize("parts", [["0.001"], ["0.002", "0.002"], ["0.501", "0.499"], ["0.333", "0.333"], ["0.003", "0.997"]])
def test_several_returns_give_back_exactly_the_cash(till, price, parts):
    inv = buy(till, price)
    for part in [*parts, None]:
        rest = D(price) - sum((c.total for c in inv.credit_notes.all()), D(0))
        give(till, inv, D(part) if part else rest) if (part or rest) else None
        back = sum((p.amount for p in inv.payments.filter(direction="out")), D(0))
        assert back <= inv.payments.get(direction="in").amount and sales.invoice_state(inv)["balance"] == 0
        assert part is None or not back % D("0.005")
    assert back == inv.payments.get(direction="in").amount
    right(till, "0")
    assert balance("CASH_ROUNDING") == 0


def test_only_the_cash_part_of_a_split_payment(till):
    inv = buy(till, "5.003", [Pay("knet", D("3.000"), "111"), cash("2.003")])
    assert {p.method: (p.amount, p.rounding) for p in inv.payments.all()} == {"knet": (D(3), 0), "cash": (D("2.005"), D("0.002"))}
    right(till, "2.005")
    assert balance("KNET_CLEARING") == 3


def test_what_the_server_refuses(till):
    def no(pays, name="cash_rounding_wrong", **kw):
        refused(name, lambda: buy(till, "1.003", pays, **kw))
    no([Pay("cash", D("1.000"), rounding=D("-0.003"))])               # always the nearest, never the cashier's choice
    no([Pay("cash", D("1.010"), rounding=D("0.007"))])
    no([Pay("cash", D("1.005"), rounding=D("0.001"))], "overpayment")      # it would settle 1.004
    no([Pay("knet", D("1.005"), "1", rounding=D("0.002"))])           # a card takes the exact amount
    no([Pay("cash", D("0"), rounding=D("-0.003")), Pay("cash", D("1.000"))])      # nothing paid, called rounding
    no([Pay("cash", D("0.505"), rounding=D("0.002")), Pay("cash", D("0.500"), rounding=D("0"))][:1])      # a part payment is not rounded
    refused("overpayment", lambda: buy(till, "1.003", [Pay("cash", D("1.005"))]))      # the difference must be named
    turn(False)
    no([cash("1.003")], "cash_rounding_off")
    assert Payment.objects.count() == 0
    assert buy(till, "1.003", [Pay("cash", D("1.003"))]).payments.get().rounding == 0
    turn()
    assert buy(till, "1.003", [Pay("cash", D("1.003"))]).payments.get().rounding == 0      # a till that does not know rounding yet
    refused("cash_rounding_wrong", lambda: buy(till, "0.002", [Pay("cash", D("0.000"), rounding=D("-0.002"))]))
    right(till, "2.006")


def test_the_table_itself_refuses_it(till):
    inv = buy(till, "1.003")
    p = inv.payments.get()

    def row(**kw):
        with pytest.raises(IntegrityError), transaction.atomic():
            Payment.objects.create(**{"branch": p.branch, "invoice": inv, "direction": "in", "method": "cash", "amount": 1, "cash_session": p.cash_session, "business_date": p.business_date,
                                      "received_by": p.received_by, **kw})
    row(rounding=D("0.005"))
    row(method="knet", rounding=D("0.002"))
    row(amount=0, rounding=D("-0.002"))
    row(amount=0, direction="out")
    with pytest.raises(DatabaseError, match="immutable"), transaction.atomic():
        Payment.objects.update(rounding=0)


def test_credit_sale_closed_by_the_last_cash(till):
    t, owner, branch = till
    who = Customer.objects.create(full_name="Mona", phone="96555512345")
    inv = buy(till, "3.003", [Pay("cash", D("1.000"))], customer_id=who.id)
    refused("cash_rounding_wrong", lambda: sales.collect(inv, [cash("1.001")], user=owner))        # not the last one yet
    sales.collect(inv, [Pay("cash", D("0.500"))], user=owner)
    assert receivables.owed(who) == D("1.503")
    sales.collect(inv, [cash("1.503")], user=owner)
    assert receivables.owed(who) == 0 and sales.fully_paid(inv)
    st = receivables.statement(who, business_date() - timedelta(days=1), business_date())
    assert (st["closing"], st["rows"][-1]["credit"]) == ("0.000", "1.503")
    right(till, "3.005")
    give(till, inv, "1.001")
    give(till, inv, "2.002")
    assert balance("CASH_DRAWER") == 0
    right(till, "0")


def test_one_amount_over_a_customers_whole_account_is_rounded_once(till):
    t, owner, branch = till
    who = Customer.objects.create(full_name="Mona", phone="96555512345")
    a, b, c = (buy(till, x, [], customer_id=who.id) for x in ("1.001", "2.001", "0.001"))
    refused("cash_rounding_wrong", lambda: receivables.pay_account(who, branch, cash("2.002"), user=owner))
    out = receivables.pay_account(who, branch, cash("3.003"), user=owner)
    assert [x["amount"] for x in out] == ["1.001", "2.001", "0.001"] and receivables.owed(who) == 0
    assert [i.payments.get().amount for i in (a, b, c)] == [D("1.001"), D("2.003"), D("0.001")]
    right(till, "3.005")


def test_written_off_money_that_comes_in_cash(till):
    t, owner, branch = till
    who = Customer.objects.create(full_name="Mona", phone="96555512345")
    inv = buy(till, "2.003", [], customer_id=who.id)
    bad_debts.write_off(inv, amount="1.002", reason="gone", user=owner)
    sales.collect(inv, [cash("2.003")], user=owner, recover=True)
    assert sales.fully_paid(inv) and receivables.written_off(who) == 0
    right(till, "2.005")


def test_card_sale_given_back_in_cash(till):
    inv = buy(till, "2.004", [Pay("knet", D("2.004"), "111")])
    give(till, inv, "1.001")
    give(till, inv, "1.003")
    assert [p.amount for p in inv.payments.filter(direction="out").order_by("id")] == [D("1.000"), D("1.005")]
    assert sales.invoice_state(inv)["balance"] == 0
    right(till, "-2.005")


def test_setting_changed_between_the_sale_and_the_return(till):
    rounded = buy(till, "1.003")
    turn(False)
    give(till, rounded, "1.003")
    right(till, "0")
    exact = buy(till, "1.003", [Pay("cash", D("1.003"))])
    turn()
    give(till, exact, "0.500")
    give(till, exact, "0.503")
    right(till, "0")
    turn(False)
    old = buy(till, "1.003", [Pay("cash", D("1.003"))])
    give(till, old, "0.501")
    assert old.payments.get(direction="out").amount == D("0.501")        # off: exactly as before
    right(till, "0.502")


def test_store_credit_is_never_rounded_and_the_cash_left_is(till):
    who = Customer.objects.create(full_name="Mona", phone="96555512345")
    inv = buy(till, "2.004", customer_id=who.id)
    give(till, inv, "1.001", "store")
    assert balance("CUSTOMER_WALLET") == D("-1.001")
    give(till, inv, "1.003")
    assert inv.payments.get(method="cash", direction="out").amount == D("1.005")
    right(till, "1.000")


def test_exchange_both_ways(till):
    t, owner, branch = till
    m = Membership.objects.get(user=owner, tenant=t)

    def swap(old, price, pays):
        p = product(owner, price=price, qty=5, branch=branch, name=f"N{price}")
        return sales.exchange(old, returns=[(old.lines.get().id, old.total)], data=sales.CheckoutIn(branch=branch, lines=[sales.LineIn(product_id=p.id)], payments=pays),
                              reason="size", leftover="cash", user=owner, membership=m)
    cheap = buy(till, "2.003")
    swap(cheap, "1.000", [])
    assert cheap.payments.get(method="cash", direction="out").amount == D("1.005")
    right(till, "1.000")
    new = swap(buy(till, "1.001"), "2.004", [cash("1.003")])
    assert new.payments.get(method="cash").amount == D("1.005")
    right(till, "3.005")


def test_a_tip_is_rounded_with_the_invoice(till):
    from apps.staff.models import StaffMember
    who = StaffMember.objects.create(full_name_ar="منى", employee_no="1") if hasattr(StaffMember, "employee_no") else StaffMember.objects.create(full_name_ar="منى")
    inv = buy(till, "1.002", [cash("1.503")], tip=D("0.501"), tip_staff_id=who.id)
    assert inv.payments.get().amount == D("1.505") and balance("TIPS_PAYABLE") == D("-0.501")
    give(till, inv, "1.002")
    assert inv.payments.get(direction="out").amount == D("1.000")
    right(till, "0.505")


def test_shift_report_and_cash_flow_show_it(till):
    t, owner, branch = till
    buy(till, "1.003")
    buy(till, "1.001")
    give(till, buy(till, "1.004"), "0.502")
    r = shift_report(sales.open_session_for(branch.id))
    assert r["cash_rounding"] == "0.004"        # 0.002 - 0.001 + 0.001, and 0.002 less given back
    assert D(r["sales_total"]) - D(r["returns_total"]) + D(r["cash_rounding"]) == D(r["payments"][0]["net"]) == balance("CASH_DRAWER")
    flow = cash_flow(branch.legal_entity, accounting_date(), accounting_date())
    customers = next(g for g in flow["groups"] if g["key"] == "customers")
    assert flow["balanced"] and D(customers["amount"]) == balance("CASH_DRAWER")
    assert {a["name_en"]: a["amount"] for a in customers["accounts"]}["Cash rounding"] == "0.004"


def test_books_agree_after_the_year_is_closed(till):
    from apps.accounting.models import JournalLine
    buy(till, "1.003")
    e = till[2].legal_entity
    role = finance.resolve_role(e.id, "CASH_ROUNDING") if hasattr(finance, "resolve_role") else None
    assert role is None or JournalLine.objects.filter(account=role).count() == 1
    from apps.accounting.services.posting import Line, post_entry
    post_entry(legal_entity_id=e.id, entry_date=accounting_date(), user=till[1], kind="auto", branch_id=till[2].id, source_type="closing", source_id="1", event_type="x", memo="x",
               lines=[Line("CASH_ROUNDING", debit=D("0.002")), Line("RETAINED_EARNINGS", credit=D("0.002"))])
    assert [x for x in check_books(e) if x["check"] == "CASH_ROUNDING"] == []


def test_books_agree_after_rounding_moves_to_another_account(till):
    from apps.accounting.models import Account
    from apps.finance.services import chart
    e = till[2].legal_entity
    inv = buy(till, "1.003")
    other = Account.objects.filter(legal_entity=e, type="expense", is_postable=True, is_active=True, is_control=False).exclude(code="5317").first()
    chart.set_role(e, "CASH_ROUNDING", other.id, till[1])
    right(till, "1.005")
    give(till, inv, "1.003")        # the way back is on the new account
    right(till, 0)


def test_over_the_api(till):
    t, owner, branch = till
    c = client_for(owner, t)
    p = product(owner, price="1.003", qty=10, branch=branch)

    def pay(row, **kw):
        return c.post(API + "pos/checkout", {"branch_id": branch.id, "lines": [{"product_id": p.id}], "payments": [row]}, **kw)
    good = {"method": "cash", "amount": "1.005", "rounding": "0.002"}
    a, b = (pay(good, HTTP_IDEMPOTENCY_KEY="same-press").json() for _ in range(2))
    assert a["id"] == b["id"] and Invoice.objects.count() == 1
    assert (a["total"], a["payments"][0]["amount"], a["payments"][0]["rounding"], a["state"]["balance"]) == ("1.003", "1.005", "0.002", "0.000")
    assert pay({**good, "rounding": "0.003"}).status_code == pay({**good, "rounding": "-1"}).status_code == 400
    assert pay({**good, "amount": "-1.005"}).status_code == 400
    assert code(pay({**good, "rounding": "0.001"})) == "overpayment"
    assert code(pay({**good, "amount": "1.000", "rounding": "-0.002"})) == "cash_rounding_wrong"
    r = c.post(f"{API}pos/invoices/{a['id']}/credit-notes", {"reason": "x", "lines": [{"invoice_line_id": a["lines"][0]["id"], "amount": "1.003"}], "refund": {"method": "cash", "amount": "1.003"}})
    assert [x["amount"] for x in r.json()["payments"] if x["direction"] == "out"] == ["1.005"]
    right(till, "0")


def test_only_who_speaks_for_the_whole_company_switches_it(till, company_b):
    t, owner, branch = till
    other = Branch.objects.create(legal_entity=branch.legal_entity, name_ar="فرع", code="B2", business_type=branch.business_type)
    url, off = API + "salon-settings", {"cash_rounding": False}
    c = client_for(owner, t)
    assert c.get(url).json()["cash_rounding"] is True
    assert client_for(add_member(t, "c@shop.test", "cashier", branch), t).patch(url, off, format="json").status_code == 403
    assert client_for(add_member(t, "o@shop.test", "owner", branch), t).patch(url, off, format="json").status_code == 422 and other
    assert c.get(url).json()["cash_rounding"] is True
    assert c.patch(url, off, format="json").json()["cash_rounding"] is False


def test_sold_without_internet(till):
    t, owner, branch = till
    c = client_for(owner, t)
    assert c.get(f"{API}pos/offline/bundle?branch_id={branch.id}").json()["cash_rounding"] is True
    dev = c.post(API + "pos/devices", {"branch_id": branch.id, "name": "T"}).json()
    p = product(owner, price="1.003", qty=10, branch=branch)
    line, pay = [{"product_id": p.id, "qty": "1", "unit_price": "1.003"}], {"method": "cash", "amount": "1.005", "rounding": "0.002"}

    def send(seq, row):
        got, = sync({"t": t, "cashier": owner}, dev, receipt(dev, seq, line, "1.003", [row], minutes_ago=0))
        return got
    assert send(1, pay)["status"] == "synced"
    assert send(2, {"method": "cash", "amount": "1.003"})["status"] == "synced"      # an older till
    with tenant_context(t.id):
        turn(False)
    late = send(3, pay)
    assert (late["status"], late["flags"]) == ("review", ["cash_rounding_off"])        # the money moved: kept, and shown to a manager
    assert send(4, {**pay, "amount": "1.004", "rounding": "0.001"})["error"] == "cash_rounding_wrong"
    with tenant_context(t.id):
        right(till, "3.013")


@pytest.mark.django_db(transaction=True)
def test_two_returns_at_once_give_the_cash_back_once(till):
    t, owner, branch = till
    inv = buy(till, "1.003")

    def go(_):
        with tenant_context(t.id):
            give(till, inv, "1.003")
    done, errors = run_parallel(2, go)
    assert len(done) == 1 and [e.code for e in errors] == ["return_exceeds_line"]
    assert balance("CASH_DRAWER") == 0
