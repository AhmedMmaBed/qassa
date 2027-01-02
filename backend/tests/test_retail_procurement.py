"""Phase 5: requests, quotations, orders, partial receiving, matching, returns, landed cost, supplier accounts."""
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.db import DatabaseError, transaction

from apps.accounting.services.integrity import check_books
from apps.core.dates import accounting_date
from apps.core.errors import DomainError
from apps.features.models import Feature, TenantFeature
from apps.inventory.models import (GoodsReceipt, ProductUnit, PurchaseOrder, StockLevel, Supplier, SupplierBill, SupplierPayment, SupplierReturn, Unit, Warehouse)
from apps.inventory.services import payables, purchasing, stock, transfers
from apps.pos.services import sales
from tests.conftest import add_member
from tests.test_features import code
from tests.test_retail_products import API, balance, product, sell
from tests.test_retail_products import shop as base_shop  # noqa: F401
from tests.test_retail_stock import client_for, grn, ledger_ok, level, second_branch

ON = ("purchase_orders", "landed_cost", "units", "warehouses", "stock_transfers", "serials", "batches")
URL = API + "purchasing/"


@pytest.fixture
def shop(base_shop):  # noqa: F811
    t, owner, branch = base_shop
    for f in ON:
        TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code=f), defaults={"enabled": True})
    return t, owner, branch


def supplier(name="Acme", **kw):
    return Supplier.objects.create(name=name, **kw)


def books_ok(t):
    from apps.tenancy.models import LegalEntity
    assert check_books(LegalEntity.objects.first()) == []
    ledger_ok()


def approved(c, branch, sup, lines, **kw):
    r = c.post(URL + "orders", {"branch_id": branch.id, "supplier_id": sup.id, "lines": lines, **kw})
    assert r.status_code == 201, r.content
    pk = r.json()["id"]
    assert c.post(URL + f"orders/{pk}/submit", {}).status_code == 200
    r = c.post(URL + f"orders/{pk}/approve", {})
    assert r.status_code == 200, r.content
    return r.json()


def test_closed_without_the_feature(base_shop):  # noqa: F811
    t, owner, branch = base_shop
    TenantFeature.objects.filter(tenant=t, feature__code__in=["purchase_orders", "landed_cost"]).update(enabled=False)
    c = client_for(owner, t)
    for path in ("requests", "rfqs", "orders", "returns", "landed-costs", "performance", "history?product_id=1"):
        assert c.get(URL + path).status_code == 403, path


def test_request_needs_somebody_else_to_agree(shop):
    t, owner, branch = shop
    officer = client_for(add_member(t, "officer@x.test", "inventory_officer"), t)
    boss = client_for(owner, t)
    p = product(owner)
    r = officer.post(URL + "requests", {"branch_id": branch.id, "lines": [{"product_id": p.id, "qty": "5"}, {"product_id": p.id, "qty": "1"}]}).json()
    assert r["lines"][0]["qty"] == "6" and r["status"] == "requested"
    assert officer.post(URL + f"requests/{r['id']}/approve", {}).status_code == 403
    order = {"branch_id": branch.id, "supplier_id": supplier().id, "request_id": r["id"], "lines": [{"product_id": p.id, "qty": "6", "unit_cost": "1"}]}
    assert code(officer.post(URL + "orders", order)) == "purchase_wrong_status"          # not agreed yet
    assert code(boss.post(URL + f"requests/{r['id']}/reject", {})) == "reason_required"
    assert boss.post(URL + f"requests/{r['id']}/approve", {}).json()["status"] == "approved"
    assert officer.post(URL + "orders", order).status_code == 201
    assert boss.get(URL + "requests").json()["results"][0]["status"] == "ordered"


def test_the_writer_does_not_approve_unless_alone(shop):
    t, owner, branch = shop
    c, p, s = client_for(owner, t), product(owner), supplier()
    lines = [{"product_id": p.id, "qty": "1", "unit_cost": "1"}]
    approved(c, branch, s, lines)                       # nobody else could
    add_member(t, "ops@x.test", "operations_manager")
    pk = c.post(URL + "orders", {"branch_id": branch.id, "supplier_id": s.id, "lines": lines}).json()["id"]
    c.post(URL + f"orders/{pk}/submit", {})
    assert code(c.post(URL + f"orders/{pk}/approve", {})) == "needs_second_person"


