"""Phase 2: catalogue, variants, barcodes, units, fractional quantities, the pricing engine and the import center."""
import io
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection, transaction

from apps.accounting.models import JournalLine
from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.customers.models import Customer, CustomerGroup
from apps.identity.models import User
from apps.inventory.models import (Barcode, Brand, PriceChange, PriceList, PriceListItem, Product, ProductCategory, ProductUnit, ScaleFormat, StockLevel,
                                   StockMove, Unit)
from apps.inventory.services import barcodes, products, stock
from apps.inventory.services.pricing import Pricer
from apps.pos.models import InvoiceLine
from apps.pos.services import sales
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Membership
from tests.conftest import add_member
from tests.conftest import client_for as _client_for
from tests.test_features import closure, code, make_shop

API = "/api/v1/"


def client_for(user, tenant):
    """A request clears the company context when it ends; put back the one the test was using."""
    from apps.tenancy.context import get_tenant_id, set_context
    c = _client_for(user, tenant)
    for verb in ("get", "post", "patch", "delete"):
        def call(*a, _fn=getattr(c, verb), **kw):
            before = get_tenant_id()
            try:
                return _fn(*a, **kw)
            finally:
                set_context(before)
        setattr(c, verb, call)
    return c


@pytest.fixture
def shop(db):
    t = make_shop()
    owner = User.objects.get(email="owner@shop.test")
    with tenant_context(t.id):
        yield t, owner, Branch.objects.get()


def product(owner, name="Milk", price="0.500", unit="pc", qty=0, cost="0.300", branch=None, **kw):
    p = products.save(None, {"name_ar": name, "sale_price": D(price) if price else None, "base_unit": Unit.objects.get(code=unit), **kw}, user=owner)
    if qty:
        stock.receive(branch_id=branch.id, product_id=p.id, qty=D(qty), unit_cost=D(cost))
    return p


def sell(t, owner, branch, lines, pay=None, **kw):
    m = Membership.objects.get(user=owner, tenant=t)
    if sales.open_session_for(branch.id) is None:
        sales.open_session(branch, "0", owner)
    data = sales.CheckoutIn(branch=branch, lines=[sales.LineIn(**x) for x in lines], **kw)
    total = D(sales.quote(data)["total"])
    data = sales.CheckoutIn(branch=branch, lines=[sales.LineIn(**x) for x in lines], payments=[sales.PaymentIn("cash", pay if pay is not None else total)], **kw)
    return sales.checkout(data, user=owner, membership=m)


def balance(role):
    from apps.accounting.models import AccountRoleMapping
    acc = AccountRoleMapping.objects.filter(role=role).values_list("account_id", flat=True).first()
    rows = JournalLine.objects.filter(account_id=acc)
    return sum((r.debit - r.credit for r in rows), D("0"))


# ---------- setup ----------
def test_new_shop_gets_its_sections_and_units(shop):
    assert {"pc", "carton", "kg"} <= set(Unit.objects.values_list("code", flat=True))
    assert ProductCategory.objects.filter(name_ar="مشروبات").exists()
    assert Product.objects.count() == 0            # setup only, never sample products


def test_salon_is_refused_and_unchanged(company_a):
    t, _, _ = company_a
    c = client_for(User.objects.get(email="owner@mykids.test"), t)
    for path in ("retail/products", "retail/units", "retail/price-lists", "retail/scan?code=1&branch_id=1", "imports", "retail/customer-groups"):
        r = c.get(API + path)
        assert r.status_code == 403 and code(r) == "feature_disabled", path
    r = c.post(API + "inventory/products", {"sku": "S1", "name_ar": "شامبو", "sale_price": "2.000"}, format="json")
    assert r.status_code == 201 and set(r.json()) >= {"id", "sku", "name_ar", "unit", "sale_price", "stock"}


