"""The stock account equals the shelves to the fils, whatever the average cost rounds to (register O-13)."""
import random
from decimal import Decimal as D

import pytest
from django.db import IntegrityError, transaction

from apps.accounting.services.integrity import check_books
from apps.inventory.models import Product, StockLevel, StockMove
from apps.inventory.services import purchasing, stock
from apps.inventory.services.purchasing import ReceiptLineIn
from apps.pos.models import Invoice
from apps.pos.services import sales
from apps.pos.services.sales import LineIn, PaymentIn
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Membership

from .test_phase3_operations import balance, open_drawer
from .test_phase3_operations import salon as base_salon  # noqa: F401
from .test_phase4 import make_product

pytestmark = pytest.mark.django_db


@pytest.fixture
def shop(base_salon):  # noqa: F811
    s = base_salon
    open_drawer(s)
    with tenant_context(s["t"].id):
        s["m"] = Membership.objects.select_related("role").get(user=s["owner"], tenant=s["t"])
        s["sup"] = purchasing.Supplier.objects.create(name="مورد")
    return s


def product(s, sku, price="1.000"):
    return make_product(s, sku=sku, price=price)["id"]


def get(s, *lines):
    return purchasing.receive_goods(branch=s["b"]["HAW"], supplier_id=s["sup"].id, user=s["owner"],
                                    lines=[ReceiptLineIn(product_id=p, qty=D(q), unit_cost=D(c)) for p, q, c in lines])


def sell(s, *lines):
    return sales.checkout(sales.CheckoutIn(branch=s["b"]["HAW"], lines=[LineIn(product_id=p, qty=q) for p, q in lines],
                                           payments=[PaymentIn("cash", D(sum(q for _p, q in lines)))]), user=s["owner"], membership=s["m"])


def give_back(s, inv, *lines):
    return sales.credit_note(inv, lines=[(ln.id, ln.unit_price * q, q) for ln, q in lines], reason="رجع", refund=None, user=s["owner"])


def agrees(s):
    levels = list(StockLevel.objects.all())
    assert balance(s, "INVENTORY_RETAIL") == sum((x.value for x in levels), D(0))
    for x in levels:
        assert x.value >= 0 and (x.qty or x.value == 0)
        assert abs(x.value - x.qty * x.avg_cost) <= D("0.001") + x.qty * D("0.000001")     # the average shown is the value's own


def test_selling_a_shelf_one_by_one_leaves_nothing_in_the_account(shop):
    s, p = shop, product(shop, "F1")
    with tenant_context(s["t"].id):
        get(s, (p, "70", "0.3337"))
        get(s, (p, "30", "0.4149"))
        assert balance(s, "INVENTORY_RETAIL") == D("35.806")
        for _ in range(100):
            sell(s, (p, 1))
        lvl = StockLevel.objects.get(product_id=p)
        assert (lvl.qty, lvl.value) == (0, 0)
        assert balance(s, "INVENTORY_RETAIL") == 0 and balance(s, "COGS_PRODUCTS") == D("35.806")
        assert StockMove.objects.filter(kind="sale").count() == 100 and not [f for f in check_books(s["b"]["HAW"].legal_entity) if f["check"] == "INVENTORY_RETAIL"]


def test_a_sale_returned_in_parts_gives_back_exactly_its_cost(shop):
    s, p = shop, product(shop, "F2")
    with tenant_context(s["t"].id):
        get(s, (p, "7", "0.3335"))
        inv = sell(s, (p, 3), (p, 2))
        a, b = inv.lines.order_by("id")
        cost = balance(s, "COGS_PRODUCTS")
        get(s, (p, "3", "0.9"))                                   # the average moves in between
        for ln in (a, b, a, a, b):
            give_back(s, inv, (ln, 1))
            agrees(s)
        assert cost > 0 and balance(s, "COGS_PRODUCTS") == 0