def test_quotations_are_compared_and_awarded(shop):
    t, owner, branch = shop
    c, a, b, s1, s2 = client_for(owner, t), product(owner, "a"), product(owner, "b"), supplier("One"), supplier("Two")
    r = c.post(URL + "rfqs", {"branch_id": branch.id, "supplier_ids": [s1.id, s2.id], "lines": [{"product_id": a.id, "qty": "10"}, {"product_id": b.id, "qty": "4"}]}).json()
    la, lb = r["lines"][0]["id"], r["lines"][1]["id"]
    step = URL + f"rfqs/{r['id']}/"
    c.post(step + "answer", {"supplier_id": s1.id, "lead_days": 3, "costs": [{"line_id": la, "unit_cost": "1.000"}, {"line_id": lb, "unit_cost": "2.000"}]})
    r = c.post(step + "answer", {"supplier_id": s2.id, "costs": [{"line_id": la, "unit_cost": "0.900"}]}).json()
    q = {x["supplier"]: x for x in r["quotes"]}
    assert r["lines"][0]["best"] == [q["Two"]["id"]] and r["lines"][1]["best"] == [q["One"]["id"]] and q["One"]["total"] == "18.000" and q["Two"]["offered"] == 1
    assert code(c.post(step + "award", {"picks": [{"line_id": lb, "quote_id": q["Two"]["id"]}]})) == "quote_lines_invalid"      # never offered
    r = c.post(step + "award", {"picks": [{"line_id": la, "quote_id": q["Two"]["id"]}, {"line_id": lb, "quote_id": q["One"]["id"]}]}).json()
    assert r["status"] == "awarded" and len(r["orders"]) == 2
    assert {(o.supplier.name, o.total, o.status) for o in PurchaseOrder.objects.all()} == {("Two", D("9.000"), "draft"), ("One", D("8.000"), "draft")}
    assert PurchaseOrder.objects.get(supplier=s1).expected_on == accounting_date() + timedelta(days=3)


def test_order_by_the_carton_received_in_parts(shop):
    t, owner, branch = shop
    c, p, s = client_for(owner, t), product(owner), supplier(credit_days=30)
    carton = ProductUnit.objects.create(product=p, unit=Unit.objects.exclude(id=p.base_unit_id).first(), factor=12)
    o = approved(c, branch, s, [{"product_id": p.id, "unit_id": carton.id, "qty": "2", "unit_cost": "10", "discount": "1"}], discount="1")
    assert o["total"] == "18.000" and o["lines"][0]["base_qty"] == "24" and balance("INVENTORY_RETAIL") == 0
    line, url = o["lines"][0]["id"], URL + f"orders/{o['id']}/receive"
    r = c.post(url, {"lines": [{"line_id": line, "qty": "7"}]}).json()
    assert r["status"] == "partial" and r["receipt"]["total"] == "5.250" and r["match"]["state"] == "waiting"
    assert code(c.post(url, {"lines": [{"line_id": line, "qty": "18"}]})) == "order_over_received"
    r = c.post(url, {"lines": [{"line_id": line, "qty": "17"}], "supplier_ref": "INV-9"}).json()
    assert r["status"] == "received" and r["receipt"]["total"] == "12.750"
    bill = SupplierBill.objects.get()
    assert bill.due_date == accounting_date() + timedelta(days=30) and bill.amount == D("12.750")
    first = GoodsReceipt.objects.order_by("id").first()
    purchasing.record_bill(receipt=first, supplier_ref="INV-8", amount=D("5.250"), user=owner)
    assert c.get(URL + f"orders/{o['id']}").json()["match"] == {"state": "ok", "ordered": "18.000", "received": "18.000", "billed": "18.000"}
    assert balance("INVENTORY_RETAIL") == D("18.000") and balance("GRNI") == 0 and balance("AP_SUPPLIERS") == D("-18.000")     # once, not twice
    assert code(c.post(url, {"lines": [{"line_id": line, "qty": "1"}]})) == "order_not_receivable"
    books_ok(t)


def test_rounding_never_loses_a_fils_over_three_receipts(shop):
    t, owner, branch = shop
    c, p = client_for(owner, t), product(owner)
    o = approved(c, branch, supplier(), [{"product_id": p.id, "qty": "7", "unit_cost": "1.4285"}])
    assert o["total"] == "10.000"
    for q in ("3", "3", "1"):
        assert c.post(URL + f"orders/{o['id']}/receive", {"lines": [{"line_id": o["lines"][0]["id"], "qty": q}]}).status_code == 201
    assert sum(g.total for g in GoodsReceipt.objects.all()) == D("10.000")
    books_ok(t)


def test_order_is_frozen_after_submission_and_can_be_closed_short(shop):
    t, owner, branch = shop
    c, p, s = client_for(owner, t), product(owner), supplier()
    lines = [{"product_id": p.id, "qty": "5", "unit_cost": "1"}]
    o = c.post(URL + "orders", {"branch_id": branch.id, "supplier_id": s.id, "lines": lines}).json()
    url = URL + f"orders/{o['id']}"
    r = c.put(url, {"supplier_id": s.id, "lines": [{**lines[0], "qty": "8"}]}, format="json")
    assert r.status_code == 200 and r.json()["total"] == "8.000"
    assert code(c.post(url + "/receive", {"lines": [{"line_id": r.json()["lines"][0]["id"], "qty": "1"}]})) == "order_not_receivable"
    c.post(url + "/submit", {})
    assert code(c.put(url, {"supplier_id": s.id, "lines": lines}, format="json")) == "purchase_wrong_status"
    assert code(c.post(url + "/send-back", {})) == "reason_required"
    c.post(url + "/approve", {})
    c.post(url + "/receive", {"lines": [{"line_id": r.json()["lines"][0]["id"], "qty": "3"}]})
    r = c.post(url + "/close", {"reason": "supplier ran out"}).json()
    assert r["status"] == "closed" and r["lines"][0]["left"] == "5"
    p2 = c.post(URL + "orders", {"branch_id": branch.id, "supplier_id": s.id, "lines": lines}).json()["id"]
    assert c.post(URL + f"orders/{p2}/close", {"reason": "x"}).json()["status"] == "cancelled"
    assert code(c.post(URL + "orders", {"branch_id": branch.id, "supplier_id": s.id, "lines": lines, "discount": "6"})) == "discount_too_big"


