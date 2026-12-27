"""The history of one product: sales, purchases, corrections, transfers and stocktakes in one list."""
from decimal import Decimal as D

import pytest

from apps.inventory.models import StockLevel, Supplier, Warehouse
from apps.inventory.services import counts, payables, purchasing, transfers
from apps.pos.models import Invoice
from apps.pos.services import sales
from apps.tenancy.models import Branch, Membership
from tests.conftest import add_member
from tests.test_features import code
from tests.test_retail_products import API, product, sell
from tests.test_retail_products import shop as base_shop  # noqa: F401
from tests.test_retail_stock import client_for, grn, shop, stocked  # noqa: F401


def history(c, p, **q):
    r = c.get(API + f"retail/products/{p.id}/history", q)
    assert r.status_code == 200, r.content
    return r.json()


def count(owner, branch, p, qty):
    n = counts.start(branch=branch, warehouse=None, scope="products", user=owner, product_ids=[p.id])
    counts.add(n, user=owner, product_id=p.id, qty=qty)
    counts.submit(n, user=owner)
    return counts.approve(n, user=owner)


def test_every_kind_of_event_with_its_paper_and_the_balance(shop):  # noqa: F811
    t, owner, branch = shop
    c = client_for(owner, t)
    a = stocked(owner, branch, 10, "2.000", price="5.000", name="A")
    b = stocked(owner, branch, 4, price="1.000", name="B")
    inv = sell(t, owner, branch, [{"product_id": a.id, "qty": "3"}, {"product_id": b.id, "qty": "1"}])
    line = inv.lines.get(product=a)
    cn = sales.credit_note(inv, lines=[(line.id, "5.000", "1")], reason="changed their mind", refund=None, user=owner)
    sales.credit_note(inv, lines=[(line.id, "5.000", "0")], reason="broken", refund=None, user=owner)
    purchasing.adjust(branch=branch, product_id=a.id, qty_delta=D(-2), reason="dropped", user=owner, cause="damaged")
    same, short = count(owner, branch, a, "6"), count(owner, branch, a, "5")

    h = history(c, a)
    rows = h["results"]
    assert [(r["type"], r["qty"], r["after"]) for r in rows] == [
        ("count", "-1", "5"), ("count", "0", "6"), ("damage", "-2", "6"), ("return", "0", "8"), ("return", "1", "8"), ("sale", "-3", "7"), ("receipt", "10", "10")]
    assert rows[0]["document"] == short.number and rows[1]["document"] == same.number and (rows[0]["counted"], rows[0]["expected"], rows[0]["amount"]) == ("5", "6", "-2.000")
    assert rows[2]["reason"] == "dropped" and rows[4]["document"] == cn.number and rows[4]["amount"] == "-5.000" and rows[3]["amount"] == "-5.000"
    assert rows[5]["document"] == inv.number and rows[5]["invoice_id"] == inv.id and rows[5]["amount"] == "15.000"
    assert rows[6]["party"] == "Supplier" and rows[6]["document"] and rows[6]["amount"] == "20.000" and rows[6]["by"]
    assert h["totals"] | {"last_sale": 0, "last_purchase": 0, "last_count": 0} == {
        "sold": "2", "bought": "10", "adjusted": "-2", "count_difference": "-1", "on_hand": "5", "last_sale": 0, "last_purchase": 0, "last_count": 0}
    assert StockLevel.objects.get(product=a).qty == 5

    kinds = lambda g: [r["type"] for r in history(c, a, group=g)["results"]]       # noqa: E731
    assert kinds("sales") == ["return", "return", "sale"] and kinds("purchases") == ["receipt"] and kinds("adjustments") == ["damage"]
    assert kinds("counts") == ["count", "count"] and kinds("transfers") == []
    # page by page gives the same rows and balances
    pages = [history(c, a, page=n, page_size=2)["results"] for n in (1, 2, 3, 4)]
    assert sum(pages, []) == rows and h["count"] == 7
    assert history(c, a, to="2020-01-01")["count"] == 0
    assert code(c.get(API + f"retail/products/{a.id}/history", {"from": "x"})) == "bad_dates"