# ---------- products ----------
def test_product_through_the_api(shop):
    t, owner, _ = shop
    c = client_for(owner, t)
    pc, carton = Unit.objects.get(code="pc"), Unit.objects.get(code="carton")
    cat = ProductCategory.objects.first()
    r = c.post(API + "retail/products", {"name_ar": "عصير", "sale_price": "0.250", "category": cat.id, "base_unit": pc.id,
                                         "units": [{"unit": carton.id, "factor": "24", "price": "5.500"}],
                                         "barcodes": [{"code": "0012345678905"}, {"code": "", "unit_id": carton.id}]}, format="json")
    assert r.status_code == 201, r.json()
    p = r.json()
    assert p["sku"] == "P0001" and p["units"][0]["factor"] == "24" and p["category_name"] == cat.name_ar
    first, made = p["barcodes"]
    assert first["code"] == "0012345678905" and first["is_primary"]           # leading zeros stay
    assert made["kind"] == "internal" and barcodes.valid_gs1(made["code"]) and made["product_unit"] == p["units"][0]["id"]
    # one meaning per code
    r = c.post(API + "retail/products", {"name_ar": "غيره", "sale_price": "1", "base_unit": pc.id, "barcodes": [{"code": "0012345678905"}]}, format="json")
    assert r.status_code == 422 and code(r) == "barcode_exists" and Product.objects.count() == 1
    assert c.get(API + "retail/products?q=001234").json()["count"] == 1
    # editing keeps the rest, logs the price
    r = c.patch(API + f"retail/products/{p['id']}", {"sale_price": "0.300"}, format="json")
    assert r.status_code == 200 and len(r.json()["barcodes"]) == 2
    h = c.get(API + f"retail/products/{p['id']}/prices").json()
    assert (h[0]["field"], h[0]["old"], h[0]["new"]) == ("sale_price", "0.250", "0.300")


def test_price_history_cannot_be_edited(shop):
    _, owner, _ = shop
    product(owner)
    with pytest.raises(Exception), transaction.atomic():
        PriceChange.objects.update(new="9")


def test_permissions(shop):
    t, owner, branch = shop
    p = product(owner, qty=5, branch=branch)
    cashier = client_for(add_member(t, "cash@shop.test", "cashier", branch), t)
    stockman = client_for(add_member(t, "stock@shop.test", "inventory_officer", branch), t)
    assert cashier.get(API + "retail/products").status_code == 200
    assert "avg_cost" not in cashier.get(API + "retail/products").json()["results"][0]
    assert cashier.patch(API + f"retail/products/{p.id}", {"name_ar": "x"}, format="json").status_code == 403
    assert stockman.patch(API + f"retail/products/{p.id}", {"name_ar": "x"}, format="json").status_code == 200
    assert stockman.patch(API + f"retail/products/{p.id}", {"sale_price": "0.100"}, format="json").status_code == 403
    assert stockman.post(API + "retail/price-lists", {"name": "x"}, format="json").status_code == 403


def test_other_company_is_invisible(shop):
    t, owner, _ = shop
    p = product(owner, barcodes=[{"code": "ABC-1"}])
    cat = ProductCategory.objects.first()
    with tenant_context(None):
        other = make_shop("two@shop.test", name="Two", branches=[__import__("apps.platform.services.onboarding", fromlist=["BranchSpec"]).BranchSpec("ب", "B2", "retail")])
    u2 = User.objects.get(email="two@shop.test")
    c = client_for(u2, other)
    assert c.get(API + f"retail/products/{p.id}").status_code == 404
    with tenant_context(other.id):
        unit = Unit.objects.get(code="pc")
        b2 = Branch.objects.get()
    r = c.post(API + "retail/products", {"name_ar": "x", "base_unit": unit.id, "category": cat.id}, format="json")
    assert r.status_code == 400                                   # a foreign category does not exist
    assert code(c.get(API + f"retail/scan?code=ABC-1&branch_id={b2.id}")) == "barcode_unknown"
    r = c.post(API + "retail/products", {"name_ar": "x", "base_unit": unit.id, "barcodes": [{"code": "ABC-1"}]}, format="json")
    assert r.status_code == 201                                   # the same code may live in two companies
    with pytest.raises(IntegrityError), transaction.atomic():     # and the database itself refuses a crossed reference
        Product.unscoped.filter(id=r.json()["id"]).update(category_id=cat.id)
        connection.check_constraints()


