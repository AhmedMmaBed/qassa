"""Actual cost per piece (docs/accounting/ACTUAL_COST_DESIGN.md): the rows of section 5, the examples of section 8, and random days."""
import functools
import random
from decimal import Decimal as D

import pytest
from django.db import IntegrityError, transaction
from django.db.models import Sum

from apps.core.errors import DomainError
from apps.inventory.models import Product, Serial, StockLayer, StockLevel, StockMove, StockValueChange, Supplier, Warehouse
from apps.inventory.services import layers, payables, purchasing, stock, transfers, warranty
from apps.inventory.services.purchasing import ReceiptLineIn
from apps.pos.services import sales
from apps.pos.services.sales import LineIn, PaymentIn
from apps.tenancy.context import tenant_context

from .test_fifo_events import explained, money
from .test_fifo_layers import _together, choose
from .test_phase3_operations import balance
from .test_phase3_operations import salon as base_salon  # noqa: F401
from .test_stock_value import product, shop  # noqa: F401

pytestmark = pytest.mark.django_db


def phone(s, sku):
    p = product(s, sku)                 # asks over the web, which ends the tenant's context
    with tenant_context(s["t"].id):
        Product.objects.filter(id=p).update(track_serial=True, actual_cost=True)
    return p


@pytest.fixture(params=["average", "fifo"])
def used(shop, request):  # noqa: F811
    shop["p"], shop["other"], shop["plain"] = phone(shop, "USED"), phone(shop, "OTHER"), product(shop, "MILK")
    with tenant_context(shop["t"].id):
        choose(shop, request.param)
        shop["wh"] = Warehouse.objects.create(branch=shop["b"]["HAW"], name="مخزن", kind="warehouse")
    return shop


def inside(test):
    @functools.wraps(test)
    def run(**kw):
        with tenant_context(kw["used"]["t"].id):
            return test(**kw)
    return run


def buy(s, *lines, wh=None, buy_back=False):
    """lines: (the numbers of the pieces, the price of one)."""
    return purchasing.receive_goods(branch=s["b"]["HAW"], supplier_id=s["sup"].id, user=s["owner"], warehouse=wh,
                                    lines=[ReceiptLineIn(product_id=s["p"], qty=D(len(x)), unit_cost=D(c), serials=list(x), buy_back=buy_back) for x, c in lines])


def abc(s):
    return buy(s, ("A", 100), ("B", 140), ("C", 120))


def sell(s, *numbers):
    return sales.checkout(sales.CheckoutIn(branch=s["b"]["HAW"], lines=[LineIn(product_id=s["p"], qty=len(numbers), serials=list(numbers))],
                                           payments=[PaymentIn("cash", D(len(numbers)))]), user=s["owner"], membership=s["m"])


def give_back(s, inv, *numbers):
    ln = inv.lines.get()
    return sales.credit_note(inv, lines=[(ln.id, ln.unit_price * len(numbers), len(numbers), list(numbers))], reason="رجع", refund=None, user=s["owner"])


def back(s, grn, number, wh=None):
    for ln in grn.lines.all():
        if ln.move.serials.filter(serial__serial=number).exists():
            return payables.send_back(receipt=grn, lines=[{"line_id": ln.id, "qty": D(1), "serials": [number]}], reason="تالف", user=s["owner"], warehouse=wh)


def freight(s, grn, amount, method="qty"):
    return payables.add_landed_cost(receipts=[grn], supplier_id=s["sup"].id, kind="freight", amount=D(amount), method=method, supplier_ref="F", user=s["owner"])


def change(s, *numbers, cause="damaged", into=False, **kw):
    return purchasing.adjust(branch=s["b"]["HAW"], product_id=s["p"], qty_delta=len(numbers) * (1 if into else -1), reason="جرد", user=s["owner"], cause=cause, serials=list(numbers), **kw)


def replace(s, broken, by):
    c = warranty.open_claim(branch=s["b"]["HAW"], serial=stock.find_serial(broken), problem="عطل", user=s["owner"])
    return warranty.update_claim(c, user=s["owner"], status="done", outcome="replaced", replacement=stock.find_serial(by))


