"""First in, first out: layers, what leaves them and what comes back (docs/accounting/FIFO_COSTING_DESIGN.md, examples 1, 2, 5 and 7).
No screen offers the method yet; the tests choose it on a legal entity that has no movement."""
import functools
import random
import threading
from decimal import Decimal as D

import pytest
from django.db import IntegrityError, connection, transaction
from django.db.models import F

from apps.accounting.services.integrity import check_books
from apps.core.errors import DomainError
from apps.inventory.models import GoodsReceipt, LayerUse, StockLayer, StockLevel, StockMove, Warehouse
from apps.inventory.services import purchasing, stock, transfers
from apps.pos.models import Invoice
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, LegalEntity

from .test_phase3_operations import balance
from .test_phase3_operations import salon as base_salon  # noqa: F401
from .test_stock_value import get, give_back, product, sell, shop  # noqa: F401

pytestmark = pytest.mark.django_db


def choose(s, method="fifo"):
    LegalEntity.objects.filter(id=s["b"]["HAW"].legal_entity_id).update(stock_method=method)


@pytest.fixture
def fifo(shop):  # noqa: F811
    with tenant_context(shop["t"].id):
        choose(shop)
        shop["p"] = product(shop, "FIFO")
    return shop


def inside(test):
    """The whole test runs as the shop's company."""
    @functools.wraps(test)
    def run(fifo, **kw):
        with tenant_context(fifo["t"].id):
            return test(fifo, **kw)
    return run


def here(s, wh=None):
    lv = StockLevel.objects.get(branch=s["b"]["HAW"], product_id=s["p"], warehouse=wh)
    return lv.qty, lv.value


def open_layers(s, wh=None):
    lv = StockLevel.objects.get(branch=s["b"]["HAW"], product_id=s["p"], warehouse=wh)
    return [(x.qty, x.value) for x in lv.layers.filter(qty__gt=0).order_by("root_id", "id")]


def cost_of(inv):
    return -sum(m.value for m in StockMove.objects.filter(source_type="pos.invoice", source_id=str(inv.id)))


def books(s):
    assert check_books(LegalEntity.objects.get(id=s["b"]["HAW"].legal_entity_id)) == []


@inside
def test_a_sale_takes_the_oldest_and_returns_undo_it_in_reverse(fifo):
    s = fifo
    get(s, (s["p"], 10, "1"))
    get(s, (s["p"], 10, "2"))
    inv = sell(s, (s["p"], 12))
    assert cost_of(inv) == D("14.000") and here(s) == (8, D("16.000"))
    assert balance(s, "COGS_PRODUCTS") == D("14.000")
    ln = inv.lines.get()
    assert ln.unit_cost == D("1.166667")
    give_back(s, inv, (ln, 3))
    assert here(s) == (11, D("21.000"))                  # 2 of the second receipt and 1 of the first
    give_back(s, inv, (ln, 9))
    assert here(s) == (20, D("30.000")) and balance(s, "COGS_PRODUCTS") == 0
    assert cost_of(sell(s, (s["p"], 10))) == D("10.000")     # what came back kept its age
    books(s)


@inside
def test_thirds_of_a_fils_are_never_lost(fifo):
    s = fifo
    get(s, (s["p"], 3, "0.0333333"))
    assert [cost_of(sell(s, (s["p"], 1))) for _ in range(3)] == [D("0.033"), D("0.034"), D("0.033")]
    assert here(s) == (0, 0)
    books(s)


@inside
def test_a_layer_never_becomes_worth_more_by_selling(fifo):
    s = fifo
    stock.receive(branch_id=s["b"]["HAW"].id, product_id=s["p"], qty=1500000, unit_cost="0.000006667", value="10")
    m = stock.issue(branch_id=s["b"]["HAW"].id, product_id=s["p"], qty=1)
    assert m.value == 0 and here(s) == (1499999, D("10.000"))


@inside
def test_a_move_between_places_keeps_each_layer(fifo):
    s = fifo
    wh = Warehouse.objects.create(branch=s["b"]["HAW"], name="مخزن", kind="warehouse")
    for cost in (1, 2):
        stock.receive(branch_id=s["b"]["HAW"].id, warehouse_id=wh.id, product_id=s["p"], qty=10, unit_cost=cost)
    stock.move(product_id=s["p"], qty=12, src=(s["b"]["HAW"].id, wh.id), dst=(s["b"]["HAW"].id, None), source=("", ""), user=None)
    assert open_layers(s) == [(10, 10), (2, 4)] and open_layers(s, wh) == [(8, 16)]
    stock.receive(branch_id=s["b"]["HAW"].id, product_id=s["p"], qty=5, unit_cost=3)
    assert stock.issue(branch_id=s["b"]["HAW"].id, product_id=s["p"], qty=13).value == D("-17.000")