def test_return_before_the_bill_lowers_the_bill(shop):
    t, owner, branch = shop
    c, p = client_for(owner, t), product(owner)
    g = grn(owner, branch, p, 10, "2.000")
    r = c.post(URL + "returns", {"receipt_id": g.id, "reason": "broken", "lines": [{"line_id": g.lines.get().id, "qty": "3"}]})
    assert r.status_code == 201 and r.json()["total"] == "6.000" and r.json()["before_bill"] and r.json()["open"] == "0.000", r.content
    assert level(p, branch).qty == 7 and balance("GRNI") == D("-14.000")
    with pytest.raises(DomainError) as e:
        purchasing.record_bill(receipt=g, supplier_ref="1", amount=D("20"), user=owner)
    assert e.value.code == "bill_amount_mismatch"
    purchasing.record_bill(receipt=GoodsReceipt.objects.get(id=g.id), supplier_ref="1", amount=D("14"), user=owner)
    assert balance("GRNI") == 0 and balance("AP_SUPPLIERS") == D("-14.000")
    books_ok(t)
    assert code(c.post(URL + "returns", {"receipt_id": g.id, "reason": "x", "lines": [{"line_id": g.lines.get().id, "qty": "8"}]})) == "return_too_much"


def test_return_after_payment_leaves_credit_to_use_or_get_back(shop):
    t, owner, branch = shop
    c, p, sup = client_for(owner, t), product(owner), supplier()
    lines = [purchasing.PurchaseLineIn(qty=D(10), unit_cost=D("2"), product_id=p.id)]
    g = purchasing.purchase(branch=branch, lines=lines, user=owner, supplier_id=sup.id, supplier_ref="A", pay="transfer", reference="T1")
    g2 = purchasing.purchase(branch=branch, lines=lines, user=owner, supplier_id=sup.id, supplier_ref="B")
    d = c.post(URL + "returns", {"receipt_id": g.id, "reason": "bad", "lines": [{"line_id": g.lines.get().id, "qty": "4"}]}).json()
    assert d["open"] == "8.000" and balance("AP_SUPPLIERS") == D("-12.000")
    before = balance("AP_SUPPLIERS")
    r = c.post(URL + f"returns/{d['id']}/apply", {"bill_id": g2.bill.id, "amount": "5"}).json()
    assert r["open"] == "3.000" and balance("AP_SUPPLIERS") == before and purchasing.bill_balance(g2.bill) == D("15.000")       # no second entry
    assert code(c.post(URL + f"returns/{d['id']}/apply", {"bill_id": g2.bill.id, "amount": "4"})) == "overpayment"
    assert code(c.post(URL + f"returns/{d['id']}/refund", {"amount": "3"})) == "payment_reference_required"
    s = sales.open_session(branch=branch, opening_float=D("10"), user=owner, source="owner")
    assert c.post(URL + f"returns/{d['id']}/refund", {"amount": "3", "method": "cash"}).json()["open"] == "0.000"
    assert sales.expected_cash(s) == D("13.000")
    st = c.get(URL + f"suppliers/{sup.id}/statement").json()
    assert st["closing"] == "15.000" == c.get(URL + f"suppliers/{sup.id}").json()["owed"] == purchasing.payables()["grand_total"]
    assert [x["kind"] for x in st["rows"]] == ["bill", "payment", "bill", "debit_note", "refund"]
    other = purchasing.purchase(branch=branch, lines=lines, user=owner, supplier_name="Somebody else", supplier_ref="C")
    assert code(c.post(URL + f"returns/{d['id']}/apply", {"bill_id": other.bill.id, "amount": "1"})) == "debit_other_supplier"
    books_ok(t)


def test_return_at_a_changed_average_cost_leaves_the_rest_at_its_own_price(shop):
    t, owner, branch = shop
    c, p = client_for(owner, t), product(owner)
    g = grn(owner, branch, p, 10, "2.000")
    grn(owner, branch, p, 10, "4.000")                  # the average is 3 now
    c.post(URL + "returns", {"receipt_id": g.id, "reason": "bad", "lines": [{"line_id": g.lines.get().id, "qty": "2"}]})
    assert balance("INVENTORY_RETAIL") == D("56.000") and balance("COGS_PRODUCTS") == 0       # 8 at 2.000 and 10 at 4.000; nothing was sold
    books_ok(t)


