"""Phase 4: warehouses, transfers, counts, batches, serial numbers and warranty."""
import threading
import uuid
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.db import DatabaseError, connection, transaction
from django.db.models import F, Sum

from apps.accounting.models import JournalLine
from apps.accounting.services.integrity import check_books
from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.features.models import Feature, TenantFeature, TenantLimit
from apps.inventory.models import (Batch, BatchLevel, Product, Serial, StockCount, StockCountEntry, StockLevel, StockLocation, StockMove, StockMoveBatch,
                                   StockTransfer, Supplier, Unit, Warehouse, WarrantyClaim)
from apps.inventory.services import counts, purchasing, stock, transfers
from apps.pos.models import InvoiceLine
from apps.pos.services import sales
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, LegalEntity, Membership
from tests.conftest import add_member
from tests.test_features import code
from tests.test_retail_products import API, balance, do_import, product, sell
from tests.test_retail_products import client_for as _client_for
from tests.test_retail_products import shop as base_shop  # noqa: F401

ON = ("retail_pos", "exchanges", "warehouses", "stock_transfers", "stocktaking", "batches", "expiry", "serials", "imei", "warranty")


@pytest.fixture
def shop(base_shop):  # noqa: F811
    t, owner, branch = base_shop
    for f in ON:
        TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code=f), defaults={"enabled": True})
    return t, owner, branch


def client_for(user, tenant):
    c = _client_for(user, tenant)
    send = c.post
    c.post = lambda path, data=None, **kw: send(path, data, **{"format": "json", "HTTP_IDEMPOTENCY_KEY": uuid.uuid4().hex, **kw})
    patch = c.patch
    c.patch = lambda path, data=None, **kw: patch(path, data, **{"format": "json", **kw})
    return c


def stocked(owner, branch, qty=10, cost="2.000", batches=None, serials=None, **kw):
    """A product bought through the ordinary goods receipt, so stock and ledger start equal."""
    p = product(owner, **kw)
    grn(owner, branch, p, qty, cost, batches, serials)
    return p


def grn(owner, branch, p, qty, cost="2.000", batches=None, serials=None, warehouse=None):
    sup = Supplier.objects.first() or Supplier.objects.create(name="Supplier")
    return purchasing.receive_goods(branch=branch, supplier_id=sup.id, user=owner, warehouse=warehouse,
                                    lines=[purchasing.ReceiptLineIn(p.id, D(qty), D(cost), batches or [], serials or [])])


def level(p, branch, wh=None):
    return StockLevel.objects.filter(product=p, branch=branch, warehouse=wh).first()


def ledger_ok():
    """The value of the shelves = the inventory accounts to the fils, for the company and for every branch, and the platform's own book check agrees."""
    assert check_books(Branch.objects.first().legal_entity) == []
    from apps.accounting.models import AccountRoleMapping
    accs = AccountRoleMapping.objects.filter(role__in=["INVENTORY_RETAIL", "INVENTORY_SUPPLIES"]).values("account_id")
    for b in Branch.objects.all():
        held = StockLevel.objects.filter(branch=b).aggregate(s=Sum("value"))["s"] or D("0")
        x = JournalLine.objects.filter(account_id__in=accs, branch=b).aggregate(d=Sum("debit"), c=Sum("credit"))
        assert held == (x["d"] or 0) - (x["c"] or 0), b.name_en
    for lv in StockLevel.objects.all():
        assert lv.qty == (StockMove.objects.filter(branch=lv.branch_id, warehouse=lv.warehouse_id, product=lv.product_id).aggregate(s=Sum("qty"))["s"] or 0)
        assert (lv.batches.aggregate(s=Sum("qty"))["s"] or 0) <= lv.qty


def second_branch(t):
    return Branch.objects.create(legal_entity=Branch.objects.first().legal_entity, name_ar="الثاني", name_en="Second", code="B2", business_type="retail")


# ---------- warehouses ----------
def test_salon_cannot_reach_any_of_it(company_a):
    from apps.identity.models import User
    t, _, _ = company_a
    c = client_for(User.objects.get(email="owner@mykids.test"), t)
    for path in ("levels", "alerts", "warehouses", "transfers", "counts", "batches", "serials", "warranty"):
        r = c.get(API + "stock/" + path)
        assert r.status_code == 403 and code(r) == "feature_disabled", path


def test_warehouse_has_its_own_stock_and_the_till_sells_the_shelf(shop):
    t, owner, branch = shop
    c = client_for(owner, t)
    w = c.post(API + "stock/warehouses", {"branch_id": branch.id, "name": "المخزن", "kind": "storage"}).json()
    assert code(c.post(API + "stock/warehouses", {"branch_id": branch.id, "name": "المخزن"})) == "name_exists"
    p = product(owner, price="5.000")
    sup = Supplier.objects.create(name="S")
    r = c.post(API + "inventory/receipts", {"branch_id": branch.id, "warehouse_id": w["id"], "supplier_id": sup.id,
                                            "lines": [{"product_id": p.id, "qty": "10", "unit_cost": "2"}]})
    assert r.status_code == 201, r.content
    with pytest.raises(DomainError) as e:
        sell(t, owner, branch, [{"product_id": p.id}])
    assert e.value.code == "stock_insufficient"
    r = c.post(API + "stock/relocate", {"branch_id": branch.id, "from_warehouse_id": w["id"], "lines": [{"product_id": p.id, "qty": "4"}]})
    assert r.status_code == 201, r.content
    sell(t, owner, branch, [{"product_id": p.id, "qty": "3"}])
    assert level(p, branch).qty == 1 and level(p, branch, w["id"]).qty == 6
    out = c.get(API + f"retail/products?branch_id={branch.id}").json()["results"][0]
    assert out["stock"] == "1" and out["stored"] == "6"
    assert code(c.patch(API + f"stock/warehouses/{w['id']}", {"is_active": False})) == "warehouse_not_empty"
    rows = c.get(API + f"stock/levels?product_id={p.id}").json()
    assert {(x["place"], x["qty"]) for x in rows["results"]} == {("", "1"), ("المخزن", "6")} and rows["value"] == "14.000"
    ledger_ok()