def test_product_limit(db):
    t = make_shop(limits={"products": 2})
    owner = User.objects.get(email="owner@shop.test")
    c = client_for(owner, t)
    with tenant_context(t.id):
        product(owner, "a")
        b = product(owner, "b")
        for path, body in (("retail/products", {"name_ar": "c"}), ("inventory/products", {"sku": "c", "name_ar": "c"})):
            r = c.post(API + path, body, format="json")
            assert code(r) == "plan_limit_products", path
        Product.objects.filter(id=b.id).update(is_active=False)
        product(owner, "c")
        assert code(c.patch(API + f"inventory/products/{b.id}", {"is_active": True}, format="json")) == "plan_limit_products"


def test_variants(shop):
    t, owner, _ = shop
    from apps.features.services import manage
    p = product(owner, "قميص", "7.000", type="variable")
    c = client_for(owner, t)
    body = {"axes": {"size": ["S", "M"], "color": ["أحمر", "أزرق"]}, "with_barcodes": True}
    assert code(c.post(API + f"retail/products/{p.id}/variants", body, format="json")) == "feature_disabled"      # not a grocery's default
    manage.set_tenant_feature(t, "variants", enabled=True, actor=owner)
    r = c.post(API + f"retail/products/{p.id}/variants", body, format="json")
    assert r.status_code == 201 and r.json()["created"] == 4
    v = r.json()["variants"]
    assert len({x["sku"] for x in v}) == 4 and len({x["barcodes"][0]["code"] for x in v}) == 4
    r = c.post(API + f"retail/products/{p.id}/variants", {"axes": {"size": ["S", "M", "L"], "color": ["أحمر", "أزرق"]}}, format="json")
    assert r.json()["created"] == 2 and Product.objects.filter(parent=p).count() == 6      # only the new ones
    assert c.get(API + "retail/products?models=true").json()["count"] == 1
    r = c.post(API + f"retail/products/{p.id}/variants", {"axes": {"a": [str(i) for i in range(20)], "b": [str(i) for i in range(20)]}}, format="json")
    assert code(r) == "variant_too_many"


# ---------- barcodes ----------
def test_barcode_rules():
    assert barcodes.clean("6281007000017"[:12] + barcodes.check_digit("628100700001"))[1] == "ean13"
    assert barcodes.clean("036000291452") == ("036000291452", "upca")
    assert barcodes.clean("96385074")[1] == "ean8"
    assert barcodes.clean("ABC-123")[1] == "code128"
    for bad, kind in (("036000291453", "upca"), ("abc", "code39"), ("", None), ("123", "ean13")):
        with pytest.raises(DomainError):
            barcodes.clean(bad, kind)


def test_scan(shop):
    t, owner, branch = shop
    carton = Unit.objects.get(code="carton")
    p = product(owner, qty=48, branch=branch, units=[{"unit": carton, "factor": D("24"), "price": D("11.000")}],
                barcodes=[{"code": "036000291452"}, {"code": "CARTON-1", "unit_id": carton.id}])
    c = client_for(owner, t)
    scan = lambda x: c.get(API + "retail/scan", {"code": x, "branch_id": branch.id}).json()      # noqa: E731
    assert scan("036000291452")["price"] == "0.500"
    assert scan("0036000291452")["product"]["id"] == p.id           # the same UPC read as EAN-13
    r = scan("CARTON-1")
    assert r["price"] == "11.000" and r["unit_id"] == p.units.get().id and r["rule"]["rule"] == "unit_price"
    assert scan(p.sku)["product"]["id"] == p.id
    # scale labels
    ScaleFormat.objects.create(prefix="20", item_digits=5, holds="weight", value_digits=5, value_decimals=3)
    ScaleFormat.objects.create(prefix="21", item_digits=5, holds="price", value_digits=5, value_decimals=3)
    cheese = product(owner, "جبن", "3.330", unit="kg", type="weighted", plu="42", qty=10, branch=branch)
    w, pr = "200004201250", "210004201000"
    r = scan(w + barcodes.check_digit(w))
    assert r["product"]["id"] == cheese.id and r["qty"] == "1.25"
    label = pr + barcodes.check_digit(pr)
    assert scan(label)["label_price"] == "1.000"
    inv = sell(t, owner, branch, [{"product_id": cheese.id, "barcode": label}])
    ln = inv.lines.get()
    assert inv.total == D("1.000") and ln.qty == D("0.301") and ln.discount == D("0.002")     # charged exactly what the label says