def test_return_takes_the_batches_and_pieces_of_its_own_receipt(shop):
    t, owner, branch = shop
    c, m, ph = client_for(owner, t), product(owner, "milk", track_batch=True), product(owner, "phone", track_serial=True)
    L, day = purchasing.ReceiptLineIn, accounting_date()

    def buy(batch, days, serial):
        return purchasing.receive_goods(branch=branch, supplier_id=supplier(batch).id, user=owner, lines=[
            L(m.id, D(5), D("1"), [{"number": batch, "expires_on": day + timedelta(days=days), "qty": D(5)}], []), L(ph.id, D(1), D("9"), [], [serial])])
    buy("SOON", 3, "SN-1")
    g = buy("LATE", 90, "SN-2")
    ml, pl = g.lines.get(product=m), g.lines.get(product=ph)
    r = c.post(URL + "returns", {"receipt_id": g.id, "reason": "bad", "lines": [{"line_id": ml.id, "qty": "2"}]})
    assert r.status_code == 201, r.content
    assert {x.batch.number: x.qty for x in level(m, branch).batches.all()} == {"SOON": 5, "LATE": 3}
    back = {"receipt_id": g.id, "reason": "bad", "lines": [{"line_id": pl.id, "qty": "1", "serials": ["SN-1"]}]}
    assert code(c.post(URL + "returns", back)) == "serial_other_receipt"
    assert c.post(URL + "returns", {**back, "lines": [{**back["lines"][0], "serials": ["SN-2"]}]}).status_code == 201
    stock.issue(branch_id=branch.id, product_id=m.id, qty=2, source=("test", "2"), user=owner, batches=[{"batch": level(m, branch).batches.get(batch__number="LATE").batch, "qty": 2}])
    assert code(c.post(URL + "returns", {"receipt_id": g.id, "reason": "bad", "lines": [{"line_id": ml.id, "qty": "3"}]})) == "return_batch_gone"


def test_landed_cost_goes_to_stock_and_to_what_was_sold(shop):
    t, owner, branch = shop
    c, a, b, carrier = client_for(owner, t), product(owner, "a", price="9.000"), product(owner, "b"), supplier("Carrier")
    sup = supplier("Maker")
    g = purchasing.receive_goods(branch=branch, supplier_id=sup.id, user=owner, lines=[purchasing.ReceiptLineIn(a.id, D(10), D("3")), purchasing.ReceiptLineIn(b.id, D(10), D("1"))])
    stock.issue(branch_id=branch.id, product_id=a.id, qty=5, source=("test", "1"), user=owner)       # half of a is gone
    cogs = balance("COGS_PRODUCTS")
    r = c.post(URL + "landed-costs", {"receipt_ids": [g.id], "supplier_id": carrier.id, "supplier_ref": "F-1", "kind": "freight", "amount": "8"})
    assert r.status_code == 201, r.content
    assert {x["sku"]: (x["amount"], x["to_stock"]) for x in r.json()["lines"]} == {a.sku: ("6.000", "3.000"), b.sku: ("2.000", "2.000")}
    assert level(a, branch).avg_cost == D("3.6") and level(b, branch).avg_cost == D("1.2") and balance("COGS_PRODUCTS") - cogs == D("3.000")
    assert balance("AP_SUPPLIERS") == D("-8.000")
    assert {s["supplier"] for s in purchasing.payables()["suppliers"]} == {"Carrier"}
    pay = c.post(API + f"inventory/bills/{r.json()['bill_id']}/payments", {"amount": "8", "reference": "T"})
    assert pay.status_code == 201 and pay.json()["bill"]["balance"] == "0.000"
    assert balance("AP_SUPPLIERS") == 0


def test_landed_cost_follows_goods_sent_to_another_branch(shop):
    t, owner, branch = shop
    c, p, b2 = client_for(owner, t), product(owner), second_branch(t)
    wh = Warehouse.objects.create(branch=branch, name="Main")
    g = grn(owner, branch, p, 10, "1.000", warehouse=wh)
    tr = transfers.request(from_branch=branch, from_warehouse=wh, to_branch=b2, to_warehouse=None, lines=[transfers.LineIn(p.id, D(6))], user=owner)
    for f in (transfers.approve, transfers.send, transfers.receive):
        f(tr, user=owner)
    c.post(URL + "landed-costs", {"receipt_ids": [g.id], "supplier_id": supplier().id, "supplier_ref": "F", "kind": "customs", "method": "qty", "amount": "5"})
    assert level(p, b2).avg_cost == D("1.5") and level(p, branch, wh).avg_cost == D("1.5") and balance("COGS_PRODUCTS") == 0
    books_ok(t)


def test_performance_and_history(shop):
    t, owner, branch = shop
    c, p, s = client_for(owner, t), product(owner), supplier()
    o = approved(c, branch, s, [{"product_id": p.id, "qty": "10", "unit_cost": "1"}], expected_on=accounting_date().isoformat())
    c.post(URL + f"orders/{o['id']}/receive", {"lines": [{"line_id": o["lines"][0]["id"], "qty": "5"}]})
    c.post(URL + f"orders/{o['id']}/close", {"reason": "x"})
    row = c.get(URL + "performance").json()[0]
    assert row["fill_rate"] == "50.0" and row["received"] == "5.000" and row["orders"] == 1 and row["return_rate"] == "0.0"
    h = c.get(URL + f"history?product_id={p.id}").json()["results"]
    assert h[0]["unit_cost"] == "1.000000" and h[0]["qty"] == "5"