def test_warehouse_limit_and_foreign_warehouse(shop):
    t, owner, branch = shop
    c, b2 = client_for(owner, t), second_branch(t)
    TenantLimit.objects.update_or_create(tenant=t, key="warehouses", defaults={"value": 1})
    w = c.post(API + "stock/warehouses", {"branch_id": branch.id, "name": "A"})
    assert w.status_code == 201
    assert code(c.post(API + "stock/warehouses", {"branch_id": branch.id, "name": "B"})) == "plan_limit_warehouses"
    p = stocked(owner, branch)
    r = c.post(API + "inventory/adjust", {"branch_id": b2.id, "warehouse_id": w.json()["id"], "product_id": p.id, "qty_delta": "1", "reason": "x"})
    assert code(r) == "warehouse_unknown"           # a warehouse of another branch


def test_locations(shop):
    t, owner, branch = shop
    c, p = client_for(owner, t), product(owner)
    r = c.post(API + "stock/locations", {"branch_id": branch.id, "code": "A-01", "product_ids": [p.id]})
    assert r.status_code == 201 and r.json()["products"][0]["id"] == p.id
    assert code(c.post(API + "stock/locations", {"branch_id": branch.id, "code": "A-01"})) == "name_exists"
    assert c.patch(API + f"stock/locations/{r.json()['id']}", {"product_ids": []}).json()["products"] == []


# ---------- transfers ----------
def test_transfer_between_branches_all_the_way(shop):
    t, owner, branch = shop
    c, b2 = client_for(owner, t), second_branch(t)
    p = stocked(owner, branch, 10, "2.000", price="5.000")
    r = c.post(API + "stock/transfers", {"from_branch_id": branch.id, "to_branch_id": b2.id, "lines": [{"product_id": p.id, "qty": "6"}]})
    assert r.status_code == 201, r.content
    tr, line = r.json()["id"], r.json()["lines"][0]["id"]
    step = lambda a, d=None: c.post(API + f"stock/transfers/{tr}/{a}", d or {})      # noqa: E731
    assert code(step("send")) == "transfer_wrong_status"
    assert step("approve").json()["status"] == "approved"
    assert (level(p, branch).qty, level(p, branch).reserved) == (10, 6)
    with pytest.raises(DomainError):                                   # what is reserved is not for sale
        sell(t, owner, branch, [{"product_id": p.id, "qty": "5"}])
    assert step("send").json()["status"] == "sent"
    assert (level(p, branch).qty, level(p, branch).reserved) == (4, 0)
    ledger_ok()                                                        # on the road: still the sender's value
    assert code(step("send")) == "transfer_wrong_status"
    r = step("receive", {"lines": [{"line_id": line, "qty": "4"}]})
    assert r.json()["status"] == "review" and level(p, b2).qty == 4 and level(p, b2).avg_cost == 2
    ledger_ok()
    assert code(step("settle", {"reason": "box fell", "lines": [{"line_id": line, "lost": "1"}]})) == "transfer_difference_open"
    r = step("settle", {"reason": "box fell", "lines": [{"line_id": line, "lost": "1", "returned": "1"}]})
    assert r.json()["status"] == "done", r.content
    assert level(p, branch).qty == 5 and level(p, b2).qty == 4 and balance("INVENTORY_LOSSES") == 2
    ledger_ok()


def test_transfer_cancel_releases_and_permissions(shop):
    t, owner, branch = shop
    b2 = second_branch(t)
    p = stocked(owner, branch, 10)
    man = add_member(t, "stock2@shop.test", "inventory_officer", b2)
    c, boss = client_for(man, t), client_for(owner, t)
    tr = c.post(API + "stock/transfers", {"from_branch_id": branch.id, "to_branch_id": b2.id, "lines": [{"product_id": p.id, "qty": "6"}]}).json()["id"]
    assert c.post(API + f"stock/transfers/{tr}/approve", {}).status_code == 403
    boss.post(API + f"stock/transfers/{tr}/approve", {})
    assert c.post(API + f"stock/transfers/{tr}/send", {}).status_code == 403          # not their branch
    assert code(boss.post(API + f"stock/transfers/{tr}/cancel", {})) == "reason_required"
    assert boss.post(API + f"stock/transfers/{tr}/cancel", {"reason": "no"}).json()["status"] == "cancelled"
    assert level(p, branch).reserved == 0
    other = add_member(t, "stock3@shop.test", "inventory_officer", Branch.objects.create(legal_entity=branch.legal_entity, name_ar="ث", code="B3", business_type="retail"))
    assert client_for(other, t).get(API + f"stock/transfers/{tr}").status_code == 403