# ---------- quantities ----------
def test_weight_carton_return_and_ledger(shop):
    t, owner, branch = shop
    carton = Unit.objects.get(code="carton")
    rice = product(owner, "رز", "1.250", unit="kg", type="weighted", qty="10", cost="0.777777", branch=branch)
    water = product(owner, "مياه", "0.100", qty=100, cost="0.060", branch=branch, units=[{"unit": carton, "factor": D("24"), "price": D("2.000")}])
    pu = water.units.get()
    inv = sell(t, owner, branch, [{"product_id": rice.id, "qty": "0.335"}, {"product_id": water.id, "unit_id": pu.id, "qty": 2}])
    r, w = inv.lines.order_by("id")
    assert (r.line_total, w.line_total, w.unit_factor, w.unit_name) == (D("0.419"), D("4.000"), D("24"), "كرتون")   # 0.41875 rounds up
    lv = lambda p: StockLevel.objects.get(branch=branch, product=p).qty        # noqa: E731
    assert lv(rice) == D("9.665") and lv(water) == D("52")
    assert balance("COGS_PRODUCTS") == D("3.141")                              # 0.335 x 0.777777 + 48 x 0.060
    assert balance("COGS_PRODUCTS") == -sum(m.value for m in StockMove.objects.filter(kind="sale"))
    # give back one carton
    sales.credit_note(inv, lines=[(w.id, "2.000", 1)], reason="broken", refund=sales.PaymentIn("cash", D("2.000")), user=owner)
    assert lv(water) == D("76") and balance("COGS_PRODUCTS") == D("1.701")
    with pytest.raises(DomainError) as e:
        sales.credit_note(inv, lines=[(w.id, "1.000", 2)], reason="x", refund=None, user=owner)
    assert e.value.code == "restock_invalid"
    # what the till reads
    out = client_for(owner, t).get(API + f"pos/invoices/{inv.id}").json()["lines"]
    assert out[0]["qty"] == 0.335 and out[0]["quantity"] == "0.335" and out[1]["qty"] == 2 and isinstance(out[1]["qty"], int)


@pytest.mark.parametrize("qty,ok", [("1", True), ("0.5", False), ("0", False), ("-1", False), ("51", True), ("100000", False)])
def test_pieces_are_whole(shop, qty, ok):
    t, owner, branch = shop
    p = product(owner, qty=1000, branch=branch)
    if ok:
        assert sell(t, owner, branch, [{"product_id": p.id, "qty": qty}]).total == D(qty) * D("0.500")
    else:
        with pytest.raises(DomainError) as e:
            sell(t, owner, branch, [{"product_id": p.id, "qty": qty}])
        assert e.value.code == "qty_invalid"


def test_database_checks_the_line(shop):
    t, owner, branch = shop
    p = product(owner, qty=10, branch=branch)
    inv = sell(t, owner, branch, [{"product_id": p.id}])
    with pytest.raises(IntegrityError), transaction.atomic():
        InvoiceLine.objects.create(invoice=inv, kind="product", product=p, name_ar="x", qty=D("1.5"), unit_price=D("0.333"), discount=D("0"), line_total=D("0.499"))


def test_bundle_moves_its_components(shop):
    t, owner, branch = shop
    a, b = product(owner, "شامبو", qty=10, cost="1", branch=branch), product(owner, "بلسم", qty=10, cost="2", branch=branch)
    pack = product(owner, "طقم", "9.000", type="bundle", components=[{"component": a, "qty": D("2")}, {"component": b, "qty": D("1")}])
    inv = sell(t, owner, branch, [{"product_id": pack.id, "qty": 2}])
    ln = inv.lines.get()
    lv = lambda p: StockLevel.objects.get(branch=branch, product=p).qty        # noqa: E731
    assert (lv(a), lv(b), ln.unit_cost) == (D("6"), D("8"), D("4")) and balance("COGS_PRODUCTS") == D("8")
    pack.components.all().delete()                                             # the sale remembers what it took
    sales.credit_note(inv, lines=[(ln.id, "9.000", 1)], reason="x", refund=None, user=owner)
    assert (lv(a), lv(b)) == (D("8"), D("9")) and balance("COGS_PRODUCTS") == D("4")
    with pytest.raises(DomainError):
        products.save(None, {"name_ar": "فاضي", "type": "bundle"}, user=owner)


