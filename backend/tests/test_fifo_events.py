"""First in, first out: transfers, returns to the supplier, late costs and write-downs (docs/accounting/FIFO_COSTING_DESIGN.md, examples 3 to 9)."""
import random
from decimal import Decimal as D

import pytest
from django.db import transaction
from django.db.models import Sum

from apps.accounting.models import Account, AccountRoleMapping, JournalLine
from apps.accounting.services.posting import resolve_role
from apps.core.errors import DomainError
from apps.inventory.models import GoodsReceiptLine, LayerUse, StockLayer, StockLevel, StockMove, StockValueChange, Supplier, Warehouse
from apps.inventory.services import layers, payables, purchasing, stock, transfers
from apps.inventory.services.purchasing import ReceiptLineIn
from apps.tenancy.context import tenant_context

from .test_fifo_layers import _together, books, choose, cost_of, fifo, here, inside, open_layers  # noqa: F401
from .test_phase3_operations import balance
from .test_phase3_operations import salon as base_salon  # noqa: F401
from .test_stock_value import get, give_back, product, sell, shop  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture
def two(fifo):  # noqa: F811
    """A storage place beside the shop floor."""
    with tenant_context(fifo["t"].id):
        fifo["wh"] = Warehouse.objects.create(branch=fifo["b"]["HAW"], name="مخزن", kind="warehouse")
    return fifo


def buy(s, qty, cost, wh=None, branch="HAW"):
    return purchasing.receive_goods(branch=s["b"][branch], supplier_id=s["sup"].id, user=s["owner"], warehouse=wh, lines=[ReceiptLineIn(product_id=s["p"], qty=D(qty), unit_cost=D(cost))])


def back(s, grn, qty, wh=None):
    return payables.send_back(receipt=grn, lines=[{"line_id": grn.lines.get().id, "qty": D(qty)}], reason="تالف", user=s["owner"], warehouse=wh)


def freight(s, grn, amount):
    return payables.add_landed_cost(receipts=[grn], supplier_id=s["sup"].id, kind="freight", amount=D(amount), method="qty", supplier_ref="F", user=s["owner"])


def money(s):
    return tuple(balance(s, r) for r in ("INVENTORY_RETAIL", "COGS_PRODUCTS", "INVENTORY_LOSSES"))


def explained(s):
    """Movements and changes of value explain what every place is worth; the books agree."""
    for lv in StockLevel.objects.all():
        at = dict(branch_id=lv.branch_id, warehouse_id=lv.warehouse_id, product_id=lv.product_id)
        moves = StockMove.objects.filter(**at).aggregate(v=Sum("value"))["v"] or 0
        assert lv.value == moves + (StockValueChange.objects.filter(**at).aggregate(v=Sum("amount"))["v"] or 0)
    assert balance(s, "INVENTORY_RETAIL") == (StockLevel.objects.aggregate(v=Sum("value"))["v"] or 0)
    books(s)


@inside
def test_example_3_the_sale_gives_the_pieces_back_and_takes_others(fifo):  # noqa: F811
    s = fifo
    a, _b = buy(s, 10, 1), buy(s, 10, 2)
    inv = sell(s, (s["p"], 10))
    back(s, a, 4)
    assert here(s) == (6, 12) and money(s) == (12, 14, 0)
    assert StockMove.objects.get(kind="supplier").value == -4                       # the receipt's own pieces left
    assert inv.lines.get().unit_cost == 1                                           # the old invoice stays as reported
    assert sorted(LayerUse.objects.filter(exchange__isnull=False).values_list("qty", "value")) == [(-4, -4), (4, 8)]
    explained(s)


@inside
@pytest.mark.parametrize("first,second,stock_value", [(2, 1, 22), (1, 2, 26)])
def test_example_8_the_customer_returns_everything_afterwards(fifo, first, second, stock_value):  # noqa: F811
    s = fifo
    a, _b = buy(s, 10, first), buy(s, 10, second)
    inv = sell(s, (s["p"], 10))
    back(s, a, 4)
    give_back(s, inv, (inv.lines.get(), 10))
    assert here(s) == (16, stock_value) and money(s) == (stock_value, 0, 0)
    explained(s)