def test_transfer_to_another_company_is_refused(shop):
    t, owner, branch = shop
    e = branch.legal_entity
    e2 = LegalEntity.objects.create(name_ar="أخرى", name_en="Other", **{f: getattr(e, f) for f in ("currency",) if hasattr(e, f)})
    b2 = Branch.objects.create(legal_entity=e2, name_ar="ث", code="X2", business_type="retail")
    p = stocked(owner, branch, 5)
    with pytest.raises(DomainError) as x:
        transfers.request(from_branch=branch, from_warehouse=None, to_branch=b2, to_warehouse=None, lines=[transfers.LineIn(p.id, D(1))], user=owner)
    assert x.value.code == "transfer_other_entity"


def test_same_transfer_step_twice_moves_once(shop):
    t, owner, branch = shop
    c, b2, p = client_for(owner, t), second_branch(t), stocked(owner, branch, 10)
    tr = c.post(API + "stock/transfers", {"from_branch_id": branch.id, "to_branch_id": b2.id, "lines": [{"product_id": p.id, "qty": "6"}]}).json()["id"]
    c.post(API + f"stock/transfers/{tr}/approve", {})
    key = uuid.uuid4().hex
    a = c.post(API + f"stock/transfers/{tr}/send", {}, HTTP_IDEMPOTENCY_KEY=key)
    b = c.post(API + f"stock/transfers/{tr}/send", {}, HTTP_IDEMPOTENCY_KEY=key)
    assert a.status_code == b.status_code == 200 and level(p, branch).qty == 4
    assert StockMove.objects.filter(source_type="inventory.transfer").count() == 2


# ---------- batches ----------
def lots(today, *rows):
    return [{"number": n, "expires_on": today + timedelta(days=d), "qty": D(q)} for n, d, q in rows]


def test_first_expired_first_out_and_expired_stock_is_blocked(shop):
    t, owner, branch = shop
    today = business_date()
    p = product(owner, price="1.000", track_batch=True, track_expiry=True)
    with pytest.raises(DomainError) as e:
        grn(owner, branch, p, 5)
    assert e.value.code == "batch_required"
    with pytest.raises(DomainError) as e:
        grn(owner, branch, p, 5, batches=[{"number": "X", "qty": D(5)}])
    assert e.value.code == "expiry_required"
    grn(owner, branch, p, 9, "0.500", lots(today, ("LATE", 90, 4), ("SOON", 5, 3), ("OLD", -1, 2)))
    inv = sell(t, owner, branch, [{"product_id": p.id, "qty": "4"}])
    line = InvoiceLine.objects.get(invoice=inv)
    assert [(x["number"], D(x["qty"])) for x in line.batches] == [("SOON", D(3)), ("LATE", D(1))]
    with pytest.raises(DomainError) as e:
        sell(t, owner, branch, [{"product_id": p.id, "qty": "4"}])        # 5 left, 2 of them expired
    assert e.value.code == "stock_expired"
    # a return goes back into the batches it came from
    sales.credit_note(inv, lines=[(line.id, "2", "2")], reason="r", refund=None, user=owner)
    assert BatchLevel.objects.get(batch__number="SOON").qty == 2
    # expired goods are thrown away by batch, as a loss
    old = Batch.objects.get(number="OLD")
    c = client_for(owner, t)
    r = c.post(API + "inventory/adjust", {"branch_id": branch.id, "product_id": p.id, "qty_delta": "-2", "reason": "expired", "cause": "expired",
                                          "batches": [{"batch_id": old.id, "qty": "2"}]})
    assert r.status_code == 201, r.content
    assert balance("INVENTORY_LOSSES") == 1 and StockMove.objects.filter(kind="expiry").count() == 1
    ledger_ok()
    a = c.get(API + "stock/alerts").json()
    assert (a["expired"], a["near"]) == (0, 1)
    assert [b["number"] for b in c.get(API + "stock/batches?show=near&days=10").json()["results"]] == ["SOON"]


def test_recall_stops_sales_and_finds_the_buyers(shop):
    t, owner, branch = shop
    from apps.customers.models import Customer
    p = product(owner, price="1.000", track_batch=True)
    grn(owner, branch, p, 5, batches=[{"number": "B1", "qty": D(5)}])
    cust = Customer.objects.create(full_name="Mona", phone="+96555512345")
    inv = sell(t, owner, branch, [{"product_id": p.id, "qty": "2"}], customer_id=cust.id)
    c, b = client_for(owner, t), Batch.objects.get()
    assert c.patch(API + f"stock/batches/{b.id}", {"status": "recalled", "reason": "supplier notice"}).status_code == 200
    with pytest.raises(DomainError):
        sell(t, owner, branch, [{"product_id": p.id}])
    out = c.get(API + f"stock/batches/{b.id}").json()
    assert out["qty"] == "3" and out["sold_on"][0]["number"] == inv.number and out["sold_on"][0]["customer"] == "Mona"


def test_stock_from_before_batches_is_sold_first_and_can_be_named(shop):
    t, owner, branch = shop
    p = stocked(owner, branch, 5, price="1.000")
    p.track_batch = True
    p.save()
    grn(owner, branch, p, 5, batches=[{"number": "N", "qty": D(5)}])
    sell(t, owner, branch, [{"product_id": p.id, "qty": "2"}])
    assert BatchLevel.objects.get().qty == 5
    c = client_for(owner, t)
    assert code(c.post(API + "stock/batches/assign", {"branch_id": branch.id, "product_id": p.id, "number": "O", "qty": "4"})) == "stock_insufficient"
    assert c.post(API + "stock/batches/assign", {"branch_id": branch.id, "product_id": p.id, "number": "O", "qty": "3"}).status_code == 201
    assert stock.unbatched(level(p, branch)) == 0 and level(p, branch).qty == 8


