"""The code of a product: its supplier's number, then a serial of that supplier's own."""
import importlib
from decimal import Decimal as D

import pytest
from django.apps import apps as registry

from apps.core.errors import DomainError
from apps.features.models import Feature, TenantFeature
from apps.inventory.models import Product, Supplier
from apps.inventory.services import products, purchasing
from tests.test_features import code
from tests.test_retail_products import API, do_import, product, shop  # noqa: F401
from tests.test_retail_products import client_for


def post(c, path, body, verb="post"):
    return getattr(c, verb)(API + path, body, format="json")


def test_number_then_a_serial_of_the_suppliers_own(shop):  # noqa: F811
    t, owner, branch = shop
    c = client_for(owner, t)
    nour = post(c, "inventory/suppliers", {"name": "Nour", "code": "3003"}).json()
    other = post(c, "inventory/suppliers", {"name": "Other"}).json()
    assert nour["code"] == "3003" and other["code"] == "3001"                     # left empty: the first free number
    make = lambda name, sup, **kw: post(c, "retail/products", {"name_ar": name, "sale_price": "1.000", "default_supplier": sup, **kw}).json()["sku"]      # noqa: E731
    assert [make("a", nour["id"]), make("b", other["id"]), make("c", nour["id"])] == ["30030001", "30010001", "30030002"]
    assert make("d", nour["id"], sku="MINE") == "MINE" and make("e", nour["id"]) == "30030003"          # a code typed by hand is kept
    assert make("f", None).startswith("P")
    sup = Supplier.objects.get(code="3003")
    product(owner, name="last", sku="30039999")
    assert products.next_sku(sup) == "300310000"
    assert Product.objects.get(sku="30030001").default_supplier_id == nour["id"]


def test_the_rules_of_the_number(shop):  # noqa: F811
    t, owner, branch = shop
    c = client_for(owner, t)
    a = post(c, "inventory/suppliers", {"name": "A", "code": "3003"}).json()
    for bad in ("0300", "12a", "1", "1234567"):
        assert post(c, "inventory/suppliers", {"name": "B", "code": bad}).status_code in (400, 422)
    assert code(post(c, "inventory/suppliers", {"name": "B", "code": "3003"})) == "supplier_code_exists"
    assert post(c, f"inventory/suppliers/{a['id']}", {"code": "3005", "phone": "1"}, "patch").json()["code"] == "3005"
    product(owner, name="x", default_supplier=Supplier.objects.get(id=a["id"]))
    assert code(post(c, f"inventory/suppliers/{a['id']}", {"code": "3006"}, "patch")) == "supplier_code_used"
    assert post(c, f"inventory/suppliers/{a['id']}", {"name": "AA", "code": "3005"}, "patch").json()["name"] == "AA"


def test_quick_purchase_and_import_use_it_too(shop):  # noqa: F811
    t, owner, branch = shop
    purchasing.purchase(branch=branch, user=owner, supplier_name="Nour",
                        lines=[purchasing.PurchaseLineIn(product_id=None, qty=D(1), unit_cost=D(1), new_product={"name_ar": n}) for n in ("a", "b")])
    p = Product.objects.get(name_ar="b")
    assert p.sku == "30010002" and p.default_supplier.name == "Nour"
    do_import(client_for(owner, t), "suppliers", [["name", "code"], ["Hala", "4004"], ["Copy", "4004"]])
    assert Supplier.objects.get(name="Hala").code == "4004" and not Supplier.objects.filter(name="Copy").exists()
    do_import(client_for(owner, t), "products", [["name", "supplier", "sale price"], ["i1", "Hala", "1"], ["i2", "Nour", "1"], ["i3", "Hala", "1"], ["i4", "", "1"]])
    got = dict(Product.objects.filter(name_ar__startswith="i").values_list("name_ar", "sku"))
    assert (got["i1"], got["i2"], got["i3"]) == ("40040001", "30010003", "40040002") and got["i4"].startswith("P")


def test_a_company_without_the_catalogue_keeps_its_codes(shop):  # noqa: F811
    t, owner, branch = shop
    TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code="product_catalogue"), defaults={"enabled": False})
    purchasing.purchase(branch=branch, user=owner, supplier_name="Nour", lines=[purchasing.PurchaseLineIn(product_id=None, qty=D(1), unit_cost=D(1), new_product={"name_ar": "a"})])
    p = Product.objects.get(name_ar="a")
    assert p.sku == "P0001" and p.default_supplier is None


def test_suppliers_already_there_are_numbered(shop):  # noqa: F811
    t, owner, branch = shop
    ids = [Supplier.objects.create(name=n).id for n in "abc"]
    Supplier.objects.update(code="")
    importlib.import_module("apps.inventory.migrations.0020_supplier_code").number(registry, None)
    assert [Supplier.objects.get(id=i).code for i in ids] == ["3001", "3002", "3003"]
    s = Supplier(name="z")
    with pytest.raises(DomainError):
        products.set_supplier_code(s, "3002")