def test_other_companies_and_branches_stay_out(shop):
    t, owner, branch = shop
    b2, p, s = second_branch(t), product(owner), supplier()
    o = client_for(owner, t).post(URL + "orders", {"branch_id": branch.id, "supplier_id": s.id, "lines": [{"product_id": p.id, "qty": "1", "unit_cost": "1"}]}).json()
    clerk = client_for(add_member(t, "clerk@x.test", "inventory_officer", b2), t)
    assert clerk.get(URL + f"orders/{o['id']}").status_code in (403, 404) and clerk.get(URL + "orders").json()["count"] == 0


def test_documents_cannot_be_changed(shop):
    t, owner, branch = shop
    p = product(owner)
    g = grn(owner, branch, p, 5)
    payables.send_back(receipt=g, lines=[{"line_id": g.lines.get().id, "qty": D(1)}], reason="x", user=owner)
    for change in (lambda: SupplierReturn.objects.update(total=0), lambda: SupplierReturn.objects.all()._raw_delete("default")):
        with pytest.raises(DatabaseError), transaction.atomic():
            change()
    assert StockLevel.objects.get(product=p).qty == 4 and SupplierPayment.objects.count() == 0


# ---------- what the accountant's review found (docs/retail/reviews) ----------
def send(c, g, qty="10"):
    r = c.post(URL + "returns", {"receipt_id": g.id, "reason": "bad", "lines": [{"line_id": g.lines.get().id, "qty": qty}]})
    assert r.status_code == 201, r.content


def test_a_full_return_with_nothing_sold_makes_no_profit(shop):
    t, owner, branch = shop
    c, p = client_for(owner, t), product(owner)
    grn(owner, branch, p, 10, "1.000")
    send(c, grn(owner, branch, p, 10, "2.000"))
    assert balance("COGS_PRODUCTS") == 0 and balance("INVENTORY_RETAIL") == D("10.000") and level(p, branch).avg_cost == 1
    books_ok(t)


def test_a_return_after_sales_corrects_stock_and_cost_by_what_was_sold(shop):
    t, owner, branch = shop
    c, p = client_for(owner, t), product(owner, price="5.000")
    grn(owner, branch, p, 10, "1.000")
    g = grn(owner, branch, p, 10, "2.000")
    sell(t, owner, branch, [{"product_id": p.id, "qty": D(5)}])
    assert balance("COGS_PRODUCTS") == D("7.500")
    send(c, g)                                                       # what stays and what was sold both cost 1.000 after all
    assert balance("COGS_PRODUCTS") == D("5.000") and balance("INVENTORY_RETAIL") == D("5.000")
    books_ok(t)


def test_freight_on_returned_goods_is_a_cost_not_stock(shop):
    t, owner, branch = shop
    c, p = client_for(owner, t), product(owner)
    grn(owner, branch, p, 10, "1.000")
    g = grn(owner, branch, p, 10, "2.000")
    c.post(URL + "landed-costs", {"receipt_ids": [g.id], "supplier_id": supplier("Carrier").id, "supplier_ref": "F", "kind": "freight", "amount": "20"})
    send(c, g)
    assert balance("INVENTORY_RETAIL") == D("10.000") and balance("COGS_PRODUCTS") == D("20.000")
    books_ok(t)


@pytest.mark.parametrize("sold,to_stock", [(10, "0"), (6, "2.000"), (0, "5.000")])
def test_a_late_cost_never_lands_on_newer_goods(shop, sold, to_stock):
    t, owner, branch = shop
    c, p = client_for(owner, t), product(owner)
    g = grn(owner, branch, p, 10, "1.000")
    if sold:
        stock.issue(branch_id=branch.id, product_id=p.id, qty=sold, source=("test", "1"), user=owner)
    grn(owner, branch, p, 10, "1.000")
    r = c.post(URL + "landed-costs", {"receipt_ids": [g.id], "supplier_id": supplier("Carrier").id, "supplier_ref": "F", "kind": "freight", "amount": "5"})
    assert D(r.json()["lines"][0]["to_stock"]) == D(to_stock) and balance("COGS_PRODUCTS") == 5 - D(to_stock)


def test_write_down_books_the_loss_now(shop):
    t, owner, branch = shop
    wh, p, q = Warehouse.objects.create(branch=branch, name="Damaged", kind="damaged"), product(owner), API + "inventory/write-down"
    grn(owner, branch, p, 10, "2.000", warehouse=wh)
    c = client_for(owner, t)
    body = {"branch_id": branch.id, "warehouse_id": wh.id, "product_id": p.id, "reason": "water", "unit_value": "0.500"}
    assert client_for(add_member(t, "officer@x.test", "inventory_officer"), t).post(q, body).status_code == 403
    assert code(c.post(q, {**body, "unit_value": "2"})) == "write_down_not_lower"
    assert c.post(q, body).json() == {"loss": "15.000"}
    assert balance("INVENTORY_LOSSES") == D("15.000") and balance("INVENTORY_RETAIL") == D("5.000") and level(p, branch, wh).avg_cost == D("0.5")
    with pytest.raises(DatabaseError), transaction.atomic():
        p.value_changes.update(amount=1)
    books_ok(t)


def freight(c, g, amount):
    r = c.post(URL + "landed-costs", {"receipt_ids": [g.id], "supplier_id": supplier("Carrier").id, "supplier_ref": f"F{amount}", "kind": "freight", "amount": amount})
    assert r.status_code == 201, r.content
    return r.json()["lines"][0]