def test_batches_travel_with_a_transfer(shop):
    t, owner, branch = shop
    b2, today = second_branch(t), business_date()
    p = product(owner, price="1.000", track_batch=True, track_expiry=True)
    grn(owner, branch, p, 6, batches=lots(today, ("A", 10, 3), ("B", 20, 3)))
    tr = transfers.request(from_branch=branch, from_warehouse=None, to_branch=b2, to_warehouse=None, lines=[transfers.LineIn(p.id, D(4))], user=owner)
    transfers.approve(tr, user=owner)
    transfers.send(tr, user=owner)
    Batch.objects.filter(number="A").update(expires_on=today - timedelta(days=1), made_on=None)     # expired on the road
    transfers.receive(tr, user=owner)
    assert {(x.batch.number, x.qty) for x in BatchLevel.objects.filter(level__branch=b2)} == {("A", D(3)), ("B", D(1))}
    ledger_ok()


# ---------- serial numbers ----------
def test_a_serial_number_is_sold_once(shop):
    t, owner, branch = shop
    c = client_for(owner, t)
    p = product(owner, price="100.000", track_serial=True, warranty_months=12)
    sup = Supplier.objects.create(name="S")
    body = {"branch_id": branch.id, "supplier_id": sup.id, "lines": [{"product_id": p.id, "qty": "2", "unit_cost": "80"}]}
    assert code(c.post(API + "inventory/purchases", body)) == "serials_required"
    body["lines"][0]["serials"] = [{"serial": "490154203237518", "serial2": "356938035643809"}, "sn 2"]
    r = c.post(API + "inventory/purchases", body)
    assert r.status_code == 201, r.content
    assert code(c.post(API + "inventory/purchases", body)) == "serial_exists"
    with pytest.raises(DomainError) as e:
        sell(t, owner, branch, [{"product_id": p.id}])
    assert e.value.code == "serials_required"
    scan = c.get(API + f"retail/scan?branch_id={branch.id}&code=356938035643809").json()        # the second IMEI finds the piece
    assert scan["product"]["id"] == p.id and scan["serial"] == "490154203237518"
    inv = sell(t, owner, branch, [{"product_id": p.id, "serials": ["356938035643809"]}])
    line = InvoiceLine.objects.get(invoice=inv)
    s = Serial.objects.get(serial="490154203237518")
    assert s.status == "sold" and s.sold_line_id == line.id and line.serials[0]["serial"] == s.serial
    assert (s.warranty_until.year, s.warranty_until.month) == (inv.business_date.year + 1, inv.business_date.month)
    with pytest.raises(DomainError) as e:
        sell(t, owner, branch, [{"product_id": p.id, "serials": ["490154203237518"]}])
    assert e.value.code == "serial_sold"
    # returned: back in stock and sellable again, with its whole history
    sales.credit_note(inv, lines=[(line.id, "100", "1")], reason="r", refund=None, user=owner)
    s.refresh_from_db()
    assert s.status == "in_stock" and s.warranty_until is None
    sell(t, owner, branch, [{"product_id": p.id, "serials": [s.serial]}])
    assert [m["kind"] for m in c.get(API + f"stock/serials/{s.id}").json()["moves"]] == ["sale", "return", "sale", "receipt"]
    ledger_ok()


def test_return_some_of_the_pieces(shop):
    t, owner, branch = shop
    p = product(owner, price="10.000", track_serial=True)
    grn(owner, branch, p, 3, serials=["A", "B", "C"])
    inv = sell(t, owner, branch, [{"product_id": p.id, "qty": "3", "serials": ["A", "B", "C"]}])
    line = InvoiceLine.objects.get(invoice=inv)
    with pytest.raises(DomainError) as e:
        sales.credit_note(inv, lines=[(line.id, "10", "1")], reason="r", refund=None, user=owner)
    assert e.value.code == "serials_required"
    with pytest.raises(DomainError):
        sales.credit_note(inv, lines=[(line.id, "10", "1", ["Z"])], reason="r", refund=None, user=owner)
    sales.credit_note(inv, lines=[(line.id, "10", "1", ["B"])], reason="r", refund=None, user=owner)
    assert set(Serial.objects.filter(status="in_stock").values_list("serial", flat=True)) == {"B"}


def test_warranty_claim_with_replacement(shop):
    t, owner, branch = shop
    c = client_for(owner, t)
    p = product(owner, price="10.000", track_serial=True, warranty_months=6)
    grn(owner, branch, p, 2, serials=["A", "B"])
    claim = {"branch_id": branch.id, "serial": "A", "problem": "no power"}
    assert code(c.post(API + "stock/warranty", claim)) == "serial_not_sold"
    sell(t, owner, branch, [{"product_id": p.id, "serials": ["A"]}])
    r = c.post(API + "stock/warranty", claim)
    assert r.status_code == 201 and r.json()["in_warranty"]
    assert code(c.post(API + "stock/warranty", claim)) == "claim_open"
    url = API + f"stock/warranty/{r.json()['id']}"
    assert c.patch(url, {"status": "repair", "note": "sent"}).json()["status"] == "repair"
    assert code(c.patch(url, {"status": "done", "outcome": "replaced"})) == "claim_replacement_needed"
    r = c.patch(url, {"status": "done", "outcome": "replaced", "replacement": "B"})
    assert r.status_code == 200 and len(r.json()["events"]) == 3, r.content
    a, b = Serial.objects.get(serial="A"), Serial.objects.get(serial="B")
    assert (a.status, b.status, b.warranty_until) == ("out", "sold", a.warranty_until) and balance("INVENTORY_LOSSES") == 2
    assert code(c.patch(url, {"status": "repair"})) == "claim_closed"
    ledger_ok()