def down(s, *numbers, to, up=False):
    job = purchasing.write_back if up else purchasing.write_down
    return job(branch=s["b"]["HAW"], product_id=s["p"], unit_value=D(to), reason="مخدوش", user=s["owner"], serials=list(numbers))


def worth(s):
    return {x.serial.serial: x.value for x in StockLayer.objects.filter(qty__gt=0, level__product_id=s["p"]).select_related("serial")}


def refused(code, job, *a, **kw):
    before = StockMove.objects.count()
    with pytest.raises(DomainError) as e, transaction.atomic():
        job(*a, **kw)
    assert e.value.code == code and StockMove.objects.count() == before


@inside
def test_examples_1_and_2_the_piece_sold_is_the_cost(used):
    abc(used)
    inv = sell(used, "B")
    assert money(used) == (220, 140, 0) and worth(used) == {"A": 100, "C": 120} and inv.lines.get().unit_cost == 140
    explained(used)
    give_back(used, inv, "B")
    assert money(used) == (360, 0, 0) and worth(used)["B"] == 140
    explained(used)


@pytest.mark.parametrize("method,stays,cost", [("qty", 226, 3), ("value", D("225.5"), D("3.5"))])
@inside
def test_example_3_freight_after_a_sale_and_the_piece_returned_with_it(used, method, stays, cost):
    grn = abc(used)
    inv = sell(used, "B")
    freight(used, grn, 9, method)
    assert money(used) == (stays, 140 + cost, 0)
    give_back(used, inv, "B")
    assert worth(used)["B"] == 140 + cost and money(used) == (369, 0, 0)
    inv = sell(used, "B")                      # and it is not added again
    assert money(used)[1] == 140 + cost
    give_back(used, inv, "B")
    assert money(used) == (369, 0, 0)
    explained(used)


@inside
def test_examples_4_5_and_9_one_piece_is_written_down(used):
    grn = abc(used)
    sell(used, "B")
    refused("serials_required", down, used, to=70)
    assert down(used, "A", to=70) == 30 and worth(used) == {"A": 70, "C": 120} and money(used) == (190, 140, 30)
    refused("write_back_nothing", down, used, "C", to=130, up=True)
    refused("serial_not_here", down, used, "B", to=10)
    assert down(used, "A", to=95, up=True) == 25 and down(used, "A", to=130, up=True) == 5
    assert worth(used)["A"] == 100 and money(used) == (220, 140, 0)
    down(used, "A", to=70)
    freight(used, grn, 9)
    assert worth(used) == {"A": 70, "C": 123} and money(used) == (193, 143, 33)
    assert down(used, "A", "C", to=60) == 73
    explained(used)


@inside
def test_example_6_back_to_the_supplier(used):
    grn = abc(used)
    inv = sell(used, "B")
    refused("serial_sold", back, used, grn, "B")
    back(used, grn, "C")
    assert worth(used) == {"A": 100} and money(used) == (100, 140, 0)
    refused("piece_left_for_good", change, used, "C", into=True)
    give_back(used, inv, "B")
    stock.move(product_id=used["p"], qty=1, src=(used["b"]["HAW"].id, None), dst=(used["b"]["HAW"].id, used["wh"].id), source=("", ""), user=None, serials=["B"])
    back(used, grn, "B", used["wh"])
    explained(used)
    again = buy(used, ("C", 90))               # the supplier sends it again: another purchase, another price
    refused("return_too_much", back, used, grn, "C")
    back(used, again, "C")
    assert money(used) == (100, 0, 0)
    explained(used)


@inside
def test_example_7_thirds_of_a_fils(used):
    grn = purchasing.receive_goods(branch=used["b"]["HAW"], supplier_id=used["sup"].id, user=used["owner"],
                                   lines=[ReceiptLineIn(product_id=used["p"], qty=D(3), unit_cost=D("0.033333"), value=D("0.1"), serials=["A", "B", "C"])])
    assert worth(used) == {"A": D("0.033"), "B": D("0.034"), "C": D("0.033")} and grn.total == D("0.1")
    sell(used, "B", "C")
    assert money(used)[:2] == (D("0.033"), D("0.067"))
    explained(used)


