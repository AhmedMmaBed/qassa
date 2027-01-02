"""The shop's choices for buying and stock: nothing changes until somebody chooses, and only the owner's side may."""
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.db import IntegrityError, transaction

from apps.audit.models import AuditLog
from apps.core.dates import business_date
from apps.identity.models import User
from apps.inventory.models import Batch, BatchLevel, BuyingSettings, StockLevel, SupplierBill, Unit, Warehouse
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch
from tests.conftest import add_member
from tests.test_features import code, make_shop
from tests.test_receive_by_carton import buy, switch
from tests.test_retail_products import API, client_for, product, shop  # noqa: F401
from tests.test_retail_stock import second_branch

URL, HOUSES = API + "stock/settings", API + "stock/warehouses"
DEFAULTS = {"costing": "average", "pay_first": "later", "ref_required": False, "expiry_days": 30, "count_blind": True, "base_unit": None, "reorder_level": None, "invoice_approval": False, "cash_limit": None, "cash_day_limit": None}


def test_defaults_are_what_the_system_did_and_reading_saves_nothing(shop):  # noqa: F811
    t, owner, _ = shop
    assert client_for(owner, t).get(URL).json() == DEFAULTS and not BuyingSettings.objects.exists()


def test_the_owner_changes_what_was_sent_and_it_is_on_record(shop):  # noqa: F811
    t, owner, _ = shop
    c, kg = client_for(owner, t), Unit.objects.get(code="kg")
    r = c.patch(URL, {"pay_first": "cash", "base_unit": kg.id, "reorder_level": "5"}, format="json")
    assert r.status_code == 200, r.content
    assert c.get(URL).json() == {**DEFAULTS, "pay_first": "cash", "base_unit": kg.id, "reorder_level": "5.000"}
    assert c.patch(URL, {"expiry_days": 60}, format="json").json()["pay_first"] == "cash" and BuyingSettings.objects.count() == 1
    assert AuditLog.objects.filter(action="inventory.buying_settings").order_by("id").last().data == {"expiry_days": [30, 60]}


@pytest.mark.parametrize("bad", [{"expiry_days": 0}, {"expiry_days": 366}, {"expiry_days": -1}, {"reorder_level": "-1"}, {"pay_first": "gift"}, {"base_unit": 999999}])
def test_bad_values(shop, bad):  # noqa: F811
    t, owner, _ = shop
    assert client_for(owner, t).patch(URL, bad, format="json").status_code == 400
    assert not BuyingSettings.objects.exists()


def test_who_may(shop):  # noqa: F811
    from rest_framework.test import APIClient
    t, owner, branch = shop
    keeper = client_for(add_member(t, "store@shop.test", "inventory_officer", branch=branch), t)
    assert keeper.get(URL).status_code == 200 and keeper.patch(URL, {"ref_required": True}, format="json").status_code == 403
    books = client_for(add_member(t, "care@shop.test", "service_provider", branch=branch), t)
    assert books.get(URL).status_code == 403
    switch(t, "product_catalogue", False)
    assert client_for(owner, t).get(URL).status_code == 403
    assert APIClient().get(URL, HTTP_X_TENANT=t.slug).status_code in (401, 403)


def test_each_company_has_its_own(shop):  # noqa: F811
    t, owner, _ = shop
    c = client_for(owner, t)
    c.patch(URL, {"expiry_days": 60}, format="json")
    other = make_shop(name="Other", email="o@other.test")
    with tenant_context(other.id):
        boss, theirs = User.objects.get(email="o@other.test"), Unit.objects.get(code="kg")
        o = client_for(boss, other)
        assert o.get(URL).json() == DEFAULTS
        assert o.patch(URL, {"base_unit": theirs.id, "expiry_days": 7}, format="json").status_code == 200      # theirs works for them
    assert c.patch(URL, {"base_unit": theirs.id}, format="json").status_code == 400
    assert c.get(URL).json()["expiry_days"] == 60
    with pytest.raises(IntegrityError), transaction.atomic():
        BuyingSettings.objects.update(base_unit_id=theirs.id)


def test_a_unit_switched_off_is_not_a_start(shop):  # noqa: F811
    t, owner, _ = shop
    Unit.objects.filter(code="kg").update(is_active=False)
    assert client_for(owner, t).patch(URL, {"base_unit": Unit.objects.get(code="kg").id}, format="json").status_code == 400