def down(branch, p, to, owner, wh=None):
    return purchasing.write_down(branch=branch, product_id=p.id, unit_value=D(to), reason="old", user=owner, warehouse=wh)


def carry(owner, p, qty, src, dst):
    stock.move(product_id=p.id, qty=D(qty), src=src, dst=dst, source=("test", f"{src}{dst}"), user=owner)


@pytest.mark.parametrize("sold", [0, 5])
def test_written_down_goods_sent_back_give_their_loss_back(shop, sold):
    t, owner, branch = shop
    c, p = client_for(owner, t), product(owner)
    g = grn(owner, branch, p, 10 + sold, "2.000")
    if sold:
        stock.issue(branch_id=branch.id, product_id=p.id, qty=sold, source=("test", "1"), user=owner)
    down(branch, p, "1", owner)
    posted = 2 * sold                                      # the test's own issue posts nothing
    for left in (5, 2, 0):                                # in several returns, to the last piece
        send(c, g, str(int(level(p, branch).qty) - left))
        assert level(p, branch).value == left == balance("INVENTORY_LOSSES") == balance("INVENTORY_RETAIL") - posted
        assert balance("COGS_PRODUCTS") == 0
    if not sold:
        books_ok(t)


def test_a_write_down_only_concerns_the_goods_it_was_made_on(shop):
    t, owner, branch = shop
    c, p = client_for(owner, t), product(owner)
    cheap, dear = grn(owner, branch, p, 10, "0.500"), grn(owner, branch, p, 10, "2.000")
    down(branch, p, "1", owner)                            # 25 → 20
    new = grn(owner, branch, p, 10, "2.000")
    send(c, new, "5")                                      # came later: nothing to give back
    assert balance("INVENTORY_LOSSES") == D("5.000") and level(p, branch).value == D("30.000")
    send(c, new, "5")
    send(c, dear)                                          # what is left cost 5, and lost nothing
    assert balance("INVENTORY_LOSSES") == 0 and level(p, branch).value == D("5.000") and balance("COGS_PRODUCTS") == 0
    send(c, cheap)
    assert level(p, branch).value == 0 == balance("COGS_PRODUCTS")
    books_ok(t)


def test_a_write_down_follows_the_goods_to_another_place(shop):
    t, owner, branch = shop
    c, p, wh = client_for(owner, t), product(owner), Warehouse.objects.create(branch=branch, name="Store")
    g = grn(owner, branch, p, 10, "2.000")
    down(branch, p, "1", owner)
    carry(owner, p, 6, (branch.id, None), (branch.id, wh.id))
    r = c.post(URL + "returns", {"receipt_id": g.id, "reason": "bad", "warehouse_id": wh.id, "lines": [{"line_id": g.lines.get().id, "qty": "4"}]})
    assert r.status_code == 201, r.content
    assert level(p, branch, wh).value == 2 and level(p, branch).value == 4 and balance("INVENTORY_LOSSES") == 6 and balance("COGS_PRODUCTS") == 0
    books_ok(t)


@pytest.mark.parametrize("sold,cogs", [(0, "0"), (5, "5.000")])
def test_a_return_corrects_goods_moved_elsewhere(shop, sold, cogs):
    t, owner, branch = shop
    b2 = second_branch(t)
    c, p, wh = client_for(owner, t), product(owner), Warehouse.objects.create(branch=branch, name="Store")
    grn(owner, branch, p, 10, "1.000")
    g = grn(owner, branch, p, 10, "2.000")
    carry(owner, p, 10, (branch.id, None), (branch.id, wh.id))
    if sold:
        out = stock.issue(branch_id=branch.id, warehouse_id=wh.id, product_id=p.id, qty=sold, source=("test", "1"), user=owner)
        assert -out.value == D("7.500")
    other = grn(owner, b2, p, 10, "1.500")                 # never shared a shelf with them
    send(c, g)
    assert level(p, branch, wh).value == 10 - sold and other.total == level(p, b2).value == 15
    # the test's own issue posts nothing, so its 7.500 is not in the ledger: only the correction is
    assert balance("COGS_PRODUCTS") == (D(cogs) - D("7.500") if sold else 0)
    if not sold:
        books_ok(t)


def test_a_return_from_the_store_room_corrects_the_shop(shop):
    t, owner, branch = shop
    c, p, wh = client_for(owner, t), product(owner), Warehouse.objects.create(branch=branch, name="Store")
    grn(owner, branch, p, 10, "1.000")
    g = grn(owner, branch, p, 10, "2.000")
    carry(owner, p, 10, (branch.id, None), (branch.id, wh.id))
    r = c.post(URL + "returns", {"receipt_id": g.id, "reason": "bad", "warehouse_id": wh.id, "lines": [{"line_id": g.lines.get().id, "qty": "10"}]})
    assert r.status_code == 201, r.content
    assert level(p, branch).value == 10 and level(p, branch, wh).value == 0 == balance("COGS_PRODUCTS")
    books_ok(t)


