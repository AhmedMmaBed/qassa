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
        ("count", "-1", "5"), ("count", "0", "6"), ("damage", "-2", "6"), ("return", "0", "8"), ("return", "1", "8"), ("sale", "-3", "7"), ("receipt", "10", "10"), ("price", "0", "0")]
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
    assert sum(pages, []) == rows and h["count"] == 8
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
    assert [(r["name_ar"], r["qty"]) for r in got if r["type"] != "price"] == [("Red", "3")]


def test_goods_without_stock_are_told_from_the_invoices(shop):  # noqa: F811
    t, owner, branch = shop
    part = stocked(owner, branch, 10, price="1.000", name="Part")
    box = product(owner, name="Box", price="3.000", type="bundle", components=[{"component": part, "qty": D(2)}])
    inv = sell(t, owner, branch, [{"product_id": box.id, "qty": "2"}])
    c = client_for(owner, t)
    h = history(c, box)
    assert [(r["type"], r["qty"], r["amount"], r["after"]) for r in h["results"]] == [("sale", "-2", "6.000", None), ("price", "0", None, None)] and h["totals"]["sold"] == "2"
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


def test_the_average_cost_after_each_event_and_in_each_place(shop):  # noqa: F811
    t, owner, branch = shop
    c, p, store = client_for(owner, t), product(owner, price="5.000"), Warehouse.objects.create(branch=branch, name="Store")
    g = grn(owner, branch, p, 10, "1.000")
    grn(owner, branch, p, 10, "2.000")
    sell(t, owner, branch, [{"product_id": p.id, "qty": "5"}])
    purchasing.record_bill(receipt=g, supplier_ref="B", amount="12", user=owner, accept_difference=True, note="dearer")    # 5 of its 10 were sold: 1.000 stays
    count(owner, branch, p, 14)
    grn(owner, branch, p, 6, "3.000", warehouse=store)
    assert c.patch(API + f"retail/products/{p.id}", {"sale_price": "6.000"}, format="json").status_code == 200
    h = history(c, p)
    rows = h["results"]
    assert [r["type"] for r in rows][:5] == ["price", "receipt", "count", "cost_bill", "sale"]
    assert (rows[0]["old"], rows[0]["new"], rows[0]["field"], rows[0]["branch_id"]) == ("5.000", "6.000", "sale_price", None)
    shelf, kept = StockLevel.objects.get(product=p, warehouse=None), StockLevel.objects.get(product=p, warehouse=store)
    assert D(h["costs"]["average"]) == ((shelf.value + kept.value) / 20).quantize(D("0.000001")) == D(rows[1]["avg_after"]) == D(rows[0]["avg_after"])
    assert [(x["place"], x["qty"], D(x["average"])) for x in h["costs"]["places"]] == [("", "14", shelf.avg_cost), ("Store", "6", D(3))]
    assert [r["avg_after"] and round(D(r["avg_after"]), 3) for r in rows[3:]] == [D("1.567"), D("1.500"), D("1.500"), D("1.000"), None]      # the last: its first price, before any stock
    assert D(c.get(API + f"retail/products/{p.id}").json()["avg_cost"]) == D(h["costs"]["average"])
    # the same answers a row at a time, and the changes of cost and price on their own
    assert [history(c, p, page_size=1, page=i + 1)["results"][0]["avg_after"] for i in range(len(rows))] == [r["avg_after"] for r in rows]
    assert [r["type"] for r in history(c, p, group="costs")["results"]][:2] == ["price", "cost_bill"]
    # neither costs nor price changes for whoever may not see them
    till = history(client_for(add_member(t, "till@shop.test", "cashier", branch), t), p)
    assert "costs" not in till and {r["avg_after"] for r in till["results"]} == {None} and not {"price", "cost_bill"} & {r["type"] for r in till["results"]}
    assert history(client_for(add_member(t, "till2@shop.test", "cashier", branch), t), p, group="costs")["count"] == 0


def test_a_unit_offers_its_usual_size(shop):  # noqa: F811
    t, owner, branch = shop
    c = client_for(owner, t)
    c.post(API + "retail/units/standard")
    dozen = next(u for u in c.get(API + "retail/units").json() if u["code"] == "dozen")
    assert D(dozen["size"]) == 12
    r = c.post(API + "retail/units", {"code": "ct24", "name_ar": "كرتونة 24", "size": "24"}, format="json")
    assert r.status_code == 201 and D(r.json()["size"]) == 24
    assert c.patch(API + f"retail/units/{r.json()['id']}", {"size": "0"}, format="json").status_code == 400
    # a product keeps its own count when the unit's changes, and an empty price goes on following the piece's
    p = product(owner, price="1.000")
    c.patch(API + f"retail/products/{p.id}", {"units": [{"unit": r.json()["id"], "factor": "12", "price": None}]}, format="json")
    assert c.patch(API + f"retail/units/{r.json()['id']}", {"size": None}, format="json").status_code == 200
    u, = c.get(API + f"retail/products/{p.id}").json()["units"]
    assert (u["factor"], u["price"]) == ("12", None)