def test_uncounted_product_sells_without_stock(shop):
    t, owner, branch = shop
    p = product(owner, "كيس", "0.050", type="nonstock")
    inv = sell(t, owner, branch, [{"product_id": p.id, "qty": 3}])
    assert inv.total == D("0.150") and not StockMove.objects.exists()
    sales.credit_note(inv, lines=[(inv.lines.get().id, "0.050", 1)], reason="x", refund=None, user=owner)
    assert not StockMove.objects.exists()


# ---------- pricing ----------
def test_price_rules_order(shop):
    t, owner, branch = shop
    vip, trade = CustomerGroup.objects.create(name_ar="VIP"), CustomerGroup.objects.create(name_ar="تجار", wholesale=True)
    cust = lambda g, n: Customer.objects.create(full_name="c", phone=f"9655555{n}", group=g)         # noqa: E731
    v, w = cust(vip, "0001"), cust(trade, "0002")
    drinks = ProductCategory.objects.first()
    p = product(owner, price="1.000", category=drinks, wholesale_price=D("0.800"), min_price=D("0.700"), qty=100, cost="0.500", branch=branch)
    price = lambda c=None, q="1", on=None: Pricer(branch, c, on).price(p, D(q))                         # noqa: E731
    assert price().rule == {"rule": "product_price"} and price(v).amount == D("1.000")
    from apps.features.services import manage
    assert price(w).amount == D("1.000")                                       # wholesale pricing is not on yet
    manage.set_tenant_feature(t, "wholesale_pricing", enabled=True, actor=owner)
    assert price(w).amount == D("0.800") and price(w).rule["rule"] == "wholesale"
    add = lambda name, items, **kw: [PriceListItem.objects.create(price_list=pl, **i) for pl in [PriceList.objects.create(name=name, **kw)] for i in items]   # noqa: E731
    add("كل الناس", [{"category": drinks, "method": "percent", "value": "10"}, {"product": p, "min_qty": "12", "value": "0.850"}])
    assert price().amount == D("0.900") and price(q="12").amount == D("0.850")
    add("VIP", [{"method": "percent", "value": "50"}], customer_group=vip)
    assert price(v).amount == D("0.700") and price(v).rule["raised_to_minimum"]        # the group's list wins; never under the minimum
    today = business_date()
    add("رمضان", [{"product": p, "value": "0.777"}], priority=50, valid_from=today + timedelta(days=3), valid_to=today + timedelta(days=4))
    assert price().amount == D("0.900") and price(on=today + timedelta(days=4)).amount == D("0.777") and price(on=today + timedelta(days=5)).amount == D("0.900")
    add("هامش", [{"product": p, "method": "margin", "value": "50"}], priority=60, branch=branch)
    assert price(v).amount == D("1.000") and price(v).rule["list"] == "هامش"            # cost 0.500 at 50% margin
    # the sale uses it, keeps the reason, and later changes never touch it
    inv = sell(t, owner, branch, [{"product_id": p.id}])
    PriceList.objects.all().delete()
    ln = InvoiceLine.objects.get(invoice=inv)
    assert ln.price_rule["list"] == "هامش" and ln.line_total == D("1.000")
    r = client_for(owner, t).get(API + "retail/prices/check", {"branch_id": branch.id, "product_id": p.id, "customer_id": w.id})
    assert r.json()["price"] == "0.800"