def test_a_return_corrects_goods_sent_to_another_branch(shop):
    t, owner, branch = shop
    b2, p, c = second_branch(t), product(owner), client_for(owner, t)
    grn(owner, branch, p, 10, "1.000")
    g = grn(owner, branch, p, 10, "2.000")
    tr = transfers.request(from_branch=branch, from_warehouse=None, to_branch=b2, to_warehouse=None, lines=[transfers.LineIn(p.id, D(10))], user=owner)
    transfers.send(transfers.approve(tr, user=owner), user=owner)
    tr.refresh_from_db()
    transfers.receive(tr, user=owner)
    send(c, g)
    assert level(p, b2).value == 10 == balance("INVENTORY_RETAIL") and balance("COGS_PRODUCTS") == 0
    books_ok(t)


def test_written_down_goods_beside_newer_ones_sent_back(shop):
    t, owner, branch = shop
    c, p = client_for(owner, t), product(owner)
    old = grn(owner, branch, p, 10, "2.000")
    down(branch, p, "1", owner)
    new = grn(owner, branch, p, 10, "2.000")
    send(c, old, "5")                                       # the newer ones keep their 2, the old ones their 1
    assert level(p, branch).value == 25 == balance("INVENTORY_RETAIL") and balance("INVENTORY_LOSSES") == 5 and balance("COGS_PRODUCTS") == 0
    send(c, old, "5")
    assert level(p, branch).value == 20 and balance("INVENTORY_LOSSES") == 0 == balance("COGS_PRODUCTS")
    send(c, new)
    assert level(p, branch).value == 0 == balance("INVENTORY_LOSSES") == balance("COGS_PRODUCTS")
    books_ok(t)


def test_written_down_goods_mixed_then_moved_and_sent_back(shop):
    t, owner, branch = shop
    c, p, wh = client_for(owner, t), product(owner), Warehouse.objects.create(branch=branch, name="Store")
    old = grn(owner, branch, p, 10, "2.000")
    down(branch, p, "1", owner)
    grn(owner, branch, p, 10, "2.000")
    carry(owner, p, 10, (branch.id, None), (branch.id, wh.id))
    send(c, old, "5")
    assert level(p, branch).value + level(p, branch, wh).value == 25 and balance("INVENTORY_LOSSES") == 5 and balance("COGS_PRODUCTS") == 0
    books_ok(t)


def test_a_dearer_piece_left_behind_stays_at_what_it_was_written_down_to(shop):
    t, owner, branch = shop
    c, p = client_for(owner, t), product(owner)
    cheap = grn(owner, branch, p, 10, "1.000")
    grn(owner, branch, p, 10, "2.000")
    down(branch, p, "1.200", owner)
    send(c, cheap)
    assert level(p, branch).value == 12 and balance("INVENTORY_LOSSES") == 8 and balance("COGS_PRODUCTS") == 0
    books_ok(t)