def test_a_stocktake_of_batches_keeps_its_balance_across_pages(shop):  # noqa: F811
    t, owner, branch = shop
    p = product(owner, name="M", track_batch=True)
    grn(owner, branch, p, 6, batches=[{"number": "B1", "qty": D(4)}, {"number": "B2", "qty": D(2)}])
    n = counts.start(branch=branch, warehouse=None, scope="full", user=owner)
    for x in n.lines.all():
        counts.add(n, user=owner, product_id=p.id, batch_id=x.batch_id, qty="1")
    counts.submit(n, user=owner)
    counts.approve(n, user=owner)
    c = client_for(owner, t)
    one = [history(c, p, page=i, page_size=1)["results"][0] for i in (1, 2, 3)]
    assert [r["after"] for r in one][0] == "2" and one[2]["after"] == "6" and {one[0]["batch"], one[1]["batch"]} == {"B1", "B2"}
    assert D(one[1]["after"]) == 2 - D(one[0]["qty"])


def test_transfers_supplier_returns_and_variants(shop):  # noqa: F811
    t, owner, branch = shop
    c = client_for(owner, t)
    p = stocked(owner, branch, 10, name="A")
    store = Warehouse.objects.create(branch=branch, name="Store")
    transfers.relocate(branch=branch, src=None, dst=store, lines=[transfers.LineIn(p.id, D(4))], user=owner, reason="room")
    receipt = Supplier.objects.get().receipts.get()
    doc = payables.send_back(receipt=receipt, lines=[{"line_id": receipt.lines.get().id, "qty": D(2)}], reason="late", user=owner)
    h = history(c, p)
    assert [(r["type"], r["qty"], r["place"], r["after"]) for r in h["results"][:1]] == [("supplier", "-2", "", "8")] and h["results"][0]["document"] == doc.number
    assert sorted((r["type"], r["qty"], r["place"]) for r in h["results"][1:3]) == [("transfer", "-4", ""), ("transfer", "4", "Store")]
    assert h["results"][3]["after"] == "10" and (h["totals"]["bought"], h["totals"]["on_hand"]) == ("8", "8")
    assert len(history(c, p, group="transfers")["results"]) == 2 and [r["type"] for r in history(c, p, group="purchases")["results"]] == ["supplier", "receipt"]
    model = product(owner, name="Shirt", type="variable")
    red = product(owner, name="Red", parent=model)
    grn(owner, branch, red, 3)
    got = history(c, model)["results"]
    assert [(r["name_ar"], r["qty"]) for r in got] == [("Red", "3")]


def test_goods_without_stock_are_told_from_the_invoices(shop):  # noqa: F811
    t, owner, branch = shop
    part = stocked(owner, branch, 10, price="1.000", name="Part")
    box = product(owner, name="Box", price="3.000", type="bundle", components=[{"component": part, "qty": D(2)}])
    inv = sell(t, owner, branch, [{"product_id": box.id, "qty": "2"}])
    c = client_for(owner, t)
    h = history(c, box)
    assert [(r["type"], r["qty"], r["amount"], r["after"]) for r in h["results"]] == [("sale", "-2", "6.000", None)] and h["totals"]["sold"] == "2"
    row = history(c, part)["results"][0]
    assert (row["type"], row["qty"], row["document"], row["amount"]) == ("sale", "-4", inv.number, None)      # the bundle has the price


def test_who_sees_what(shop):  # noqa: F811
    t, owner, branch = shop
    p = stocked(owner, branch, 10, price="5.000", name="A")
    sell(t, owner, branch, [{"product_id": p.id, "qty": "1"}])
    clerk = client_for(add_member(t, "clerk@shop.test", "inventory_officer", branch), t)
    sale, receipt = history(clerk, p)["results"]
    assert sale["document"] == "" and sale["amount"] is None and sale["invoice_id"] is None      # sales papers need their own permission
    assert receipt["document"] and receipt["party"] and receipt["amount"] == "20.000"            # orders goods, so knows their cost
    sale, receipt = history(client_for(add_member(t, "till@shop.test", "cashier", branch), t), p)["results"]
    assert sale["document"] and sale["amount"] == "5.000" and receipt["amount"] is None          # sells, so does not
    other = Branch.objects.create(tenant=t, legal_entity=branch.legal_entity, code="B2", name_ar="Second", business_type=branch.business_type)
    away = client_for(add_member(t, "away@shop.test", "inventory_officer", other), t)
    assert history(away, p)["count"] == 0 and history(away, p)["totals"]["on_hand"] == "0"
    assert away.get(API + f"retail/products/{p.id}/history", {"branch_id": branch.id}).status_code == 403
    store = Warehouse.objects.create(branch=branch, name="Store")
    Membership.objects.filter(user__email="clerk@shop.test").update(places=[store.id])
    assert history(clerk, p)["count"] == 0
    assert Invoice.objects.count() == 1