# ---------- bought back from the customer ----------
def test_a_sold_piece_is_bought_back(shop):
    t, owner, branch = shop
    c = client_for(owner, t)
    new, used = product(owner, price="200.000", track_serial=True, warranty_months=12), product(owner, price="150.000", track_serial=True, warranty_months=1)
    grn(owner, branch, new, 2, cost="100", serials=[{"serial": "A", "serial2": "A2"}, "B"])
    first = sell(t, owner, branch, [{"product_id": new.id, "qty": "2", "serials": ["A", "B"]}])
    line = {"product_id": used.id, "qty": "1", "unit_cost": "60", "serials": ["a2"]}            # its second number is scanned
    body = {"branch_id": branch.id, "supplier_name": "Customer", "lines": [line]}
    assert code(c.post(API + "inventory/purchases", body)) == "serial_sold_before"
    line["buy_back"] = True
    line["serials"] = [{"serial": "A", "serial2": "Z"}]                                         # not the numbers we sold
    assert code(c.post(API + "inventory/purchases", body)) == "serial_exists"
    line["serials"] = ["A2"]
    claim = c.post(API + "stock/warranty", {"branch_id": branch.id, "serial": "A", "problem": "screen"}).json()
    assert code(c.post(API + "inventory/purchases", body)) == "serial_in_claim"
    assert c.patch(API + f"stock/warranty/{claim['id']}", {"status": "done", "outcome": "rejected"}).status_code == 200
    assert c.post(API + "inventory/purchases", body).status_code == 201
    assert code(c.post(API + "inventory/purchases", body)) == "serial_exists"                   # ours now
    old, now = Serial.objects.filter(serial="A").order_by("id")
    assert (old.status, old.bought_back, old.product_id, old.sold_line.invoice_id) == ("sold", True, new.id, first.id)
    assert (now.status, now.serial2, now.product_id, now.sold_line_id, level(used, branch).value) == ("in_stock", "A2", used.id, None, D(60))
    assert code(c.post(API + "stock/warranty", {"branch_id": branch.id, "serial": "A", "problem": "screen"})) == "serial_not_sold"

    ln = first.lines.get()
    for qty, pieces in (("1", ["A"]), ("2", [])):
        with pytest.raises(DomainError) as e:
            sales.credit_note(first, lines=[(ln.id, D(200) * D(qty), D(qty), pieces)], reason="x", refund=None, user=owner)
        assert e.value.code == "serial_bought_back"
    second = sell(t, owner, branch, [{"product_id": used.id, "serials": ["A"]}])
    assert Serial.objects.get(id=now.id).sold_line.invoice_id == second.id and Serial.objects.get(id=old.id).sold_line.invoice_id == first.id
    sales.credit_note(first, lines=[(ln.id, D(200), D(1), ["B"])], reason="x", refund=None, user=owner)    # the other piece still comes back
    assert level(new, branch).qty == 1 and Serial.objects.get(serial="B").status == "in_stock"
    assert c.post(API + "inventory/purchases", body).status_code == 201                          # and A a second time
    assert Serial.objects.filter(serial="A", bought_back=True).count() == 2
    ledger_ok()


@pytest.mark.parametrize("method", ["average", "fifo"])
def test_a_buy_back_by_mistake_is_sent_back(shop, method):
    """The customer has the old sale again, and the number can be bought under the right product."""
    from apps.inventory.services import warranty
    t, owner, branch = shop
    LegalEntity.objects.update(stock_method=method)
    TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code="purchase_orders"), defaults={"enabled": True})
    c = client_for(owner, t)
    new, used = product(owner, price="200.000", track_serial=True, warranty_months=12), product(owner, price="150.000", track_serial=True)
    grn(owner, branch, new, 2, cost="100", serials=["A", "B"])
    inv = sell(t, owner, branch, [{"product_id": new.id, "qty": "2", "serials": ["A", "B"]}])

    def buy(p):
        r = c.post(API + "inventory/purchases", {"branch_id": branch.id, "supplier_name": "C", "lines": [{"product_id": p.id, "qty": "1", "unit_cost": "60", "serials": ["A"], "buy_back": True}]})
        assert r.status_code == 201, r.content
        return r.json()

    def undo(g):
        return c.post(API + "purchasing/returns", {"receipt_id": g["id"], "warehouse_id": None, "reason": "mistake", "lines": [{"line_id": g["lines"][0]["id"], "qty": "1", "serials": ["A"]}]})
    wrong = buy(new)
    shown = c.get(API + f"pos/invoices/{inv.id}").json()["lines"][0]
    assert shown["bought_back"] == ["A"]
    assert undo(wrong).status_code == 201
    old = Serial.objects.get(serial="A", bought_back=False)
    assert (old.status, old.sold_line.invoice_id) == ("sold", inv.id) and c.get(API + f"pos/invoices/{inv.id}").json()["lines"][0]["bought_back"] == []
    assert c.post(API + "stock/warranty", {"branch_id": branch.id, "serial": "A", "problem": "x"}).status_code == 201
    warranty.update_claim(WarrantyClaim.objects.get(), user=owner, status="done", outcome="rejected")          # settled: a piece in an open claim cannot be bought back
    right = buy(used)
    second = sell(t, owner, branch, [{"product_id": used.id, "serials": ["A"]}])
    sales.credit_note(second, lines=[(second.lines.get().id, D(150), D(1), ["A"])], reason="x", refund=None, user=owner)
    assert undo(right).status_code == 201                                   # it was sold since: a real return to who sold it to us
    assert Serial.objects.get(id=old.id).bought_back
    assert [(x["status"], x["bought_back"]) for x in c.get(API + "stock/serials?q=A").json()["results"] if x["serial"] == "A"] == [("out", False), ("out", False), ("sold", True)]
    ledger_ok()