def test_a_return_from_a_place_that_never_held_the_goods(shop):
    t, owner, branch = shop
    c, p, wh = client_for(owner, t), product(owner), Warehouse.objects.create(branch=branch, name="Store")
    g = grn(owner, branch, p, 10, "2.000")
    r = c.post(URL + "returns", {"receipt_id": g.id, "reason": "bad", "warehouse_id": wh.id, "lines": [{"line_id": g.lines.get().id, "qty": "1"}]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "stock_insufficient" and level(p, branch).value == 20


def test_one_fils_of_freight_over_two_places(shop):
    t, owner, branch = shop
    c, p, wh = client_for(owner, t), product(owner), Warehouse.objects.create(branch=branch, name="Store")
    g = grn(owner, branch, p, 10, "2.000")
    carry(owner, p, 5, (branch.id, None), (branch.id, wh.id))
    assert freight(c, g, "0.001")["to_stock"] == "0.001"
    assert level(p, branch).value + level(p, branch, wh).value == D("20.001") and balance("COGS_PRODUCTS") == 0
    books_ok(t)


def test_late_costs_and_discounts_on_written_down_goods(shop):
    t, owner, branch = shop
    c, p = client_for(owner, t), product(owner)
    g = grn(owner, branch, p, 10, "2.000")
    down(branch, p, "1", owner)
    assert freight(c, g, "5")["to_stock"] == "0.000"        # it still sells for 10
    assert level(p, branch).value == 10 and balance("INVENTORY_LOSSES") == 15 and balance("COGS_PRODUCTS") == 0
    purchasing.record_bill(receipt=g, supplier_ref="B", amount="17", user=owner, accept_difference=True, note="discount")
    assert level(p, branch).value == 10 and balance("INVENTORY_LOSSES") == 12
    send(c, g, "5")                                         # 1.700 back for what is carried at 1: half the loss, and their freight is gone
    assert level(p, branch).value == 5 and balance("INVENTORY_LOSSES") == 6 and balance("COGS_PRODUCTS") == D("2.500")
    new = grn(owner, branch, p, 5, "1.000")
    assert freight(c, new, "2")["to_stock"] == "2.000"      # the goods of a later receipt were never written down
    books_ok(t)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_any_mix_of_retail_movements_keeps_the_account_equal_to_the_shelves(shop, seed):
    """Two branches, a store room, transfers, bundles, returns both ways, freight, bills that differ and write-downs, at awkward costs."""
    import random
    t, owner, branch = shop
    rnd, b2, wh = random.Random(seed), second_branch(t), Warehouse.objects.create(branch=branch, name="Store")
    ps = [product(owner, f"p{i}", price="9.000", unit="kg") for i in range(3)]
    kit = product(owner, "kit", "9.000", type="bundle", components=[{"component": ps[0], "qty": D("3")}, {"component": ps[1], "qty": D("0.333")}])
    carrier, sold = supplier("Carrier"), []

    def cost():
        return str(D(rnd.randint(1, 2_000_000)) / 1_000_000)

    notes = [grn(owner, branch, p, 24, cost()) for p in ps]

    def attempt(f):
        try:
            with transaction.atomic():
                return f()
        except DomainError as e:
            assert e.code in ("stock_insufficient", "return_too_much", "write_down_not_lower", "write_back_nothing", "write_back_not_higher", "landed_nothing_to_carry", "receipt_all_returned"), e.code

    for i in range(45):
        p, act = rnd.choice(ps), rnd.choice(["get", "sell", "sell", "kit", "back", "move", "return", "freight", "bill", "down", "adjust"])
        if act == "get":
            notes.append(grn(owner, branch, p, rnd.choice(["1", "7", "24", "0.333"]), cost(), warehouse=rnd.choice([None, wh])))
        elif act in ("sell", "kit"):
            inv = attempt(lambda: sell(t, owner, branch, [{"product_id": (kit if act == "kit" else p).id, "qty": D(rnd.choice([1, 2, 3]))}]))
            sold += [inv] if inv else []
        elif act == "back" and sold:
            inv = sold[-1]
            ln = inv.lines.get()
            if ln.credit_lines.count() < ln.qty:
                sales.credit_note(inv, lines=[(ln.id, ln.unit_price, D(1))], reason="back", refund=None, user=owner)
        elif act == "move":
            def go():
                a, b = rnd.choice([((branch, None), (b2, None)), ((branch, wh), (b2, None)), ((branch, wh), (branch, None)), ((b2, None), (branch, None))])
                tr = transfers.request(from_branch=a[0], from_warehouse=a[1], to_branch=b[0], to_warehouse=b[1], lines=[transfers.LineIn(p.id, D(rnd.choice(["1", "0.250"])))], user=owner)
                for f in (transfers.approve, transfers.send, transfers.receive):
                    f(tr, user=owner)
            attempt(go)
        elif act == "return":
            g = GoodsReceipt.objects.get(id=rnd.choice(notes).id)
            attempt(lambda: payables.send_back(receipt=g, lines=[{"line_id": g.lines.get().id, "qty": "0.333"}], reason="bad", user=owner, warehouse=g.warehouse))
        elif act == "freight":
            attempt(lambda: payables.add_landed_cost(receipts=[rnd.choice(notes)], supplier_id=carrier.id, supplier_ref=f"F{i}", kind="freight", method="qty", amount=D(rnd.randint(1, 4000)) / 1000, user=owner))
        elif act == "bill":
            g = GoodsReceipt.objects.get(id=rnd.choice(notes).id)
            if not hasattr(g, "bill"):
                attempt(lambda: purchasing.record_bill(receipt=g, supplier_ref=f"B{i}", amount=max(g.total + D(rnd.randint(-900, 900)) / 1000, D(0)), user=owner, accept_difference=True, note="diff"))
        elif act == "down":
            attempt(lambda: purchasing.write_down(branch=branch, product_id=p.id, unit_value=cost(), reason="old", user=owner, warehouse=wh))
            attempt(lambda: purchasing.write_back(branch=branch, product_id=p.id, unit_value=cost(), reason="back", user=owner, warehouse=wh))
        elif act == "adjust":
            attempt(lambda: purchasing.adjust(branch=branch, product_id=p.id, qty_delta=rnd.choice(["-0.250", "2.5"]), reason="count", user=owner))
        ledger_ok()
    assert sold and all(x.value >= 0 and (x.qty or x.value == 0) for x in StockLevel.objects.all())


@pytest.mark.parametrize("seed", range(12))
def test_nothing_sold_is_no_cost_and_no_profit(shop, seed):
    """Receipts, bills that differ and goods sent back, in any order, before any sale."""
    import random
    t, owner, branch = shop
    rnd, p, got = random.Random(seed), product(owner), []
    for _ in range(14):
        what = rnd.choice(("receive", "receive", "return", "return", "bill")) if got else "receive"
        try:
            with transaction.atomic():
                if what == "receive":
                    got.append(grn(owner, branch, p, rnd.randint(1, 12), rnd.choice(("1", "2", "3.333", "0.777", "5"))))
                    continue
                g = GoodsReceipt.objects.get(id=rnd.choice(got).id)
                if what == "return":
                    payables.send_back(receipt=g, reason="x", user=owner, lines=[{"line_id": g.lines.get().id, "qty": rnd.randint(1, int(g.lines.get().qty))}])
                else:
                    purchasing.record_bill(receipt=g, supplier_ref="b", amount=purchasing.expected_bill(g) + D(rnd.choice(("0", "1.5", "4"))), user=owner, accept_difference=True, note="n")
        except DomainError:         # already billed, or more than came
            continue
        assert balance("COGS_PRODUCTS") == 0
    books_ok(t)