def test_minimum_price_and_discount_need_approval(shop):
    t, owner, branch = shop
    p = product(owner, price="1.000", min_price=D("0.900"), qty=10, branch=branch)
    u = add_member(t, "bm@shop.test", "cashier", branch)
    m = Membership.objects.get(user=u, tenant=t)
    m.role.discount_limit_percent = 50
    m.role.save()
    sales.open_session(branch, "0", owner)
    data = lambda d: sales.CheckoutIn(branch=branch, lines=[sales.LineIn(product_id=p.id, discount=D(d))], payments=[sales.PaymentIn("cash", D("1") - D(d))])   # noqa: E731
    if m.discount_limit_percent >= 20:
        with pytest.raises(DomainError) as e:
            sales.checkout(data("0.200"), user=u, membership=m)
        assert e.value.code == "price_below_minimum"
    inv = sales.checkout(data("0.200"), user=owner, membership=Membership.objects.get(user=owner, tenant=t))
    assert inv.discount_approved_by_id == owner.id


def test_price_list_api_and_bulk(shop):
    t, owner, _ = shop
    c = client_for(owner, t)
    a, b = product(owner, "a", "1.000"), product(owner, "b", "2.013")
    r = c.post(API + "retail/price-lists", {"name": "L", "items": [{"product": a.id, "value": "0.900"}, {"product": a.id, "value": "0.800"}]}, format="json")
    assert code(r) == "price_list_duplicate" and not PriceList.objects.exists()
    r = c.post(API + "retail/price-lists", {"name": "L", "items": [{"product": a.id, "value": "0.900"}]}, format="json")
    assert r.status_code == 201 and r.json()["item_count"] == 1
    assert c.post(API + "retail/price-lists", {"name": "M", "items": [{"value": "1"}]}, format="json").status_code == 400    # fixed for everything: no
    body = {"product_ids": [a.id, b.id], "mode": "percent", "value": "10"}
    r = c.post(API + "retail/prices/bulk", body, format="json").json()
    assert not r["applied"] and [x["new"] for x in r["changes"]] == ["1.100", "2.215"]
    a.refresh_from_db()
    assert a.sale_price == D("1.000")
    c.post(API + "retail/prices/bulk", {**body, "apply": True}, format="json")
    b.refresh_from_db()
    assert b.sale_price == D("2.215") and PriceChange.objects.filter(source="bulk").count() == 2


# ---------- offline ----------
def test_offline_receipt_with_a_fraction(shop):
    import uuid
    from django.utils import timezone
    from apps.pos.models import PosDevice
    from apps.pos.services import offline
    t, owner, branch = shop
    p = product(owner, "رز", "1.250", unit="kg", type="weighted", qty=5, branch=branch)
    sales.open_session(branch, "0", owner)
    dev = PosDevice.objects.create(branch=branch, name="till", secret="s" * 32, registered_by=owner)
    pay = {"uuid": str(uuid.uuid4()), "seq": 1, "created_at": timezone.now().isoformat(), "total": "0.419",
           "lines": [{"product_id": p.id, "qty": "0.335", "unit_price": "1.250"}], "payments": [{"method": "cash", "amount": "0.419"}]}
    item = {"payload": pay, "signature": offline.sign(dev.secret, pay)}
    m = Membership.objects.get(user=owner, tenant=t)
    s = offline.receive(dev, item, user=owner, membership=m)
    assert s.status == "synced", s.error
    assert offline.receive(dev, item, user=owner, membership=m).id == s.id
    assert StockLevel.objects.get(product=p).qty == D("4.665")


# ---------- imports ----------
def sheet(rows, name="p.csv"):
    import csv
    f = io.StringIO()
    csv.writer(f).writerows(rows)
    return SimpleUploadedFile(name, f.getvalue().encode("utf-8-sig"))


def do_import(c, kind, rows, commit=True, **opts):
    r = c.post(API + "imports", {"kind": kind, "file": sheet(rows)}, format="multipart")
    assert r.status_code == 201, r.json()
    pk = r.json()["id"]
    r = c.post(API + f"imports/{pk}/check", opts, format="json")
    if commit and r.status_code == 200:
        r = c.post(API + f"imports/{pk}/commit", {"skip_errors": True}, format="json")
    return r