@inside
@pytest.mark.parametrize("first,second,total", [(2, 1, 22), (1, 2, 26)])
def test_example_9_the_pieces_are_on_another_shelf(two, first, second, total):
    s = two
    at = s["b"]["HAW"].id
    a = buy(s, 10, first, s["wh"])
    stock.move(product_id=s["p"], qty=10, src=(at, s["wh"].id), dst=(at, None), source=("", ""), user=None)
    buy(s, 10, second, s["wh"])
    back(s, a, 4, s["wh"])
    assert open_layers(s) == [(6, 6 * first), (4, 4 * second)] and open_layers(s, s["wh"]) == [(6, 6 * second)] and money(s) == (total, 0, 0)
    freight(s, a, 6)
    assert money(s) == (total + 6, 0, 0)
    explained(s)


@inside
def test_example_4_freight_goes_to_the_receipts_own_pieces(fifo):  # noqa: F811
    s = fifo
    a = buy(s, 10, 1)
    sell(s, (s["p"], 4))
    buy(s, 10, 2)
    freight(s, a, 5)
    assert open_layers(s) == [(6, 9), (10, 20)] and money(s) == (29, 6, 0)
    explained(s)


@inside
def test_a_discount_on_the_bill_never_takes_a_layer_below_nothing(fifo):  # noqa: F811
    s = fifo
    a = buy(s, 10, 1)
    sell(s, (s["p"], 4))
    purchasing.record_bill(receipt=a, supplier_ref="7", amount=D(5), user=s["owner"], accept_difference=True, note="خصم")
    assert here(s) == (6, 3) and money(s) == (3, 2, 0)
    explained(s)


@inside
def test_example_6_write_down_freight_and_the_supplier_takes_it_back(fifo):  # noqa: F811
    s = fifo
    buy(s, 10, 1)
    b = buy(s, 10, 2)
    down = lambda v: purchasing.write_down(branch=s["b"]["HAW"], product_id=s["p"], unit_value=D(v), reason="موسم", user=s["owner"])      # noqa: E731
    assert down("1.2") == 6 and open_layers(s) == [(10, 10), (10, 14)] and money(s) == (24, 0, 6)
    freight(s, b, 3)
    assert money(s) == (24, 0, 9)
    explained(s)
    back(s, b, 10)
    assert money(s) == (10, 3, 0) and here(s) == (10, 10)
    with pytest.raises(DomainError) as e, transaction.atomic():
        down("1")
    assert e.value.code == "write_down_not_lower"
    explained(s)


@inside
def test_written_down_goods_keep_the_loss_when_sold_and_returned(fifo):  # noqa: F811
    s = fifo
    a = buy(s, 10, 2)
    purchasing.write_down(branch=s["b"]["HAW"], product_id=s["p"], unit_value=D(1), reason="موسم", user=s["owner"])
    inv = sell(s, (s["p"], 10))
    give_back(s, inv, (inv.lines.get(), 5))
    assert here(s) == (5, 5) and StockLayer.objects.get(qty=5).written_down == 5
    back(s, a, 10 - 5)
    assert money(s) == (0, 5, 5)
    explained(s)


@inside
def test_a_shortage_that_held_the_pieces_carries_the_difference_in_its_own_account(fifo):  # noqa: F811
    s = fifo
    a = buy(s, 5, 1)
    buy(s, 5, 3)
    purchasing.adjust(branch=s["b"]["HAW"], product_id=s["p"], qty_delta=D(-5), reason="تلف", user=s["owner"], cause="damaged")
    assert money(s) == (15, 0, 5)
    back(s, a, 2)
    assert money(s) == (9, 0, 9) and here(s) == (3, 9)
    explained(s)


@inside
def test_a_loss_account_stopped_since_does_not_block_the_return(fifo):  # noqa: F811
    s = fifo
    a = buy(s, 5, 1)
    buy(s, 5, 3)
    old = Account.objects.create(legal_entity=s["entity"], code="59991", name_ar="تلف قديم", name_en="Old damage", type="expense")
    own = AccountRoleMapping.objects.create(legal_entity=s["entity"], role="TRANSIT_LOSSES", account=old)
    purchasing.adjust(branch=s["b"]["HAW"], product_id=s["p"], qty_delta=D(-5), reason="تلف", user=s["owner"], cause="damaged", role="TRANSIT_LOSSES")
    assert money(s) == (15, 0, 0)
    own.delete()
    old.is_active = False
    old.save()
    back(s, a, 2)
    assert money(s) == (9, 0, 4) and here(s) == (3, 9)
    explained(s)