@pytest.mark.parametrize("dear", [140, 60])
@inside
def test_example_8_a_replacement_comes_back_at_its_own_cost(used, dear):
    buy(used, ("X", 100), ("Y", dear))
    inv = sell(used, "X")
    replace(used, "X", "Y")
    assert money(used) == (0, 100, dear)
    give_back(used, inv, "Y")
    assert worth(used) == {"Y": dear} and money(used) == (dear, 0, 100)       # what the shop lost is X
    refused("piece_left_for_good", change, used, "X", into=True)
    explained(used)


@inside
def test_a_replacement_of_a_replacement(used):
    grn = buy(used, ("X", 100), ("Y", 140), ("Z", 50))
    inv = sell(used, "X")
    replace(used, "X", "Y")
    replace(used, "Y", "Z")
    freight(used, grn, 9)
    give_back(used, inv, "Z")
    assert worth(used) == {"Z": 53} and money(used) == (53, 6 - 3, 243)       # X (100), Y (140) and Y's freight are lost; X's freight went back with the sale
    explained(used)


@inside
def test_a_piece_that_was_a_replacement_once_is_sold_in_its_own_right(used):
    """What matters is how it left the last time, not every claim it was ever in."""
    buy(used, ("X", 100), ("Y", 140), ("Z", 50))
    first = sell(used, "X")
    replace(used, "X", "Y")
    give_back(used, first, "Y")
    second = sell(used, "Y")
    give_back(used, second, "Y")
    assert worth(used) == {"Y": 140, "Z": 50} and money(used) == (190, 0, 100)
    second = sell(used, "Y")
    replace(used, "Y", "Z")
    give_back(used, second, "Z")
    assert worth(used) == {"Z": 50} and money(used) == (50, 0, 240)
    explained(used)


@inside
def test_sold_on_the_same_invoice_and_then_its_replacement(used):
    buy(used, ("X", 100), ("Y", 140))
    inv = sell(used, "X", "Y")
    give_back(used, inv, "Y")
    replace(used, "X", "Y")
    give_back(used, inv, "Y")
    assert worth(used) == {"Y": 140} and money(used) == (140, 0, 100)
    explained(used)


@inside
def test_the_broken_piece_is_bought_again_before_its_replacement_returns(used):
    """Repaired and bought again from the provider, then sold: the old sale still gives back what the piece cost then."""
    buy(used, ("X", 100), ("Y", 140))
    first = sell(used, "X")
    replace(used, "X", "Y")
    buy(used, ("X", 30))
    second = sell(used, "X")
    give_back(used, first, "Y")
    assert worth(used) == {"Y": 140} and money(used) == (140, 30, 100)
    give_back(used, second, "X")
    assert worth(used) == {"X": 30, "Y": 140} and money(used) == (170, 0, 100)
    explained(used)


@inside
def test_a_replacement_is_the_same_product(used):
    abc(used)
    sell(used, "A")
    used["p"], first = used["other"], used["p"]
    buy(used, ("O", 10))
    with pytest.raises(DomainError) as e:
        replace(used, "A", "O")
    assert e.value.code == "claim_replacement_same" and first != used["p"]


@pytest.mark.parametrize("first", ["freight", "return"])
@inside
def test_example_10_freight_and_return_in_either_order(used, first):
    grn = buy(used, ("ABCD", 10))
    jobs = [lambda: freight(used, grn, 4), lambda: back(used, grn, "A")]
    for job in jobs if first == "freight" else reversed(jobs):
        job()
    assert worth(used) == {"B": 11, "C": 11, "D": 11} and money(used) == (33, 1, 0)
    explained(used)