def test_import_products(shop):
    t, owner, _ = shop
    c = client_for(owner, t)
    rows = [["الكود", "الاسم", "الباركود", "القسم", "الماركة", "سعر البيع", "الكرتون", "عدد الكرتون", "باركود الكرتون"],
            ["A1", "حليب", "0012345678905", "أغذية > ألبان", "المراعي", "0.450", "carton", "12", "CTN-A1"],
            ["A2", "لبن", "", "أغذية > ألبان", "المراعي", "٠٫٣٠٠", "", "", ""],
            ["A3", "غلط", "0012345678905", "", "", "1", "", "", ""],
            ["A4", "سعر غلط", "", "", "", "abc", "", "", ""],
            ["", "", "", "", "", "1", "", "", ""]]
    r = do_import(c, "products", rows, commit=False).json()
    assert r["status"] == "checked" and r["result"]["created"] == 2 and Product.objects.count() == 0 and not Brand.objects.exists()
    assert [(e["row"], e["code"]) for e in r["errors"]] == [(4, "duplicate_in_file"), (5, "number_invalid"), (6, "name_missing")]
    assert code(c.post(API + f"imports/{r['id']}/commit", {}, format="json")) == "import_has_errors"
    csv_ = c.get(API + f"imports/{r['id']}/errors")
    assert "duplicate_in_file" in csv_.content.decode()
    done = c.post(API + f"imports/{r['id']}/commit", {"skip_errors": True}, format="json").json()
    assert done["status"] == "done" and done["result"]["new_categories"] == 2 and done["sample"] == []
    a = Product.objects.get(sku="A1")
    assert a.category.parent.name_ar == "أغذية" and a.units.get().factor == 12 and Barcode.objects.get(code="CTN-A1").product_unit_id == a.units.get().id
    assert Product.objects.get(sku="A2").sale_price == D("0.300")
    assert code(c.post(API + f"imports/{r['id']}/commit", {}, format="json")) == "import_done"
    # the same file again: refused, and with updates it changes instead of adding
    assert code(do_import(c, "products", rows)) == "import_repeated"
    rows[1][5] = "0.500"
    r = do_import(c, "products", rows[:3], update_existing=True).json()
    a.refresh_from_db()
    assert (r["result"]["created"], r["result"]["updated"], a.sale_price) == (0, 2, D("0.500")) and a.units.get().factor == 12


def test_import_variants_and_mapping(shop):
    t, owner, _ = shop
    from apps.features.services import manage
    manage.set_tenant_feature(t, "variants", enabled=True, actor=owner)
    c = client_for(owner, t)
    rows = [["ref", "what", "m", "s", "c"], ["T-1", "تيشيرت أحمر S", "T", "S", "أحمر"], ["T-2", "تيشيرت أحمر M", "T", "M", "أحمر"]]
    assert code(do_import(c, "products", rows)) == "import_columns_missing"
    r = do_import(c, "products", rows, mapping={"sku": 0, "name_ar": 1, "model": 2, "size": 3, "color": 4}).json()
    assert r["result"]["created"] == 2
    assert Product.objects.get(sku="T").type == "variable" and Product.objects.get(sku="T-2").attributes == {"size": "M", "color": "أحمر"}


def test_import_opening_stock_posts_once(shop):
    t, owner, branch = shop
    c = client_for(owner, t)
    a, b = product(owner, "a"), product(owner, "b")
    rows = [["SKU", "الكمية", "التكلفة"], [a.sku, "10", "0.300"], [b.sku, "4", "1.5"]]
    assert code(do_import(c, "opening_stock", rows)) == "branch_required"
    bad = do_import(c, "opening_stock", [*rows, ["nope", "1", "1"]], branch_id=branch.id)
    assert code(bad) == "import_has_errors" and not StockMove.objects.exists()         # stock and money: all or nothing
    r = do_import(c, "opening_stock", rows, branch_id=branch.id).json()
    assert r["status"] == "done" and r["result"]["value"] == "9.000"
    assert balance("INVENTORY_RETAIL") == D("9.000") and balance("OPENING_BALANCE") == D("-9.000")
    r = do_import(c, "opening_stock", rows, commit=False, branch_id=branch.id, allow_repeat=True).json()
    assert {e["code"] for e in r["errors"]} == {"stock_already_moved"}