def test_a_bought_back_piece_given_as_a_replacement_keeps_the_old_sale_closed(shop):
    """It went to another customer and came back from them, so sending it to who sold it to the shop is no mistake being undone."""
    from apps.inventory.services import stock, warranty
    t, owner, branch = shop
    TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code="purchase_orders"), defaults={"enabled": True})
    c, p = client_for(owner, t), product(owner, price="200.000", track_serial=True, warranty_months=12)
    grn(owner, branch, p, 2, cost="100", serials=["A", "B"])
    sell(t, owner, branch, [{"product_id": p.id, "serials": ["A"]}])
    other = sell(t, owner, branch, [{"product_id": p.id, "serials": ["B"]}])
    g = c.post(API + "inventory/purchases", {"branch_id": branch.id, "supplier_name": "C", "lines": [{"product_id": p.id, "qty": "1", "unit_cost": "60", "serials": ["A"], "buy_back": True}]}).json()
    claim = warranty.open_claim(branch=branch, serial=stock.find_serial("B"), problem="x", user=owner)
    warranty.update_claim(claim, user=owner, status="done", outcome="replaced", replacement=stock.find_serial("A"))
    sales.credit_note(other, lines=[(other.lines.get().id, D(200), D(1), ["A"])], reason="x", refund=None, user=owner)
    r = c.post(API + "purchasing/returns", {"receipt_id": g["id"], "warehouse_id": None, "reason": "x", "lines": [{"line_id": g["lines"][0]["id"], "qty": "1", "serials": ["A"]}]})
    assert r.status_code == 201, r.content
    assert Serial.objects.filter(serial="A", status="sold").get().bought_back
    ledger_ok()


def test_buying_back_needs_the_right_to_buy_and_stays_in_the_company(shop):
    t, owner, branch = shop
    p = product(owner, price="10.000", track_serial=True)
    grn(owner, branch, p, 1, serials=["A"])
    sell(t, owner, branch, [{"product_id": p.id, "serials": ["A"]}])
    body = {"branch_id": branch.id, "supplier_name": "C", "lines": [{"product_id": p.id, "qty": "1", "unit_cost": "5", "serials": ["A"], "buy_back": True}]}
    assert client_for(add_member(t, "till9@shop.test", "service_provider", branch), t).post(API + "inventory/purchases", body).status_code == 403
    assert not Serial.objects.filter(bought_back=True).exists() and Serial.objects.count() == 1
    assert client_for(owner, t).post(API + "inventory/purchases", body).status_code == 201


# ---------- counting ----------
def entry(**kw):
    return {"client_id": str(uuid.uuid4()), **kw}


def test_count_while_the_shop_keeps_selling(shop):
    t, owner, branch = shop
    c = client_for(owner, t)
    a = stocked(owner, branch, 10, "2.000", price="5.000", name="A", barcodes=[{"code": "1111"}])
    b = stocked(owner, branch, 8, "1.000", price="5.000", name="B")
    n = c.post(API + "stock/counts", {"branch_id": branch.id}).json()
    assert n["lines"] == 2 and n["differences"] is None                       # blind
    url = API + f"stock/counts/{n['id']}"
    e = entry(code="1111", qty="9")
    r = c.post(url + "/entries", {"entries": [e, e, entry(code="9999"), entry(product_id=b.id, qty="8")]}).json()["results"]
    assert [x.get("ok") for x in r] == [True, True, False, True] and r[1]["new"] is False and r[2]["code"] == "barcode_unknown"
    assert r[0]["line"]["counted"] == "9" and "expected" not in r[0]["line"]
    sell(t, owner, branch, [{"product_id": a.id, "qty": "2"}])                # after it was counted: must not matter
    assert c.post(url + "/submit", {}).json()["differences"] == 1
    late = c.post(url + "/entries", {"entries": [entry(product_id=b.id, qty="1")]}).json()["results"][0]
    assert late["code"] == "count_wrong_status"
    out = c.post(url + "/approve", {})
    assert out.json()["status"] == "approved", out.content
    assert level(a, branch).qty == 7 and level(b, branch).qty == 8            # 10 − 1 missing − 2 sold
    assert code(c.post(url + "/approve", {})) == "count_wrong_status"
    ledger_ok()