def test_a_receipt_line_without_its_movement_is_refused():
    line = GoodsReceiptLine(product_id=1)
    for call in (lambda: layers.root(line), lambda: layers.spread(line, D(1), D(1))):
        with pytest.raises(DomainError) as e:
            call()
        assert e.value.code == "stock_layers_differ"


def _transfer(s, qty, to="SAL"):
    t = transfers.request(from_branch=s["b"]["HAW"], from_warehouse=None, to_branch=s["b"][to], to_warehouse=None, user=s["cashier"], lines=[transfers.LineIn(product_id=s["p"], qty=D(qty))])
    transfers.approve(t, user=s["owner"])
    return transfers.send(t, user=s["owner"])


@inside
def test_two_transfers_on_the_road_each_keep_their_own_pieces(fifo):  # noqa: F811
    s = fifo
    buy(s, 4, 1)
    buy(s, 4, 3)
    one, other = _transfer(s, 4), _transfer(s, 4)
    explained(s)
    transfers.receive(other, user=s["owner"])
    sal = StockLevel.objects.get(branch=s["b"]["SAL"], product_id=s["p"])
    assert (sal.qty, sal.value) == (4, 12)
    ln = one.lines.get()
    one = transfers.receive(one, user=s["owner"], got={ln.id: transfers.LineIn(product_id=s["p"], qty=D(3))})
    transfers.settle(one, user=s["cashier"], lines={ln.id: {"lost": 1}}, reason="ضاعت")
    sal.refresh_from_db()
    assert (sal.qty, sal.value) == (7, 15) and balance(s, "INVENTORY_RETAIL") == 15
    assert [x.qty for x in sal.layers.filter(qty__gt=0).order_by("root_id")] == [3, 4]
    explained(s)


@inside
def test_pieces_on_the_road_are_exchanged_and_still_arrive(fifo):  # noqa: F811
    s = fifo
    a = buy(s, 4, 1)
    t = _transfer(s, 4)
    buy(s, 4, 3)
    back(s, a, 3)
    explained(s)
    assert here(s) == (1, 3)
    transfers.receive(t, user=s["owner"])
    sal = StockLevel.objects.get(branch=s["b"]["SAL"], product_id=s["p"])
    assert (sal.qty, sal.value) == (4, 10)
    lines = JournalLine.objects.filter(account=resolve_role(s["entity"].id, "INVENTORY_RETAIL"))
    for name, value in (("HAW", 3), ("SAL", 10)):                    # the ledger of each branch follows its goods
        x = lines.filter(branch=s["b"][name]).aggregate(d=Sum("debit"), c=Sum("credit"))
        assert x["d"] - x["c"] == value
    explained(s)


@inside
def test_a_sale_in_another_branch_is_corrected_there(fifo):  # noqa: F811
    s = fifo
    a = buy(s, 4, 1)
    transfers.receive(_transfer(s, 4), user=s["owner"])
    stock_out = purchasing.adjust(branch=s["b"]["SAL"], product_id=s["p"], qty_delta=D(-4), reason="استهلاك", user=s["owner"], cause="consumed")
    buy(s, 4, 3)
    back(s, a, 2)
    cogs = JournalLine.objects.filter(account=resolve_role(s["entity"].id, "COGS_PRODUCTS"), branch=s["b"]["SAL"]).aggregate(d=Sum("debit"), c=Sum("credit"))
    assert stock_out.value == -4 and cogs["d"] - (cogs["c"] or 0) == 8 and here(s) == (2, 6)
    explained(s)


@inside
def test_no_holder_means_no_return(fifo, monkeypatch):  # noqa: F811
    s = fifo
    a = buy(s, 2, 1)
    sell(s, (s["p"], 2))
    buy(s, 2, 3)
    monkeypatch.setattr(layers, "_holders", lambda *_: iter(()))
    before = money(s), StockMove.objects.count()
    with pytest.raises(DomainError) as e, transaction.atomic():
        back(s, a, 1)
    assert e.value.code == "return_pieces_not_found" and (money(s), StockMove.objects.count()) == before
    explained(s)