@inside
def test_example_11_bought_back(used):
    old = buy(used, ("B", 140))
    inv = sell(used, "B")
    buy(used, ("B", 90), buy_back=True)
    assert worth(used) == {"B": 90} and money(used) == (90, 140, 0)
    freight(used, old, 5)                      # the first purchase has nothing to do with the new piece
    assert worth(used) == {"B": 90} and money(used) == (90, 145, 0)
    refused("serial_bought_back", give_back, used, inv, "B")
    give_back(used, sell(used, "B"), "B")
    assert money(used) == (90, 145, 0)
    explained(used)


@inside
def test_a_buy_back_cancelled(used):
    buy(used, ("B", 140))
    inv = sell(used, "B")
    back(used, buy(used, ("B", 90), buy_back=True), "B")
    assert money(used) == (0, 140, 0)
    give_back(used, inv, "B")
    assert worth(used) == {"B": 140} and money(used) == (140, 0, 0)
    explained(used)


@inside
def test_a_bill_correction_reaches_the_pieces_kept(used):
    grn = buy(used, ("ABC", 100))
    inv = sell(used, "B")
    back(used, grn, "C")
    purchasing.record_bill(receipt=grn, supplier_ref="1", amount=D(120), user=used["owner"], accept_difference=True, note="خصم")
    assert worth(used) == {"A": 60} and money(used) == (60, 60, 0)
    give_back(used, inv, "B")
    assert worth(used) == {"A": 60, "B": 60} and money(used) == (120, 0, 0)
    explained(used)


@pytest.mark.parametrize("cause,role", [("damaged", "INVENTORY_LOSSES"), ("count", "COGS_PRODUCTS"), ("shrinkage", "INVENTORY_LOSSES")])
@inside
def test_a_lost_piece_is_found_again(used, cause, role):
    abc(used)
    down(used, "A", to=70)
    change(used, "A", cause=cause)
    change(used, "A", into=True, cause="count")
    assert worth(used)["A"] == 70 and balance(used, role) == (30 if role == "INVENTORY_LOSSES" else 0) and money(used)[0] == 330
    assert down(used, "A", to=200, up=True) == 30             # its write-down came back with it
    explained(used)


@pytest.mark.parametrize("extra,cogs", [(9, 9), (-360, -360)])
@inside
def test_a_later_cost_comes_back_with_a_piece_found_again(used, extra, cogs):
    """It was charged to cost of sales, whatever the pieces left as, and that is where it is taken back from."""
    grn = buy(used, ("ABC", 120))
    change(used, "A", "B", "C")
    if extra > 0:
        freight(used, grn, extra)
    else:
        purchasing.record_bill(receipt=grn, supplier_ref="1", amount=D(0), user=used["owner"], accept_difference=True, note="هدية")
    assert money(used) == (0, cogs, 360)
    change(used, "A", into=True, cause="count")
    each = D(extra) / 3
    assert worth(used)["A"] == 120 + each and money(used) == (120 + each, cogs - each, 240)
    change(used, "B", "C", into=True, cause="count")
    assert money(used) == (360 + extra, 0, 0)
    explained(used)


@pytest.mark.parametrize("extra,stock_is,down_is", [(3, 70, 33), (-20, 70, 10), (-40, 60, 0)])
@pytest.mark.parametrize("where", ["stayed", "sold", "lost", "replacement"])
@inside
def test_a_written_down_piece_ends_the_same_whether_it_left_or_stayed(used, where, extra, stock_is, down_is):
    """Freight is a loss, a discount first gives the loss back, and what is over makes the piece cheaper."""
    grn = buy(used, ("A", 100))
    buy(used, ("X", 50))
    inv = sell(used, "X") if where == "replacement" else None
    down(used, "A", to=70)
    if where == "sold":
        inv = sell(used, "A")
    elif where == "lost":
        change(used, "A")
    elif inv:
        replace(used, "X", "A")
    if extra > 0:
        freight(used, grn, extra)
    else:
        purchasing.record_bill(receipt=grn, supplier_ref="1", amount=D(100 + extra), user=used["owner"], accept_difference=True, note="خصم")
    explained(used)
    if where == "lost":
        change(used, "A", into=True, cause="count")
    elif inv:
        give_back(used, inv, "A")
    x = StockLayer.objects.get(qty__gt=0, serial__serial="A")
    assert (x.value, x.written_down, x.floor) == (stock_is, down_is, 70)
    assert money(used) == (stock_is + (0 if where == "replacement" else 50), 0, down_is + (50 if where == "replacement" else 0))
    explained(used)
    assert where != "sold" or sell(used, "A").lines.get().unit_cost == stock_is