def test_recount_scope_members_and_uncounted(shop):
    t, owner, branch = shop
    a, b = stocked(owner, branch, 10, name="A"), stocked(owner, branch, 5, name="B")
    clerk = add_member(t, "clerk@shop.test", "inventory_officer", branch)
    helper = add_member(t, "helper@shop.test", "inventory_officer", branch)
    c, boss = client_for(clerk, t), client_for(owner, t)
    n = c.post(API + "stock/counts", {"branch_id": branch.id, "scope": "products", "product_ids": [a.id],
                                      "membership_ids": [Membership.objects.get(user=clerk).id]}).json()
    url = API + f"stock/counts/{n['id']}"
    assert c.post(url + "/entries", {"entries": [entry(product_id=b.id, qty="1")]}).json()["results"][0]["code"] == "count_out_of_scope"
    assert client_for(helper, t).post(url + "/entries", {"entries": [entry(product_id=a.id, qty="1")]}).json()["results"][0]["code"] == "count_not_yours"
    line = c.post(url + "/entries", {"entries": [entry(product_id=a.id, qty="3")]}).json()["results"][0]["line"]["id"]
    c.post(url + "/submit", {})
    assert c.post(url + "/approve", {}).status_code == 403
    assert boss.post(url + "/recount", {"line_ids": [line]}).json()["status"] == "counting"
    c.post(url + "/entries", {"entries": [entry(product_id=a.id, qty="4"), entry(product_id=a.id, qty="6")]})
    c.post(url + "/submit", {})
    boss.post(url + "/approve", {})
    assert level(a, branch).qty == 10 and StockCountEntry.objects.count() == 3
    # a full count where one product was never found
    n = counts.start(branch=branch, warehouse=None, scope="full", user=owner)
    counts.add(n, user=owner, product_id=a.id, qty="10")
    counts.submit(n, user=owner)
    counts.approve(n, user=owner, uncounted="zero")
    assert level(a, branch).qty == 10 and level(b, branch).qty == 0
    ledger_ok()


def test_count_batches_and_serials(shop):
    t, owner, branch = shop
    p = product(owner, name="M", track_batch=True)
    grn(owner, branch, p, 6, batches=[{"number": "B1", "qty": D(4)}, {"number": "B2", "qty": D(2)}])
    s = product(owner, name="S", track_serial=True)
    grn(owner, branch, s, 3, serials=["X1", "X2", "X3"])
    n = counts.start(branch=branch, warehouse=None, scope="full", user=owner)
    assert n.lines.count() == 3
    with pytest.raises(DomainError) as e:
        counts.add(n, user=owner, product_id=p.id, qty="4")
    assert e.value.code == "batch_required"
    counts.add(n, user=owner, product_id=p.id, qty="5", batch_number="B1")
    counts.add(n, user=owner, product_id=p.id, qty="2", batch_number="B2")
    counts.add(n, user=owner, code="x1")
    counts.add(n, user=owner, code="X3")
    with pytest.raises(DomainError) as e:
        counts.add(n, user=owner, code="X3")
    assert e.value.code == "serial_counted"
    counts.submit(n, user=owner)
    counts.approve(n, user=owner)
    assert BatchLevel.objects.get(batch__number="B1").qty == 5 and level(p, branch).qty == 7
    assert level(s, branch).qty == 2 and Serial.objects.get(serial="X2").status == "out"
    ledger_ok()


def test_cycle_count_takes_the_products_counted_longest_ago(shop):
    t, owner, branch = shop
    ps = [stocked(owner, branch, 2, name=f"P{i}") for i in range(3)]
    first = counts.start(branch=branch, warehouse=None, scope="cycle", user=owner, size=2)
    assert set(first.lines.values_list("product_id", flat=True)) == {ps[0].id, ps[1].id}
    for p in ps[:2]:
        counts.add(first, user=owner, product_id=p.id, qty="2")
    counts.submit(first, user=owner)
    counts.approve(first, user=owner)
    again = counts.start(branch=branch, warehouse=None, scope="cycle", user=owner, size=1)
    assert list(again.lines.values_list("product_id", flat=True)) == [ps[2].id]


# ---------- the database itself refuses ----------
def test_history_is_immutable_and_companies_stay_apart(shop):
    t, owner, branch = shop
    p = product(owner, track_batch=True)
    grn(owner, branch, p, 5, batches=[{"number": "B1", "qty": D(5)}])
    with pytest.raises(DatabaseError), transaction.atomic():
        StockMoveBatch.objects.update(qty=9)
    with pytest.raises(DatabaseError), transaction.atomic():
        StockLevel.objects.update(reserved=99)
    from tests.test_features import make_shop
    other = make_shop("two@shop.test", name="Two")
    with tenant_context(other.id):
        assert not Batch.objects.exists()
        w = Warehouse.objects.create(branch=Branch.objects.get(), name="W")
    with pytest.raises(DatabaseError), transaction.atomic():
        StockLevel.objects.update(warehouse_id=w.id)


def test_training_reset_clears_stock_work(db):
    from apps.identity.models import User
    from apps.tenancy.services.training import go_live
    from tests.test_features import make_shop
    t = make_shop(training=True)
    with tenant_context(t.id):
        _training_work(t, User.objects.get(email="owner@shop.test"), Branch.objects.get(), go_live)


def _training_work(t, owner, branch, go_live):
    b2 = second_branch(t)
    p = product(owner, track_batch=True)
    s = product(owner, name="S", track_serial=True)
    grn(owner, branch, p, 5, batches=[{"number": "B1", "qty": D(5)}])
    grn(owner, branch, s, 1, serials=["Q"])
    sell(t, owner, branch, [{"product_id": s.id, "serials": ["Q"]}])
    tr = transfers.request(from_branch=branch, from_warehouse=None, to_branch=b2, to_warehouse=None, lines=[transfers.LineIn(p.id, D(1))], user=owner)
    transfers.approve(tr, user=owner)
    n = counts.start(branch=branch, warehouse=None, scope="full", user=owner)
    counts.add(n, user=owner, product_id=p.id, qty="1", batch_number="B1")
    go_live(t.id, actor=owner)
    assert not any(m.objects.exists() for m in (StockLevel, StockMove, Batch, Serial, StockTransfer, StockCount, WarrantyClaim))
    assert Product.objects.count() == 2