@pytest.mark.parametrize("seed", range(8))
@inside
def test_random_days(two, seed):
    """Prices only fall in odd seeds. Seeds from 4 have no late cost and no write-down: with everything returned nothing is left in cost of sales but fils."""
    s, r, plain = two, random.Random(seed), seed >= 4
    at, price, grns, invoices, sent = s["b"]["HAW"].id, 5000, [], [], {}
    for _ in range(28):
        wh, what = r.choice((None, s["wh"])), r.random()
        lv = StockLevel.objects.filter(branch_id=at, product_id=s["p"], warehouse=wh).first()
        qty = int(lv.qty) if lv else 0
        if what < .3 or not qty:
            price = max(price - r.randint(0, 900), 7) if seed % 2 else r.randint(1, 5000)
            grns.append(buy(s, r.randint(1, 9), D(price) / 1000, wh))
        elif what < .45 and wh is None:
            invoices.append(sell(s, (s["p"], r.randint(1, qty))))
        elif what < .55 and invoices:
            ln = r.choice(invoices).lines.get()
            left = int(ln.qty - sum(x.restock_qty for x in ln.credit_lines.all()))
            if left:
                give_back(s, ln.invoice, (ln, r.randint(1, left)))
        elif what < .7:
            a, b = (at, wh.id if wh else None), (at, None if wh else s["wh"].id)
            stock.move(product_id=s["p"], qty=r.randint(1, qty), src=a, dst=b, source=("", ""), user=None)
        elif what < .85:
            g = r.choice(grns)
            n = min(qty, int(g.lines.get().qty) - sent.get(g.id, 0))
            if n > 0:
                n = r.randint(1, n)
                back(s, g, n, wh)
                sent[g.id] = sent.get(g.id, 0) + n
        elif not plain and what < .93:
            g = r.choice(grns)
            if int(g.lines.get().qty) > sent.get(g.id, 0):
                freight(s, g, D(r.randint(1, 4000)) / 1000)
        elif not plain:
            value = (lv.value / lv.qty * r.randint(20, 95) / 100).quantize(D("0.001"))
            if lv.value - (value * lv.qty) > D("0.01"):
                purchasing.write_down(branch=s["b"]["HAW"], product_id=s["p"], unit_value=value, reason="موسم", user=s["owner"], warehouse=wh)
                if r.random() < 0.5:
                    purchasing.write_back(branch=s["b"]["HAW"], product_id=s["p"], unit_value=value * 2 + D("0.001"), reason="تحسن", user=s["owner"], warehouse=wh)
        explained(s)
    for inv in invoices:
        ln = inv.lines.get()
        left = int(ln.qty - sum(x.restock_qty for x in ln.credit_lines.all()))
        if left:
            give_back(s, inv, (ln, left))
    explained(s)
    if plain:
        assert abs(balance(s, "COGS_PRODUCTS")) <= D("0.010")
        real = sum((g.lines.get().unit_cost * (g.lines.get().qty - sent.get(g.id, 0)) for g in grns), D(0))
        assert abs(StockLevel.objects.aggregate(v=Sum("value"))["v"] - real) <= D("0.010")


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("pair", ["customer", "supplier"])
def test_the_same_sale_corrected_and_returned_at_once(shop, pair):  # noqa: F811
    s = shop
    s["p"] = product(s, "ONCE")
    with tenant_context(s["t"].id):
        choose(s)
        wh = Warehouse.objects.create(branch=s["b"]["HAW"], name="مخزن", kind="warehouse")
        a = buy(s, 10, 2)
        inv = sell(s, (s["p"], 10))
        buy(s, 10, 1)
        buy(s, 10, 1, wh)

    def supplier(place, qty):
        def run():
            with tenant_context(s["t"].id):
                return back(s, a, qty, place) and None
        return run

    def customer():
        with tenant_context(s["t"].id):
            return give_back(s, inv, (inv.lines.get(), 10)) and None
    got = _together(supplier(None, 4), customer if pair == "customer" else supplier(wh, 6))
    assert got == [None, None]
    with tenant_context(s["t"].id):
        if pair == "customer":
            assert StockLevel.objects.aggregate(v=Sum("value"))["v"] == 32 and balance(s, "COGS_PRODUCTS") == 0
        else:
            assert StockLevel.objects.aggregate(v=Sum("value"))["v"] == 10 and balance(s, "COGS_PRODUCTS") == 10
        explained(s)
        assert Supplier.objects.count() == 1
