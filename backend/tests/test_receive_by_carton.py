"""Quick purchase: goods bought by the carton, and a new product that keeps the code that was scanned."""
import uuid
from decimal import Decimal as D

import pytest

from apps.features.models import Feature, TenantFeature
from apps.inventory.models import Barcode, GoodsReceipt, Product, ProductUnit, Supplier, SupplierBill, Unit
from apps.inventory.services import products, purchasing
from tests.conftest import add_member
from tests.test_features import code, make_shop
from tests.test_retail_procurement import books_ok
from tests.test_retail_products import API, balance, client_for, product, shop  # noqa: F401
from tests.test_retail_stock import level, second_branch

URL = API + "inventory/purchases"


def pack(p, factor=12, unit="carton", **kw):
    u = Unit.objects.filter(code=unit).first() or Unit.objects.exclude(id=p.base_unit_id).first()
    return ProductUnit.objects.create(product=p, unit=u, factor=D(factor), **kw)


def buy(c, branch, *lines, key=None, **kw):
    body = {"branch_id": branch.id, "supplier_name": "Acme", "lines": list(lines), **kw}
    return c.post(URL, body, format="json", HTTP_IDEMPOTENCY_KEY=key or str(uuid.uuid4()))


def switch(t, name, on):
    TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code=name), defaults={"enabled": on})


def test_cartons_become_pieces_and_the_bill_is_what_was_typed(shop):  # noqa: F811
    t, owner, branch = shop
    c, p = client_for(owner, t), product(owner)
    r = buy(c, branch, {"product_id": p.id, "unit_id": pack(p).id, "qty": "10", "unit_cost": "0.720"})
    assert r.status_code == 201, r.content
    line = GoodsReceipt.objects.get(id=r.json()["id"]).lines.get()
    assert (line.qty, line.unit_cost, line.line_total) == (D(120), D("0.06"), D("7.200"))
    assert level(p, branch).qty == 120 and level(p, branch).value == D("7.200")
    assert SupplierBill.objects.get().amount == D("7.200") and balance("AP_SUPPLIERS") == D("-7.200") and balance("GRNI") == 0
    books_ok(t)


def test_a_price_that_does_not_divide_loses_no_fils(shop):  # noqa: F811
    t, owner, branch = shop
    c, p = client_for(owner, t), product(owner)
    u = pack(p, 7)
    r = buy(c, branch, {"product_id": p.id, "unit_id": u.id, "qty": "3", "unit_cost": "1.000"}, {"product_id": p.id, "qty": "2", "unit_cost": "0.150"}, pay="transfer", reference="T1")
    assert r.status_code == 201, r.content
    assert level(p, branch).qty == 23 and level(p, branch).value == D("3.300") and r.json()["total"] == "3.300"
    assert balance("INVENTORY_RETAIL") == D("3.300") and balance("AP_SUPPLIERS") == 0
    books_ok(t)


def test_batches_and_pieces_with_numbers_are_counted_in_base_units(shop):  # noqa: F811
    t, owner, branch = shop
    switch(t, "batches", True)
    switch(t, "serials", True)
    c, b, s = client_for(owner, t), product(owner, track_batch=True), product(owner, name="Phone", track_serial=True)
    r = buy(c, branch, {"product_id": b.id, "unit_id": pack(b).id, "qty": "2", "unit_cost": "1", "batches": [{"number": "L1", "qty": "24"}]},
            {"product_id": s.id, "unit_id": pack(s, 2).id, "qty": "1", "unit_cost": "100", "serials": ["A1", "A2"]})
    assert r.status_code == 201, r.content
    assert level(b, branch).qty == 24 and level(s, branch).qty == 2
    assert buy(c, branch, {"product_id": s.id, "unit_id": s.units.get().id, "qty": "1", "unit_cost": "100", "serials": ["A3"]}).status_code == 422
    assert level(s, branch).qty == 2


@pytest.mark.parametrize("change", [{"for_purchase": False}, {"is_active": False}])
def test_a_packing_that_is_not_bought_is_refused(shop, change):  # noqa: F811
    t, owner, branch = shop
    c, p = client_for(owner, t), product(owner)
    assert code(buy(c, branch, {"product_id": p.id, "unit_id": pack(p, **change).id, "qty": "1", "unit_cost": "1"})) == "unit_unknown"
    assert level(p, branch) is None and not SupplierBill.objects.exists() and not Supplier.objects.filter(name="Acme").exists()


def test_the_packing_must_be_of_this_product_and_this_company(shop):  # noqa: F811
    from apps.tenancy.context import tenant_context
    t, owner, branch = shop
    c, p, q = client_for(owner, t), product(owner), product(owner, name="Tea")
    mine = pack(q)
    assert code(buy(c, branch, {"product_id": p.id, "unit_id": mine.id, "qty": "1", "unit_cost": "1"})) == "unit_unknown"
    assert buy(c, branch, {"product_id": q.id, "unit_id": mine.id, "qty": "1", "unit_cost": "1"}).status_code == 201
    other = make_shop(name="Other", email="o@other.test")
    with tenant_context(other.id):
        from apps.identity.models import User
        theirs = product(User.objects.get(email="o@other.test"), name="Theirs")
        unit = pack(theirs)
    assert code(buy(c, branch, {"product_id": p.id, "unit_id": unit.id, "qty": "1", "unit_cost": "1"})) == "unit_unknown"
    assert code(buy(c, branch, {"product_id": theirs.id, "unit_id": unit.id, "qty": "1", "unit_cost": "1"})) == "product_unknown"
    assert level(p, branch) is None