@inside
def test_a_count_surplus_costs_what_the_others_cost(fifo):
    s = fifo
    get(s, (s["p"], 1, "1"))
    get(s, (s["p"], 1, "2"))
    purchasing.adjust(branch=s["b"]["HAW"], product_id=s["p"], qty_delta=D(2), reason="جرد", user=s["owner"])
    assert here(s) == (4, D("6.000")) and open_layers(s)[-1] == (2, D("3.000"))
    purchasing.adjust(branch=s["b"]["HAW"], product_id=s["p"], qty_delta=D(-1), reason="جرد", user=s["owner"])
    assert here(s) == (3, D("5.000"))
    books(s)


@inside
def test_what_is_not_built_yet_is_refused_and_changes_nothing(fifo):
    s = fifo
    grn = get(s, (s["p"], 10, "1"))
    other = Warehouse.objects.create(branch=s["b"]["HAW"], name="مخزن", kind="warehouse")
    before = (here(s), balance(s, "INVENTORY_RETAIL"), StockMove.objects.count())
    from apps.inventory.services import payables
    t = transfers.request(from_branch=s["b"]["HAW"], from_warehouse=None, to_branch=s["b"]["HAW"], to_warehouse=other, user=s["cashier"],
                          lines=[transfers.LineIn(product_id=s["p"], qty=D(1))])
    transfers.approve(t, user=s["owner"])
    for attempt in (
            lambda: payables.send_back(receipt=grn, lines=[{"line_id": grn.lines.get().id, "qty": 1}], reason="تالف", user=s["owner"]),
            lambda: purchasing.record_bill(receipt=grn, supplier_ref="7", amount=D(12), user=s["owner"], accept_difference=True, note="فرق"),
            lambda: purchasing.write_down(branch=s["b"]["HAW"], product_id=s["p"], unit_value=D("0.5"), reason="موسم", user=s["owner"]),
            lambda: transfers.send(t, user=s["owner"])):
        with pytest.raises(DomainError) as e, transaction.atomic():
            attempt()
        assert e.value.code == "fifo_not_ready"
    assert (here(s), balance(s, "INVENTORY_RETAIL"), StockMove.objects.count()) == before
    grn = GoodsReceipt.objects.get(id=grn.id)
    purchasing.record_bill(receipt=grn, supplier_ref="7", amount=D(10), user=s["owner"])       # the same amount: nothing to divide
    books(s)


def test_the_method_is_locked_by_the_first_movement(shop):  # noqa: F811
    s = shop
    s["p"] = product(s, "LOCK")
    with tenant_context(s["t"].id):
        StockLevel.objects.create(branch=s["b"]["HAW"], product_id=s["p"])
        choose(s)
        assert StockLevel.objects.get(product_id=s["p"]).layered
        choose(s, "average")                                     # still free to change their mind
        assert not StockLevel.objects.get(product_id=s["p"]).layered
        get(s, (s["p"], 1, "1"))
        assert not StockLayer.objects.exists()                   # average cost writes no layers
        with pytest.raises(IntegrityError), transaction.atomic():
            choose(s)
        assert not StockLevel.objects.get(product_id=s["p"]).layered


@inside
def test_more_back_than_was_sold_is_worth_nothing(fifo):
    s = fifo
    get(s, (s["p"], 4, "1"))
    inv = sell(s, (s["p"], 4))
    back = [stock.take_back(invoice=inv, product_id=s["p"], qty=q, unit_cost=1, source=("", ""), user=None).value for q in (D(3), D(2), D(1))]
    assert back == [3, 1, 0] and here(s) == (6, D("4.000"))


@inside
def test_a_branch_takes_the_method_of_its_new_company(fifo):
    s = fifo
    other = LegalEntity.objects.create(name_ar="شركة أخرى")
    level = StockLevel.objects.create(branch=s["b"]["SAL"], product_id=s["p"])
    move = lambda name, entity: Branch.objects.filter(id=s["b"][name].id).update(legal_entity=entity)      # noqa: E731
    move("SAL", other)
    level.refresh_from_db()
    assert not level.layered
    move("SAL", s["entity"])
    for cost in (1, 3):
        stock.receive(branch_id=s["b"]["SAL"].id, product_id=s["p"], qty=1, unit_cost=cost)
    assert stock.issue(branch_id=s["b"]["SAL"].id, product_id=s["p"], qty=1).value == D("-1.000")
    with pytest.raises(IntegrityError), transaction.atomic():
        move("SAL", other)


@inside
def test_the_records_cannot_be_rewritten(fifo):
    s = fifo
    get(s, (s["p"], 3, "1"))
    sell(s, (s["p"], 1))
    for change in (lambda: LayerUse.objects.update(value=9), lambda: LayerUse.objects.all().delete(), lambda: StockLayer.objects.update(came_value=9),
                   lambda: StockLayer.objects.all()._raw_delete("default"), lambda: StockLayer.objects.update(qty=-1), lambda: StockLayer.objects.update(qty=4)):
        with pytest.raises(Exception) as e, transaction.atomic():   # noqa: B017, PT011
            change()
        assert any(x in str(e.value) for x in ("immutable", "cannot", "stocklayer_", "protected"))
    StockLayer.objects.update(value=F("value") + 1)
    found = {x["check"] for x in check_books(LegalEntity.objects.get(id=s["b"]["HAW"].legal_entity_id))}
    assert "stock_layers" in found
    with pytest.raises(DomainError) as e, transaction.atomic():
        sell(s, (s["p"], 1))
    assert e.value.code == "stock_layers_differ"