@pytest.mark.django_db(transaction=True)
def test_one_piece_two_tills(shop):
    """Two tills sell the same serial number at the same moment: one invoice."""
    t, owner, branch = shop
    p = product(owner, price="10.000", track_serial=True)
    grn(owner, branch, p, 2, serials=["A", "B"])
    m = Membership.objects.get(user=owner, tenant=t)
    sales.open_session(branch, "0", owner)
    done, gate = [], threading.Barrier(2)

    def run():
        try:
            with tenant_context(t.id):
                gate.wait()
                sales.checkout(sales.CheckoutIn(branch=branch, lines=[sales.LineIn(product_id=p.id, serials=["A"])], payments=[sales.PaymentIn("cash", D("10"))]),
                               user=owner, membership=m)
            done.append("ok")
        except DomainError as e:
            done.append(e.code)
        finally:
            connection.close()
    ts = [threading.Thread(target=run) for _ in range(2)]
    [x.start() for x in ts]
    [x.join() for x in ts]
    assert sorted(done) == ["ok", "serial_sold"]


@pytest.mark.django_db(transaction=True)
def test_a_piece_is_bought_back_once(shop):
    """Two people record the same buy-back at the same moment, each on another product."""
    t, owner, branch = shop
    p, others = product(owner, price="10.000", track_serial=True), [product(owner, price="9.000", track_serial=True) for _ in range(2)]
    grn(owner, branch, p, 1, serials=["A"])
    sell(t, owner, branch, [{"product_id": p.id, "serials": ["A"]}])
    sup, done, gate = Supplier.objects.first(), [], threading.Barrier(2)

    def run(x):
        try:
            with tenant_context(t.id):
                gate.wait()
                purchasing.receive_goods(branch=branch, supplier_id=sup.id, user=owner, lines=[purchasing.ReceiptLineIn(x.id, D(1), D(5), serials=["A"], buy_back=True)])
            done.append("ok")
        except DomainError as e:
            done.append(e.code)
        finally:
            connection.close()
    ts = [threading.Thread(target=run, args=(x,)) for x in others]
    [x.start() for x in ts]
    [x.join() for x in ts]
    assert sorted(done) == ["ok", "serial_exists"] and Serial.objects.filter(serial="A").count() == 2


def test_imei_typo_is_caught(shop):
    t, owner, branch = shop
    p = product(owner, track_serial=True)
    with pytest.raises(DomainError) as e:
        grn(owner, branch, p, 1, serials=["490154203237519"])       # last digit wrong
    assert e.value.code == "imei_invalid"


def test_opening_stock_import_with_batches_and_serials(shop):
    t, owner, branch = shop
    c = client_for(owner, t)
    m = product(owner, name="M", track_batch=True, track_expiry=True)
    s = product(owner, name="S", track_serial=True)
    rows = [["sku", "qty", "cost", "batch", "expires_on", "serial"], [m.sku, "5", "1", "B1", "31/12/2030", ""], [m.sku, "3", "1", "B2", "2031-01-31", ""],
            [s.sku, "1", "50", "", "", "SN1"], [s.sku, "1", "50", "", "", "SN2"]]
    bad = do_import(c, "opening_stock", [*rows, [s.sku, "1", "50", "", "", "SN2"], [m.sku, "1", "1", "", "", ""]], commit=False, branch_id=branch.id).json()
    assert [e["code"] for e in bad["errors"]] == ["serial_exists", "tracked_product"], bad
    r = do_import(c, "opening_stock", rows, branch_id=branch.id)
    assert r.status_code in (200, 201), r.content
    assert level(m, branch).qty == 8 and level(s, branch).qty == 2 and Batch.objects.count() == 2 and Serial.objects.count() == 2
    ledger_ok()


def test_a_quotation_is_sold_with_the_pieces_named_at_the_till(shop):
    t, owner, branch = shop
    from apps.pos.services import quotations
    TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code="quotations"), defaults={"enabled": True})
    p = product(owner, price="10.000", track_serial=True)
    grn(owner, branch, p, 1, serials=["Q1"])
    c = client_for(owner, t)
    c.post(API + "pos/sessions", {"branch_id": branch.id, "opening_float": "0"})
    q = c.post(API + "pos/quotations", {"branch_id": branch.id, "lines": [{"product_id": p.id, "qty": "1"}], "customer_name": "x", "valid_days": 5})
    assert q.status_code == 201, q.content
    body = {"branch_id": branch.id, "quotation_id": q.json()["id"], "lines": [], "expected_total": "10.000", "payments": [{"method": "cash", "amount": "10.000"}]}
    assert code(c.post(API + "pos/checkout", body)) == "serials_required"
    body["lines"] = [{"product_id": p.id, "qty": "1", "serials": ["Q1"]}]
    r = c.post(API + "pos/checkout", body)
    assert r.status_code == 201, r.content
    assert r.json()["lines"][0]["serials"][0]["serial"] == "Q1" and quotations