@pytest.mark.parametrize("qty,cost", [("-1", "1"), ("0", "1"), ("1", "-1"), ("999999999", "1"), ("0.5", "1"), ("0.001", "1")])
def test_bad_amounts(shop, qty, cost):  # noqa: F811
    t, owner, branch = shop
    c, p = client_for(owner, t), product(owner)
    r = buy(c, branch, {"product_id": p.id, "unit_id": pack(p, 5).id, "qty": qty, "unit_cost": cost})
    assert r.status_code in (400, 422), r.content
    assert level(p, branch) is None and balance("INVENTORY_RETAIL") == 0


def test_sent_twice_is_received_once(shop):  # noqa: F811
    t, owner, branch = shop
    c, p = client_for(owner, t), product(owner)
    line, key = {"product_id": p.id, "unit_id": pack(p).id, "qty": "1", "unit_cost": "1.2"}, str(uuid.uuid4())
    a, b = buy(c, branch, line, key=key), buy(c, branch, line, key=key)
    assert a.status_code == b.status_code == 201 and a.json()["id"] == b.json()["id"]
    assert level(p, branch).qty == 12 and SupplierBill.objects.count() == 1


def test_who_may_receive(shop):  # noqa: F811
    from rest_framework.test import APIClient
    t, owner, branch = shop
    p, far = product(owner), second_branch(t)
    line = {"product_id": p.id, "unit_id": pack(p).id, "qty": "1", "unit_cost": "1"}
    other = add_member(t, "books@shop.test", "accountant", branch=branch)
    assert buy(client_for(other, t), branch, line).status_code == 403
    keeper = add_member(t, "store@shop.test", "inventory_officer", branch=branch)
    assert buy(client_for(keeper, t), far, line).status_code in (403, 404)
    assert level(p, branch) is None and level(p, far) is None
    assert buy(client_for(keeper, t), branch, line).status_code == 201
    assert APIClient().post(URL, {"branch_id": branch.id, "lines": [line]}, format="json", HTTP_X_TENANT=t.slug).status_code in (401, 403)


def test_a_new_product_keeps_the_code_that_was_scanned(shop):  # noqa: F811
    t, owner, branch = shop
    c = client_for(owner, t)
    new = {"name_ar": "بسكويت", "sale_price": "0.100", "barcode": "6291041500213"}
    assert buy(c, branch, {"new_product": new, "qty": "5", "unit_cost": "0.060"}).status_code == 201
    p = Product.objects.get(name_ar="بسكويت")
    assert Barcode.objects.get().product == p and p.sale_price == D("0.100") and level(p, branch).qty == 5
    hit = c.get(API + f"retail/scan?branch_id={branch.id}&code=6291041500213").json()
    assert hit["product"]["id"] == p.id
    # the code is taken, or the name is: nothing is received and nothing is linked quietly
    assert code(buy(c, branch, {"new_product": {**new, "name_ar": "شاي"}, "qty": "5", "unit_cost": "1"})) == "barcode_exists"
    assert code(buy(c, branch, {"new_product": {**new, "barcode": "5000000000001"}, "qty": "5", "unit_cost": "1"})) == "name_exists"
    assert not Product.objects.filter(name_ar="شاي").exists() and level(p, branch).qty == 5 and Barcode.objects.count() == 1


def test_a_code_needs_the_barcode_feature_and_a_plain_name_does_not(shop):  # noqa: F811
    t, owner, branch = shop
    switch(t, "barcode", False)
    c = client_for(owner, t)
    assert code(buy(c, branch, {"new_product": {"name_ar": "شاي", "barcode": "6291041500213"}, "qty": "1", "unit_cost": "1"})) == "feature_disabled"
    assert buy(c, branch, {"new_product": {"name_ar": "شاي"}, "qty": "1", "unit_cost": "1"}).status_code == 201
    assert buy(c, branch, {"new_product": {"name_ar": "شاي"}, "qty": "1", "unit_cost": "1"}).status_code == 201      # by name, as before
    assert level(Product.objects.get(name_ar="شاي"), branch).qty == 2


def test_an_order_refuses_a_packing_switched_off(shop):  # noqa: F811
    from apps.core.errors import DomainError
    from apps.inventory.services import procurement
    t, owner, branch = shop
    p = product(owner)
    u = pack(p, for_purchase=False)
    with pytest.raises(DomainError) as e:
        procurement._price([{"product_id": p.id, "unit_id": u.id, "qty": "1", "unit_cost": "1"}], 0)
    assert e.value.code == "unit_unknown"
    assert products.bought_in(p, None, D(3)) == ("", D(1), D(3)) and purchasing.PurchaseLineIn(qty=D(1), unit_cost=D(1)).unit_id is None