@inside
def test_a_piece_nobody_knows_needs_a_cost(used):
    abc(used)
    refused("piece_cost_needed", change, used, "N", into=True, cause="count")
    refused("serial_exists", change, used, "A", into=True, cause="count", unit_cost=D(5))
    refused("serial_sold_before", lambda: (sell(used, "B"), change(used, "B", into=True, cause="count", unit_cost=D(5))))
    change(used, "N", into=True, cause="count", unit_cost=D(80))
    change(used, "M", into=True, cause="count", unit_cost=D(0))
    assert (worth(used)["N"], worth(used)["M"]) == (80, 0) and money(used) == (440, -80, 0)
    explained(used)


@inside
def test_a_transfer_takes_the_pieces_named(used):
    buy(used, ("A", 100), ("B", 140), ("C", 120))
    s = used
    t = transfers.request(from_branch=s["b"]["HAW"], from_warehouse=None, to_branch=s["b"]["SAL"], to_warehouse=None, lines=[transfers.LineIn(s["p"], D(2))], user=s["cashier"])
    transfers.approve(t, user=s["owner"])
    ln = t.lines.get()
    transfers.send(t, picks={ln.id: transfers.LineIn(s["p"], D(2), serials=["B", "C"])}, user=s["owner"])
    explained(s)
    transfers.receive(t, user=s["owner"])
    assert StockLevel.objects.get(product_id=s["p"], branch=s["b"]["SAL"]).value == 260 and worth(s) == {"A": 100, "B": 140, "C": 120}
    explained(s)


@inside
def test_the_choice_is_locked_by_the_first_movement(used):
    p, other = Product.objects.filter(id=used["p"]), used["plain"]
    with pytest.raises(IntegrityError), transaction.atomic():
        p.update(track_serial=False)
    assert p.update(actual_cost=False) and p.update(actual_cost=True)
    stock.reserve(branch_id=used["b"]["HAW"].id, product_id=used["p"], warehouse_id=None, qty=D(0))          # a level, and no movement yet
    lvl = StockLevel.objects.filter(product_id=used["p"])
    assert lvl.get().layered
    p.update(actual_cost=False)
    assert lvl.get().layered is layers.used(used["b"]["HAW"].legal_entity.__class__.objects.get(id=used["b"]["HAW"].legal_entity_id))
    p.update(actual_cost=True)
    abc(used)
    with pytest.raises(IntegrityError), transaction.atomic():
        p.update(actual_cost=False)
    with pytest.raises(IntegrityError), transaction.atomic():
        Product.objects.filter(id=other).update(actual_cost=True)           # not followed by serial number
    assert p.update(name_en="still editable") and lvl.get().layered


@inside
def test_the_check_finds_a_piece_without_its_layer(used):
    from apps.accounting.services.integrity import check_books
    abc(used)
    explained(used)
    Serial.objects.filter(serial="A").update(status="out")
    found = check_books(used["b"]["HAW"].legal_entity)
    assert [x["check"] for x in found] == ["stock_pieces"]


