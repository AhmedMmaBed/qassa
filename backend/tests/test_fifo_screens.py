"""First in, first out on the screens: opening stock at several costs, what the product page and the reports say, and a sale of many lines."""
from decimal import Decimal as D

import pytest

from apps.accounting.services.integrity import check_books
from apps.core.errors import DomainError
from apps.inventory.models import LayerUse, StockLayer, StockLevel, StockMove
from apps.inventory.services import layers, stock
from apps.tenancy.context import set_context, tenant_context
from apps.tenancy.models import LegalEntity

from .test_fifo_layers import cost_of, fifo, here, inside  # noqa: F401
from .test_phase3_operations import salon as base_salon  # noqa: F401
from .test_retail_products import API, client_for, do_import
from .test_retail_products import product as goods
from .test_retail_products import shop as retail  # noqa: F401
from .test_stock_value import get, product, sell, shop  # noqa: F401

pytestmark = pytest.mark.django_db


def first_in(t):
    LegalEntity.objects.filter(tenant=t).update(stock_method="fifo")


def another(s, sku):
    """The screen's request ends the test's own company: begin it again."""
    pk = product(s, sku)
    set_context(s["t"].id)
    return pk


ROWS = [["sku", "qty", "cost"], ["{sku}", "10", "1"], ["{sku}", "10", "2"]]


def rows(p):
    return [[c.format(sku=p.sku) for c in r] for r in ROWS]


def test_opening_stock_takes_a_row_for_each_cost_the_oldest_first(retail):  # noqa: F811
    t, owner, branch = retail
    p, c = goods(owner, name="M"), client_for(owner, t)
    with tenant_context(t.id):
        first_in(t)
        r = do_import(c, "opening_stock", rows(p), branch_id=branch.id)
        assert r.status_code in (200, 201) and not r.json()["errors"], r.content
        assert [(x.qty, x.value) for x in StockLayer.objects.order_by("root_id")] == [(10, 10), (10, 20)]
        assert stock.issue(branch_id=branch.id, product_id=p.id, qty=12, kind=StockMove.Kind.DAMAGE).value == D("-14.000")
        again = do_import(c, "opening_stock", rows(p), commit=False, branch_id=branch.id, repeat=True).json()
        assert {e["code"] for e in again["errors"]} == {"stock_already_moved"}       # a second file still counts nothing twice


def test_on_average_cost_a_second_row_of_a_product_is_still_refused(retail):  # noqa: F811
    t, owner, branch = retail
    p = goods(owner, name="M")
    bad = do_import(client_for(owner, t), "opening_stock", rows(p), commit=False, branch_id=branch.id).json()
    assert [e["code"] for e in bad["errors"]] == ["stock_already_moved"]


def test_the_product_page_lists_what_is_left_of_each_purchase(retail):  # noqa: F811
    t, owner, branch = retail
    p, c = goods(owner, name="M"), client_for(owner, t)
    url = API + f"retail/products/{p.id}/history"
    with tenant_context(t.id):
        first_in(t)
        for qty, cost in ((10, 1), (10, 2)):
            stock.receive(branch_id=branch.id, product_id=p.id, qty=qty, unit_cost=cost)
        stock.issue(branch_id=branch.id, product_id=p.id, qty=4)
    place, = c.get(url, {"branch_id": branch.id}).json()["costs"]["places"]
    assert [(x["qty"], x["unit_cost"], x["value"]) for x in place["layers"]] == [("6", "1.000000", "6.000"), ("10", "2.000000", "20.000")]
    assert D(place["value"]) == 26


def test_average_cost_shows_no_layers(retail):  # noqa: F811
    t, owner, branch = retail
    p = goods(owner, name="M")
    with tenant_context(t.id):
        stock.receive(branch_id=branch.id, product_id=p.id, qty=1, unit_cost=1)
    place, = client_for(owner, t).get(API + f"retail/products/{p.id}/history", {"branch_id": branch.id}).json()["costs"]["places"]
    assert place["layers"] is None


def test_settings_and_reports_name_the_method(retail):  # noqa: F811
    t, owner, _ = retail
    c = client_for(owner, t)

    def says():
        note = {r["code"]: r["note_en"] for r in c.get(API + "reports/retail").json()}["stock_value"]
        return c.get(API + "stock/settings").json()["costing"], "oldest" in note
    assert says() == ("average", False)
    with tenant_context(t.id):
        first_in(t)
    assert says() == ("fifo", True)


@inside
def test_two_lines_of_one_product_in_a_sale_follow_each_other(fifo):  # noqa: F811
    s = fifo
    other = another(s, "OTHER")
    for cost in ("1", "2"):
        get(s, (s["p"], 10, cost), (other, 5, cost))
    inv = sell(s, (s["p"], 8), (other, 6), (s["p"], 4))
    assert cost_of(inv) == D("21.000")          # 8 × 1, then 2 × 1 + 2 × 2; the other 5 × 1 + 1 × 2
    assert here(s) == (8, D("16.000"))
    assert check_books(LegalEntity.objects.get(id=s["b"]["HAW"].legal_entity_id)) == []


@inside
def test_a_sale_past_the_layers_read_at_first_reads_the_rest(fifo):  # noqa: F811
    s = fifo
    for cost in range(1, 9):
        get(s, (s["p"], 1, str(cost)))
    assert cost_of(sell(s, (s["p"], 7))) == D(28) and here(s) == (1, D(8))


@inside
def test_a_sale_that_stops_midway_leaves_the_layers_alone(fifo):  # noqa: F811
    s = fifo
    short = another(s, "SHORT")
    get(s, (s["p"], 5, "1"), (short, 1, "1"))
    with pytest.raises(DomainError):
        sell(s, (s["p"], 2), (short, 3))
    assert here(s) == (5, D("5.000")) and StockLayer.objects.filter(level__product_id=s["p"]).get().qty == 5 and not LayerUse.objects.exists()


@inside
def test_layers_read_ahead_that_do_not_match_the_shelf_stop_the_sale(fifo):  # noqa: F811
    s = fifo
    get(s, (s["p"], 5, "1"))
    StockLayer.objects.update(qty=4)
    with pytest.raises(DomainError):
        sell(s, (s["p"], 1))
    assert StockLevel.objects.get(product_id=s["p"]).qty == 5 and layers.costing() == "fifo"