def test_import_people_prices_and_lists(shop):
    t, owner, _ = shop
    c = client_for(owner, t)
    p = product(owner, "a", "1.000", barcodes=[{"code": "X-1"}])
    CustomerGroup.objects.create(name_ar="VIP")
    assert do_import(c, "customers", [["الاسم", "الهاتف", "المجموعة"], ["سارة", "55551234", "VIP"], ["علي", "123", ""]]).json()["result"] | {} == {
        "created": 1, "updated": 0, "skipped": 0, "error_count": 1}
    assert Customer.objects.get().group.name_ar == "VIP" and Customer.objects.get().marketing_opt_in is False
    assert do_import(c, "suppliers", [["name"], ["شركة"], ["شركة"]]).json()["result"]["created"] == 1
    assert do_import(c, "prices", [["barcode", "price"], ["X-1", "1.250"]]).json()["result"]["updated"] == 1
    assert do_import(c, "brands", [["name"], ["نستله"]]).json()["result"]["created"] == 1
    assert do_import(c, "categories", [["path"], ["أ > ب"]]).json()["result"]["created"] == 1
    assert do_import(c, "units", [["code", "name"], ["roll", "رول"]]).json()["result"]["created"] == 1
    assert do_import(c, "barcodes", [["sku", "barcode"], [p.sku, "X-2"]]).json()["result"]["created"] == 1
    p.refresh_from_db()
    assert p.sale_price == D("1.250") and p.barcodes.count() == 2


def test_import_respects_limits_permissions_and_features(db):
    t = make_shop(codes=closure({"import_center", "retail_pos"}), limits={"products": 3})
    owner = User.objects.get(email="owner@shop.test")
    c = client_for(owner, t)
    r = do_import(c, "products", [["name"], *[[f"p{i}"] for i in range(5)]], commit=False).json()
    assert r["status"] == "failed" and r["result"]["error"] == "plan_limit_products"
    r = do_import(c, "products", [["name", "barcode"], ["x", "123"]], commit=False).json()
    assert r["errors"][0]["code"] == "feature_off"
    with tenant_context(t.id):
        cashier = client_for(add_member(t, "cash@shop.test", "cashier", Branch.objects.get()), t)
    assert cashier.post(API + "imports", {"kind": "products", "file": sheet([["name"], ["x"]])}, format="multipart").status_code == 403


def test_import_a_supermarket(shop):
    """The supermarket scenario, through the background path. QASSA_IMPORT_ROWS=20000 runs it at full size."""
    import os
    import time
    n = int(os.environ.get("QASSA_IMPORT_ROWS", "2000"))
    t, owner, branch = shop
    c = client_for(owner, t)
    rows = [["sku", "name", "barcode", "category", "price", "cost"]]
    for i in range(n):
        body = f"628{i:09d}"
        rows.append([f"S{i:05d}", f"صنف {i}", body + barcodes.check_digit(body), f"قسم {i % 20}", "1.250", "0.900"])
    start = time.monotonic()
    r = c.post(API + "imports", {"kind": "products", "file": sheet(rows)}, format="multipart").json()
    pk = r["id"]
    c.post(API + f"imports/{pk}/check", {}, format="json")
    r = c.get(API + f"imports/{pk}").json()
    if r["status"] == "checking":            # queued on commit, which a test never does
        from apps.imports.services import jobs
        jobs.execute(pk, commit=False, user_id=owner.id)
        jobs.ImportJob.objects.filter(id=pk).update(status="running")
        jobs.execute(pk, commit=True, user_id=owner.id)
        r = c.get(API + f"imports/{pk}").json()
    assert r["status"] == "done" and r["result"]["created"] == n and Product.objects.count() == n and Barcode.objects.count() == n
    took = time.monotonic() - start
    assert took < 120, took
    s = time.monotonic()
    for i in range(0, n, n // 20):
        barcodes.scan(rows[i + 1][2])
    assert (time.monotonic() - s) / 20 < 0.05