def test_a_supplier_discount_never_takes_a_shelf_below_nothing(shop):
    s, p, q = shop, product(shop, "F3"), product(shop, "F4")
    with tenant_context(s["t"].id):
        grn = get(s, (p, "2", "0"), (p, "2", "5"))
        get(s, (q, "1", "1"))
        sell(s, (p, 1))
        purchasing.record_bill(receipt=grn, supplier_ref="X", amount="0.001", user=s["owner"], accept_difference=True, note="خصم")
        agrees(s)
        assert balance(s, "INVENTORY_RETAIL") + balance(s, "COGS_PRODUCTS") == D("1.001")
        sell(s, (p, 3))
        assert StockLevel.objects.get(product_id=p).value == 0 and balance(s, "INVENTORY_RETAIL") == 1


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_any_mix_of_movements_keeps_the_account_equal_to_the_shelves(shop, seed):
    s, rnd, ps = shop, random.Random(seed), [product(shop, f"R{i}") for i in range(3)]
    with tenant_context(s["t"].id):
        for _ in range(60):
            p, act = rnd.choice(ps), rnd.choice(["get", "sell", "sell", "sell", "back", "adjust"])
            have = int(StockLevel.objects.filter(product_id=p).values_list("qty", flat=True).first() or 0)
            if act == "get" or not have:
                cost = lambda: D(rnd.randint(0, 2_000_000)) / 1_000_000  # noqa: E731
                grn = get(s, (p, rnd.choice(["1", "3", "7", "0.333", "24"]), cost()), (rnd.choice(ps), "2", cost()))
                bill = max(grn.total + D(rnd.randint(-900, 900)) / 1000, D(0))
                sell(s, (p, 1)) if StockLevel.objects.get(product_id=p).qty >= 1 else None
                purchasing.record_bill(receipt=grn, supplier_ref="B", amount=bill, user=s["owner"], accept_difference=True, note="فرق")
            elif act == "sell":
                sell(s, (p, rnd.randint(1, have)))
            elif act == "adjust":
                purchasing.adjust(branch=s["b"]["HAW"], product_id=p, qty_delta=rnd.choice(["-0.250", "-1", "2.500"]), reason="جرد", user=s["owner"])
            else:
                for ln in Invoice.objects.order_by("-id").first().lines.all() if Invoice.objects.exists() else []:
                    if not ln.credit_lines.exists():
                        give_back(s, ln.invoice, (ln, rnd.randint(1, int(ln.qty))))
            agrees(s)


def test_the_database_refuses_value_on_an_empty_shelf(shop):
    s, p = shop, product(shop, "F5")
    with tenant_context(s["t"].id):
        get(s, (p, "1", "1"))
        with pytest.raises(IntegrityError), transaction.atomic():
            StockLevel.objects.filter(product_id=p).update(qty=0)


def test_the_upgrade_accepts_an_average_cost_below_zero(shop):
    """Before the value was kept, a large supplier's discount could leave a negative average: the upgrade must not stop on it."""
    from importlib import import_module

    from django.db import connection

    with tenant_context(shop["t"].id):
        for sku, qty, cost in (("BELOW", 2, "-35"), ("EMPTY", 0, "-1"), ("GOOD", 3, "1.5")):
            product = Product.objects.create(sku=sku, name_ar=sku)
            StockLevel.objects.create(branch=shop["b"]["HAW"], product=product, qty=qty, avg_cost=D(cost))
        with connection.cursor() as c:
            c.execute(import_module("apps.inventory.migrations.0005_stock_value").START)
        got = {lv.product.sku: (lv.avg_cost, lv.value) for lv in StockLevel.objects.select_related("product").filter(product__sku__in=["BELOW", "EMPTY", "GOOD"])}
        assert got == {"BELOW": (0, 0), "EMPTY": (0, 0), "GOOD": (D("1.5"), D("4.5"))}
        stock.issue(branch_id=shop["b"]["HAW"].id, product_id=Product.objects.get(sku="BELOW").id, qty=2)   # still sells