def test_the_invoice_number_is_asked_for_only_when_chosen(shop):  # noqa: F811
    t, owner, branch = shop
    c, p = client_for(owner, t), product(owner)
    line = {"product_id": p.id, "qty": "1", "unit_cost": "1"}
    assert buy(c, branch, line).status_code == 201
    c.patch(URL, {"ref_required": True}, format="json")
    assert code(buy(c, branch, line, supplier_ref="  ")) == "bill_ref_required"
    assert SupplierBill.objects.count() == 1 and StockLevel.objects.get(product=p).qty == 1
    assert buy(c, branch, line, supplier_ref="A-7").status_code == 201


def test_near_expiry_follows_the_choice_unless_the_screen_asks(shop):  # noqa: F811
    t, owner, branch = shop
    for f in ("batches", "expiry"):
        switch(t, f, True)
    c, p = client_for(owner, t), product(owner)
    lvl = StockLevel.objects.create(branch=branch, product=p, qty=D(3))
    b = Batch.objects.create(product=p, number="L1", expires_on=business_date() + timedelta(days=45))
    BatchLevel.objects.create(level=lvl, batch=b, qty=D(3))
    near = lambda q="": len(c.get(API + f"stock/batches?branch_id={branch.id}&show=near{q}").json()["results"])     # noqa: E731
    a = c.get(API + "stock/alerts").json()
    assert (a["near"], a["near_days"], near()) == (0, 30, 0)
    c.patch(URL, {"expiry_days": 60}, format="json")
    a = c.get(API + "stock/alerts").json()
    assert (a["near"], a["near_days"], near()) == (1, 60, 1)
    assert near("&days=30") == 0 and c.get(API + "stock/alerts?days=30").json()["near"] == 0


def test_one_receiving_place_in_a_branch(shop):  # noqa: F811
    t, owner, branch = shop
    switch(t, "warehouses", True)
    c, far = client_for(owner, t), second_branch(t)
    new = lambda name, b=branch, **kw: c.post(HOUSES, {"branch_id": b.id, "name": name, **kw}, format="json")     # noqa: E731
    a = new("A", receives=True).json()
    assert a["receives"] is True and new("Far", far, receives=True).status_code == 201
    b = new("B").json()
    assert b["receives"] is False
    on = lambda: sorted(Warehouse.objects.filter(receives=True).values_list("name", flat=True))     # noqa: E731
    assert c.patch(f"{HOUSES}/{b['id']}", {"receives": True}, format="json").json()["receives"] is True and on() == ["B", "Far"]
    assert c.patch(f"{HOUSES}/{b['id']}", {"name": "B2"}, format="json").status_code == 200 and on() == ["B2", "Far"]
    assert new("Broken", kind="damaged", receives=True).status_code == 400 and on() == ["B2", "Far"]
    assert c.patch(f"{HOUSES}/{b['id']}", {"is_active": False}, format="json").json()["receives"] is False and on() == ["Far"]
    keeper = client_for(add_member(t, "store@shop.test", "inventory_officer", branch=branch), t)
    assert keeper.patch(f"{HOUSES}/{a['id']}", {"receives": True}, format="json").status_code == 403 and on() == ["Far"]


def test_a_product_added_while_buying_starts_as_chosen(shop):  # noqa: F811
    from apps.inventory.models import Product
    t, owner, branch = shop
    c, kg = client_for(owner, t), Unit.objects.get(code="kg")
    new = lambda name: {"new_product": {"name_ar": name, "kind": "retail"}, "qty": "2", "unit_cost": "1"}     # noqa: E731
    assert buy(c, branch, new("قبل")).status_code == 201
    c.patch(URL, {"base_unit": kg.id, "reorder_level": "4"}, format="json")
    assert buy(c, branch, new("بعد")).status_code == 201
    Unit.objects.filter(id=kg.id).update(is_active=False)
    assert buy(c, branch, new("أخير")).status_code == 201
    assert list(Product.objects.filter(name_ar__in=["قبل", "بعد", "أخير"]).order_by("id").values_list("base_unit_id", "reorder_level")) == [(None, None), (kg.id, D(4)), (None, D(4))]


def test_who_manages_one_branch_does_not_change_the_company(shop):  # noqa: F811
    t, owner, _ = shop
    branch = Branch.objects.filter(tenant_id=t.id).first()
    one = client_for(add_member(t, "one@baqala.test", "operations_manager", branch), t)
    assert one.get(URL).status_code == 200
    assert code(one.patch(URL, {"expiry_days": 60}, format="json")) == "buying_settings_company" and not BuyingSettings.objects.exists()
    every = client_for(add_member(t, "every@baqala.test", "operations_manager"), t)
    assert every.patch(URL, {"expiry_days": 60}, format="json").status_code == 200