@inside
def test_going_live_erases_the_layers_and_frees_the_choice(fifo):
    from apps.tenancy.models import Tenant
    from apps.tenancy.services.training import go_live
    s = fifo
    get(s, (s["p"], 3, "1"))
    give_back(s, (inv := sell(s, (s["p"], 2))), (inv.lines.get(), 1))
    with connection.cursor() as c:
        c.execute("ALTER TABLE tenancy_tenant DISABLE TRIGGER tenant_training_one_way")
        c.execute("UPDATE tenancy_tenant SET training = true WHERE id = %s", [s["t"].id])
        c.execute("SET CONSTRAINTS ALL IMMEDIATE")
        c.execute("ALTER TABLE tenancy_tenant ENABLE TRIGGER tenant_training_one_way")
    go_live(s["t"].id, actor=s["owner"])
    assert not Tenant.objects.get(id=s["t"].id).training and not StockLayer.objects.exists() and not LayerUse.objects.exists()
    choose(s, "average")


@pytest.mark.parametrize("seed", range(6))
@inside
def test_whatever_happens_the_layers_the_shelf_and_the_ledger_agree(fifo, seed):
    s, r = fifo, random.Random(seed)
    price, sold = 5000, []
    for _ in range(25):
        what, qty = r.random(), here(s)[0] if StockLevel.objects.filter(product_id=s["p"]).exists() else 0
        if what < .35 or not qty:
            price = max(price - r.randint(0, 900), 7) if seed % 2 else r.randint(0, 5000)      # odd seeds: prices only fall
            get(s, (s["p"], r.randint(1, 9), str(D(price) / 7000)))
        elif what < .7:
            sold.append(sell(s, (s["p"], r.randint(1, int(qty)))))
        elif sold:
            ln = r.choice(sold).lines.get()
            left = int(ln.qty - sum(x.restock_qty for x in ln.credit_lines.all()))
            if left:
                give_back(s, ln.invoice, (ln, r.randint(1, left)))
        books(s)
    for inv in Invoice.objects.filter(id__in=[x.id for x in sold]):
        ln = inv.lines.get()
        left = int(ln.qty - sum(x.restock_qty for x in ln.credit_lines.all()))
        if left:
            give_back(s, inv, (ln, left))
    assert balance(s, "COGS_PRODUCTS") == 0
    books(s)


def _together(*jobs):
    out = [None] * len(jobs)

    def run(i):
        try:
            out[i] = jobs[i]()
        except Exception as e:  # noqa: BLE001
            out[i] = e
        finally:
            connection.close()
    ts = [threading.Thread(target=run, args=(i,)) for i in range(len(jobs))]
    [t.start() for t in ts]
    [t.join(30) for t in ts]
    return out


@pytest.mark.django_db(transaction=True)
def test_two_tills_share_the_layers(shop):  # noqa: F811
    s = shop
    s["p"] = product(s, "TWO")
    with tenant_context(s["t"].id):
        choose(s)
        get(s, (s["p"], 1, "1"))
        get(s, (s["p"], 1, "2"))

    def one():
        with tenant_context(s["t"].id):
            return stock.issue(branch_id=s["b"]["HAW"].id, product_id=s["p"], qty=1).value
    got = _together(one, one, one)
    assert sorted(x for x in got if isinstance(x, D)) == [D("-2.000"), D("-1.000")]
    assert [x.code for x in got if isinstance(x, DomainError)] == ["stock_insufficient"]


@pytest.mark.django_db(transaction=True)
def test_a_first_receipt_and_the_choice_cannot_cross(shop):  # noqa: F811
    s = shop
    s["p"] = product(s, "CROSS")
    with tenant_context(s["t"].id):
        StockLevel.objects.get_or_create(branch=s["b"]["HAW"], product_id=s["p"], warehouse=None)
    started = threading.Event()

    def first():
        with tenant_context(s["t"].id), transaction.atomic():
            stock.receive(branch_id=s["b"]["HAW"].id, product_id=s["p"], qty=1, unit_cost=1)
            started.set()
            with connection.cursor() as c:
                c.execute("SELECT pg_sleep(0.7)")

    def then():
        started.wait(10)
        with tenant_context(s["t"].id):
            choose(s)
    got = _together(first, then)
    assert got[0] is None and isinstance(got[1], IntegrityError)
    with tenant_context(s["t"].id):
        assert not StockLevel.objects.get(product_id=s["p"]).layered and not StockLayer.objects.exists()