@pytest.mark.parametrize("seed", range(6))
@inside
def test_random_days_with_all_methods(used, seed):
    """An actual-cost product beside one on the company's own method. Each piece is followed by hand, and the books agree."""
    s, r, names = used, random.Random(seed), (f"N{i}" for i in range(999))
    plain, mine, grns, sold, lost, cost = s["plain"], s["p"], [], {}, [], {}        # cost: [value, written down, floor]
    for step in range(40):
        what, here = r.random(), list(worth(s))
        n = r.choice(here) if here else None
        if what < .3 or n is None:
            got, price = [next(names) for _ in range(r.randint(1, 4))], D(r.randint(1, 200000)) / 1000
            grns.append(buy(s, (got, price)))
            cost |= {x: [price, D(0), None] for x in got}
            purchasing.receive_goods(branch=s["b"]["HAW"], supplier_id=s["sup"].id, user=s["owner"], lines=[ReceiptLineIn(product_id=plain, qty=D(3), unit_cost=price)])
        elif what < .47:
            sold[n] = sales.checkout(sales.CheckoutIn(branch=s["b"]["HAW"], lines=[LineIn(product_id=plain, qty=1), LineIn(product_id=mine, qty=1, serials=[n])],
                                                      payments=[PaymentIn("cash", D(2))]), user=s["owner"], membership=s["m"])
        elif what < .6 and sold:
            x = r.choice(list(sold))
            ln = sold.pop(x).lines.get(product_id=mine)
            sales.credit_note(ln.invoice, lines=[(ln.id, ln.unit_price, 1, [x])], reason="رجع", refund=None, user=s["owner"])
            assert worth(s)[x] == cost[x][0]
        elif what < .69 and sold:
            x = r.choice(list(sold))
            replace(s, x, n)
            sold[n] = sold.pop(x)
        elif what < .74:
            change(s, n)
            lost.append(n)
        elif what < .79 and lost:
            change(s, lost.pop(), into=True, cause="count")
        elif what < .86:
            back(s, next(g for g in grns if g.lines.get().move.serials.filter(serial__serial=n).exists()), n)
        elif what < .91:
            v, lost_before, _ = cost[n]
            to = (v * D(r.randint(40, 95)) / 100).quantize(D("0.001"))
            if to < v:
                down(s, n, to=to)
                cost[n] = [to, lost_before + v - to, to]
        elif what < .97:
            g = r.choice(grns)
            pieces, extra = [x.serial.serial for x in g.lines.get().move.serials.order_by("serial_id")], D(r.randint(1, 5000)) / 1000
            freight(s, g, extra)
            k, run = len(pieces), D(0)
            for i, x in enumerate(pieces):
                part = (extra * (i + 1) / k).quantize(D("0.001"), "ROUND_HALF_UP") - run
                run += part
                v, lost_before, floor = cost[x]
                loss = D(0) if floor is None else min(max(v + part - floor, D(0)), part)
                cost[x] = [v + part - loss, lost_before + loss, floor]
        if step % 4 == 3:                  # a mistake in the books stays there, so looking now and then finds it too
            explained(s)
        assert all(v == cost[x][0] for x, v in worth(s).items())


@pytest.mark.django_db(transaction=True)
def test_one_piece_is_sold_once_and_the_first_receipt_settles_the_method(shop):  # noqa: F811
    s = shop
    s["p"], new = phone(s, "ONCE"), phone(s, "NEW")
    with tenant_context(s["t"].id):
        buy(s, ("A", 10), ("B", 20))

    def till():
        with tenant_context(s["t"].id):
            return sell(s, "A") and None
    got = _together(till, till)
    assert sorted(map(str, got)) == ["None", "serial_sold"] or got.count(None) == 1
    with tenant_context(s["t"].id):
        assert worth(s) == {"B": 20} and balance(s, "COGS_PRODUCTS") == 10
        s["p"] = new

    def first():
        with tenant_context(s["t"].id):
            return buy(s, ("Z", 10)) and None

    def switch():
        with tenant_context(s["t"].id):
            return Product.objects.filter(id=s["p"]).update(actual_cost=False) and None
    _together(first, switch)
    with tenant_context(s["t"].id):
        assert StockLevel.objects.get(product_id=s["p"]).layered == Product.objects.get(id=s["p"]).actual_cost
        assert StockLayer.objects.filter(level__product_id=s["p"]).count() == int(Product.objects.get(id=s["p"]).actual_cost)
        explained(s)
        assert Supplier.objects.count() == 1 and StockValueChange.objects.aggregate(v=Sum("amount"))["v"] is None
