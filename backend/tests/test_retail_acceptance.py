"""The acceptance scenarios of the retail brief, start to end and through the API: eight kinds of shop doing a day's work.
Each step has its own closer tests elsewhere; these check that the parts work together and that stock and books agree at the end."""
import os
import threading
import uuid
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.db import connection
from django.utils import timezone

from apps.accounting.services.integrity import check_books
from apps.core.dates import business_date
from apps.customers.models import Customer
from apps.features.models import Feature, TenantFeature
from apps.identity.models import User
from apps.inventory.models import Barcode, Product, Serial, Supplier, Unit
from apps.inventory.services import barcodes
from apps.pos.models import CashSession, Invoice, OfflineSale
from apps.pos.services import offline
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch
from tests.test_features import code, make_shop
from tests.test_retail_products import API, balance, sheet
from tests.test_retail_promotions import offer
from tests.test_retail_stock import client_for, ledger_ok, level


class Shop:
    """One company and its owner at the keyboard. Everything is on, as after a purchase of the largest plan."""
    def __init__(self, tenant, email="owner@shop.test"):
        self.t, self.owner = tenant, User.objects.get(email=email)
        for f in Feature.objects.filter(is_active=True):
            TenantFeature.objects.update_or_create(tenant=tenant, feature=f, defaults={"enabled": True})
        self.c, self.main = client_for(self.owner, tenant), Branch.objects.order_by("id").first()

    def post(self, path, body=None, status=(200, 201), **kw):
        r = self.c.post(API + path, body or {}, **kw)
        assert r.status_code in (status if isinstance(status, tuple) else (status,)), (path, r.status_code, r.content[:500])
        return r.json()

    def get(self, path, status=200):
        r = self.c.get(API + path)
        assert r.status_code == status, (path, r.status_code, r.content[:500])
        return r.json()

    def refuse(self, path, body, reason):
        r = self.c.post(API + path, body)
        assert r.status_code in (403, 409, 422) and code(r) == reason, (path, r.status_code, r.content[:500])

    def product(self, name, price, **kw):
        kw = {"base_unit": Unit.objects.get(code=kw.pop("unit", "pc")).id, **kw}
        return Product.objects.get(id=self.post("retail/products", {"name_ar": name, "sale_price": price, **kw})["id"])

    def buy(self, branch, *lines, supplier="Supplier"):
        sup = Supplier.objects.filter(name=supplier).first() or Supplier.objects.create(name=supplier)
        return self.post("inventory/purchases", {"branch_id": branch.id, "supplier_id": sup.id, "lines": [{"product_id": p.id, "qty": str(q), "unit_cost": c, **(x[0] if x else {})} for p, q, c, *x in lines]})

    def open(self, branch=None):
        self.post("pos/sessions", {"branch_id": (branch or self.main).id, "opening_float": "0"})

    def cart(self, lines, branch=None, **kw):
        return {"branch_id": (branch or self.main).id, "lines": lines, **kw}

    def quote(self, lines, **kw):
        return self.post("pos/quote", self.cart(lines, **kw))

    def sell(self, lines, *pays, **kw):
        """pays: (method, amount); without them, the exact total in cash"""
        pays = pays or (("cash", self.quote(lines, **kw)["total"]),)
        r = self.post("pos/checkout", self.cart(lines, **kw) | {"payments": [{"method": m, "amount": str(a), "reference": "R1" if m == "knet" else ""} for m, a in pays]})
        return Invoice.objects.get(id=r["id"])

    def scan(self, value, **kw):
        return self.get(f"retail/scan?branch_id={self.main.id}&code={value}")

    def books(self):
        ledger_ok()
        assert [x for x in check_books(self.main.legal_entity) if not x["check"].startswith("INVENTORY_")] == []


@pytest.fixture
def s(db):
    t = make_shop()
    with tenant_context(t.id):
        yield Shop(t)


def ean(i):
    body = f"628{i:09d}"
    return body + barcodes.check_digit(body)


def test_supermarket(s):
    # import the catalogue: QASSA_IMPORT_ROWS=20000 runs it at the brief's size (see docs/retail/PERFORMANCE_REPORT.md)
    n = int(os.environ.get("QASSA_IMPORT_ROWS", "400"))
    rows = [["sku", "name", "barcode", "category", "price", "unit", "carton", "carton qty", "carton barcode"]]
    rows += [[f"S{i}", f"صنف {i}", ean(i), f"قسم {i % 9}", "1.000", "pc", "carton", "12", f"BOX-{i}"] for i in range(n)]
    pk = s.post("imports", {"kind": "products", "file": sheet(rows)}, format="multipart")["id"]
    s.post(f"imports/{pk}/check")
    if s.get(f"imports/{pk}")["status"] == "checking":      # a large file runs in the background after commit, which a test never reaches
        from apps.imports.services import jobs
        jobs.execute(pk, commit=False, user_id=jobs.ImportJob.objects.get(id=pk).created_by_id)
        jobs.ImportJob.objects.filter(id=pk).update(status="running")
        jobs.execute(pk, commit=True, user_id=jobs.ImportJob.objects.get(id=pk).created_by_id)
    else:
        s.post(f"imports/{pk}/commit", {"skip_errors": True})
    assert s.get(f"imports/{pk}")["result"]["created"] == n == Product.objects.count() and Barcode.objects.count() == 2 * n
    # a second barcode, a carton, goods by weight
    milk, tea = Product.objects.get(sku="S1"), Product.objects.get(sku="S2")
    s.post(f"retail/products/{milk.id}/barcodes", {"code": "MILK-OLD-LABEL"})
    cheese = s.product("جبن", "3.000", unit="kg", type="weighted", plu="00042")
    s.post("retail/scale-formats", {"prefix": "20", "item_digits": 5, "holds": "weight", "value_digits": 5, "value_decimals": 3})
    s.buy(s.main, (milk, 100, "0.600"), (tea, 50, "0.500"), (cheese, 20, "2.000"))
    s.open()
    assert s.scan(ean(1))["product"]["id"] == s.scan("MILK-OLD-LABEL")["product"]["id"] == milk.id
    box = s.scan("BOX-1")
    label = "200004200750"
    piece = s.scan(label + barcodes.check_digit(label))
    assert (box["product"]["id"], box["price"], piece["product"]["id"], piece["qty"]) == (milk.id, "12.000", cheese.id, "0.75")
    # two offers meet on the milk: the better one is taken, once
    offer("percent", "10", [milk], name="ten")
    offer("percent", "20", [milk, tea], name="twenty")
    lines = [{"product_id": milk.id, "qty": "2"}, {"product_id": milk.id, "qty": "1", "unit_id": box["unit_id"]}, {"product_id": tea.id, "qty": "5"}, {"product_id": cheese.id, "qty": "0.750"}]
    q = s.quote(lines)
    assert (q["subtotal"], q["discount_total"], q["total"]) == ("21.250", "3.800", "17.450")      # 20% of 2 + 12 + 5; the cheese has no offer
    inv = s.sell(lines, ("knet", "10.000"), ("cash", "7.450"))
    # what the receipt prints
    paper = s.get(f"pos/invoices/{inv.id}")
    assert paper["total"] == "17.450" and len(paper["lines"]) == 4 and {(p["method"], p["amount"]) for p in paper["payments"]} == {("knet", "10.000"), ("cash", "7.450")}
    assert (level(milk, s.main).qty, level(tea, s.main).qty, level(cheese, s.main).qty) == (D(86), D(45), D("19.250"))
    # part of it comes back
    row = inv.lines.get(product=tea)
    s.post(f"pos/invoices/{inv.id}/credit-notes", {"reason": "back", "lines": [{"invoice_line_id": row.id, "amount": "1.600", "restock_qty": "2"}], "refund": {"method": "cash", "amount": "1.600"}})
    assert level(tea, s.main).qty == 47 and -balance("PRODUCT_REVENUE") - balance("SALES_RETURNS") == D("15.850")
    assert balance("INVENTORY_RETAIL") == D("86") * D("0.6") + 47 * D("0.5") + D("19.25") * 2
    s.books()


def test_fashion(s):
    shirt = s.product("قميص", "7.000", type="variable")
    made = s.post(f"retail/products/{shirt.id}/variants", {"axes": {"size": ["S", "M"], "color": ["أحمر", "أزرق"]}, "with_barcodes": True})["variants"]
    assert len(made) == 4
    small, medium = (Product.objects.get(id=next(x["id"] for x in made if x["attributes"] == {"size": z, "color": "أحمر"})) for z in ("S", "M"))
    s.c.patch(API + f"retail/products/{medium.id}", {"sale_price": "8.500"})
    s.buy(s.main, (small, 5, "3.000"), (medium, 5, "3.500"))
    s.open()
    hit = s.scan(small.barcodes.get().code)
    assert (hit["product"]["id"], hit["price"]) == (small.id, "7.000")
    inv = s.sell([{"product_id": small.id, "qty": "1"}])
    back = {"reason": "size", "leftover": "cash", "returns": [{"invoice_line_id": inv.lines.get().id, "amount": "7.000", "restock_qty": "1"}]}
    s.refuse(f"pos/invoices/{inv.id}/exchange", back | {"cart": s.cart([{"product_id": medium.id, "qty": "1"}]) | {"payments": [{"method": "cash", "amount": "1.000"}]}}, "credit_sale_needs_customer")      # half a dinar short
    new = s.post(f"pos/invoices/{inv.id}/exchange", back | {"cart": s.cart([{"product_id": medium.id, "qty": "1"}]) | {"payments": [{"method": "cash", "amount": "1.500"}]}})
    assert new["total"] == "8.500" and (level(small, s.main).qty, level(medium, s.main).qty) == (5, 4)
    assert balance("CASH_DRAWER") == D("8.500") and balance("AR_CUSTOMERS") == balance("CUSTOMER_WALLET") == 0
    s.books()


def test_electronics(s):
    phone = s.product("هاتف", "150.000", track_serial=True, warranty_months=12)
    pieces = [{"serial": "490154203237518", "serial2": "356938035643809"}, "SN-2", "SN-3"]
    s.refuse("inventory/purchases", {"branch_id": s.main.id, "supplier_id": Supplier.objects.create(name="Supplier").id,
                                     "lines": [{"product_id": phone.id, "qty": "2", "unit_cost": "100", "serials": ["SN-2", "SN-2"]}]}, "serial_exists")
    s.buy(s.main, (phone, 3, "100.000", {"serials": pieces}))
    s.open()
    hit = s.scan("356938035643809")
    assert (hit["product"]["id"], hit["serial"]) == (phone.id, "490154203237518")
    line = {"product_id": phone.id, "qty": "1", "serials": [hit["serial"]]}
    inv = s.sell([line], ("knet", "150.000"))
    assert Serial.objects.get(serial=hit["serial"]).warranty_until > business_date() + timedelta(days=360)
    s.refuse("pos/checkout", s.cart([line]) | {"payments": [{"method": "cash", "amount": "150.000"}]}, "serial_sold")
    claim = s.post("stock/warranty", {"branch_id": s.main.id, "serial": hit["serial"], "problem": "screen"})
    assert claim["in_warranty"]
    r = s.c.patch(API + f"stock/warranty/{claim['id']}", {"status": "done", "outcome": "replaced", "replacement": "SN-2"})
    assert r.status_code == 200, r.content
    assert {x.serial: x.status for x in Serial.objects.all()} == {hit["serial"]: "out", "SN-2": "sold", "SN-3": "in_stock"} and level(phone, s.main).qty == 1
    # the replacement belongs to the same sale: it can come back, and only it
    s.post(f"pos/invoices/{inv.id}/credit-notes", {"reason": "x", "lines": [{"invoice_line_id": inv.lines.get().id, "amount": "150.000", "restock_qty": "1", "serials": ["SN-2"]}],
                                                   "refund": {"method": "cash", "amount": "150.000"}})
    assert Serial.objects.get(serial="SN-2").status == "in_stock" and level(phone, s.main).qty == 2
    s.books()


def test_two_tills_and_one_phone(transactional_db):
    """The last piece, at two counters in the same moment."""
    with tenant_context((t := make_shop()).id):
        s = Shop(t)
        phone = s.product("هاتف", "150.000", track_serial=True)
        s.buy(s.main, (phone, 1, "100.000", {"serials": ["ONLY"]}))
        s.open()
        got, gate = [], threading.Barrier(2)

        def till():
            try:
                c = client_for(s.owner, t)
                gate.wait()
                got.append(c.post(API + "pos/checkout", s.cart([{"product_id": phone.id, "qty": "1", "serials": ["ONLY"]}]) | {"payments": [{"method": "cash", "amount": "150.000"}]}).status_code)
            finally:
                connection.close()
        both = [threading.Thread(target=till) for _ in range(2)]
        for x in both:
            x.start()
        for x in both:
            x.join()
        assert sorted(got) == [201, 422] and Invoice.objects.count() == 1
        s.books()


def test_cosmetics(s):
    today = business_date()
    cream = s.product("كريم", "4.000", track_batch=True, track_expiry=True)

    def lot(number, days, qty):
        return {"number": number, "expires_on": (today + timedelta(days=days)).isoformat(), "qty": str(qty)}
    s.buy(s.main, (cream, 9, "1.500", {"batches": [lot("LATE", 200, 4), lot("SOON", 20, 3), lot("OLD", -1, 2)]}))
    s.open()
    inv = s.sell([{"product_id": cream.id, "qty": "4"}])
    assert [(x["number"], D(x["qty"])) for x in inv.lines.get().batches] == [("SOON", 3), ("LATE", 1)]        # nearest expiry first
    s.refuse("pos/checkout", s.cart([{"product_id": cream.id, "qty": "4"}]) | {"payments": [{"method": "cash", "amount": "16.000"}]}, "stock_expired")
    past, near = s.get("reports/retail/expiry_past"), s.get("reports/retail/expiry_near?days=365")
    assert [r["batch"] for r in past["rows"]] == ["OLD"] and [r["batch"] for r in near["rows"]] == ["LATE"]
    s.books()


def test_wholesale(s):
    rice = s.product("أرز", "1.000", wholesale_price="0.900")
    box = s.c.patch(API + f"retail/products/{rice.id}", {"units": [{"unit": Unit.objects.get(code="carton").id, "factor": "24", "for_sale": True, "for_purchase": True}]}).json()["units"][0]["id"]
    group = s.post("retail/customer-groups", {"name_ar": "جملة", "wholesale": True, "credit_limit": "60.000", "payment_days": 30})["id"]
    s.post("retail/price-lists", {"name": "كمية", "customer_group": group, "items": [{"product": rice.id, "method": "fixed", "value": "0.800", "min_qty": "48"}]})
    trader = s.post("customers", {"full_name": "Trader", "phone": "55550009", "group": group})["id"]
    s.buy(s.main, (rice, 480, "0.600"))
    s.open()
    one, two = ([{"product_id": rice.id, "unit_id": box, "qty": q}] for q in ("1", "2"))
    assert [s.quote(x, customer_id=c)["total"] for x, c in ((one, None), (one, trader), (two, trader))] == ["24.000", "21.600", "38.400"]
    inv = s.sell(two, ("cash", "8.400"), customer_id=trader)
    account = s.get(f"customers/{trader}/account")
    assert (account["owed"], account["limit"]) == ("30.000", "60.000") and level(rice, s.main).qty == 432
    s.refuse("pos/checkout", s.cart(two, customer_id=trader) | {"payments": []}, "credit_limit_exceeded")
    s.post(f"customers/{trader}/payments", {"branch_id": s.main.id, "method": "cash", "amount": "10.000"})
    assert s.get(f"customers/{trader}/account")["owed"] == "20.000" == str(balance("AR_CUSTOMERS")) and inv.is_credit
    s.books()


def test_chain_of_branches(transactional_db):
    with tenant_context((t := make_shop()).id):
        s = Shop(t)
        others = [Branch.objects.create(legal_entity=s.main.legal_entity, name_ar=f"فرع {i}", code=f"B{i}", business_type="retail") for i in (2, 3)]
        item = s.product("منتج", "5.000")
        store = s.post("stock/warehouses", {"branch_id": s.main.id, "name": "المخزن الرئيسي", "kind": "central"})["id"]
        s.post("inventory/purchases", {"branch_id": s.main.id, "warehouse_id": store, "supplier_id": Supplier.objects.create(name="S").id, "lines": [{"product_id": item.id, "qty": "100", "unit_cost": "2.000"}]})
        for b, sent, came in ((others[0], "40", "38"), (others[1], "30", "30")):
            tr = s.post("stock/transfers", {"from_branch_id": s.main.id, "from_warehouse_id": store, "to_branch_id": b.id, "lines": [{"product_id": item.id, "qty": sent}]})
            row = tr["lines"][0]["id"]
            for step in ("approve", "send"):
                s.post(f"stock/transfers/{tr['id']}/{step}")
            r = s.post(f"stock/transfers/{tr['id']}/receive", {"lines": [{"line_id": row, "qty": came}]})
            if sent != came:
                assert r["status"] == "review"
                s.post(f"stock/transfers/{tr['id']}/settle", {"reason": "broken", "lines": [{"line_id": row, "lost": "2"}]})
        assert [level(item, b).qty for b in others] == [38, 30]
        for b in others:
            s.open(b)
        done = []

        def till(b, n):
            try:
                c = client_for(s.owner, t)
                for _ in range(n):
                    done.append(c.post(API + "pos/checkout", s.cart([{"product_id": item.id, "qty": "2"}], branch=b) | {"payments": [{"method": "cash", "amount": "10.000"}]}).status_code)
            finally:
                connection.close()
        tills = [threading.Thread(target=till, args=x) for x in ((others[0], 4), (others[0], 4), (others[1], 3), (others[1], 3))]
        for x in tills:
            x.start()
        for x in tills:
            x.join()
        assert done == [201] * 14 and [level(item, b).qty for b in others] == [22, 18]
        assert len({i.number for i in Invoice.objects.all()}) == 14
        rows = {r["name"][0]: r for r in s.get("reports/retail/profit_by_branch")["rows"]}
        assert [(rows[b.name_ar]["net"], rows[b.name_ar]["profit"]) for b in others] == [("80.000", "48.000"), ("60.000", "36.000")]
        s.books()


def test_offline_shop(s):
    item = s.product("منتج", "2.000")
    s.post(f"retail/products/{item.id}/barcodes", {"code": "OFF-1"})
    s.buy(s.main, (item, 10, "1.000"))
    s.open()
    CashSession.objects.update(opened_at=timezone.now() - timedelta(hours=3))
    dev = s.post("pos/devices", {"branch_id": s.main.id, "name": "Till"})
    shop = s.get(f"pos/offline/bundle?branch_id={s.main.id}")["retail"]
    known = next(p for p in shop["products"] if ["OFF-1", None] in p["codes"])      # the scan, from the snapshot alone
    kept = []                                                                       # what the browser stores: it outlives a restart
    for seq in (1, 2, 3):
        pl = {"uuid": str(uuid.uuid4()), "seq": seq, "created_at": (timezone.now() - timedelta(minutes=30 - seq)).isoformat(), "total": "4.000",
              "lines": [{"product_id": known["id"], "qty": "2", "unit_price": known["prices"][""][0][1]}], "payments": [{"method": "cash", "amount": "4.000", "reference": ""}]}
        kept.append({"payload": pl, "signature": offline.sign(dev["secret"], pl)})
    first = s.post("pos/offline/sync", {"device_id": dev["id"], "sales": kept[:2]})["results"]
    again = s.post("pos/offline/sync", {"device_id": dev["id"], "sales": kept})["results"]          # the answer to the first was lost: everything is sent again
    assert [x["status"] for x in first] == ["synced"] * 2 and [x["status"] for x in again] == ["synced"] * 3
    assert [x["invoice_id"] for x in again[:2]] == [x["invoice_id"] for x in first]
    changed = {"payload": {**kept[0]["payload"], "uuid": str(uuid.uuid4()), "seq": 4, "total": "0.001"}, "signature": kept[0]["signature"]}
    assert s.post("pos/offline/sync", {"device_id": dev["id"], "sales": [changed]})["results"][0]["rejected"] == "offline_signature_invalid"
    assert (Invoice.objects.count(), OfflineSale.objects.filter(status="synced").count(), level(item, s.main).qty) == (3, 3, 4)
    s.books()


def test_three_companies_in_three_trades(company_a):
    salon, _, _ = company_a
    grocery, phones = make_shop(name="Market"), make_shop(email="phones@shop.test", name="Phones", activity="electronics", codes={"retail_pos", "product_catalogue", "product_sales", "serials", "imei", "warranty"})
    who = {t.id: User.objects.get(email=e) for t, e in ((salon, "owner@mykids.test"), (grocery, "owner@shop.test"), (phones, "phones@shop.test"))}
    c = {t.id: client_for(who[t.id], t) for t in (salon, grocery, phones)}

    on = {t.id: set(c[t.id].get(API + "features").json()["features"]) for t in (salon, grocery, phones)}
    assert "appointments" in on[salon.id] and not on[salon.id] & {"retail_pos", "product_catalogue", "serials"}
    assert "retail_pos" in on[grocery.id] and "serials" not in on[grocery.id] and {"retail_pos", "serials", "warranty"} <= on[phones.id]
    assert c[salon.id].get(API + "retail/products").status_code == 403 and c[grocery.id].get(API + "stock/serials").status_code == 403 and c[phones.id].get(API + "stock/serials").status_code == 200
    with tenant_context(grocery.id):
        unit = Unit.objects.get(code="pc").id
        mine, branch = c[grocery.id].post(API + "retail/products", {"name_ar": "سر", "sale_price": "1.000", "base_unit": unit}).json()["id"], Branch.objects.get()
        person = Customer.objects.create(full_name="Private", phone="96555550001")
    for other in (salon, phones):
        x = c[other.id]
        for path in (f"retail/products/{mine}", f"customers/{person.id}", f"retail/scan?branch_id={branch.id}&code=1", f"stock/levels?branch_id={branch.id}", f"pos/invoices?branch_id={branch.id}"):
            r = x.get(API + path)
            assert (r.status_code in (403, 404) or code(r) == "branch_unknown") and "Private" not in str(r.content), (other.name, path, r.status_code)
        r = x.post(API + "pos/checkout", {"branch_id": branch.id, "lines": [{"product_id": mine, "qty": "1"}], "payments": [{"method": "cash", "amount": "1.000"}]})
        assert r.status_code in (403, 404) or code(r) == "branch_unknown"
        x.credentials(HTTP_X_TENANT=str(grocery.id))          # asking for the other company by its number
        assert x.get(API + "retail/products").status_code == 403
        x.credentials(HTTP_X_TENANT=str(other.id))
    assert mine not in [p["id"] for p in c[phones.id].get(API + "retail/products").json()["results"]] and Product.unscoped.filter(id=mine, tenant=grocery).exists()


def test_the_same_step_from_two_desks(transactional_db):
    """Receiving, transfers, counts and payments pressed twice in the same moment, by two people or by one with a bad connection."""
    with tenant_context((t := make_shop()).id):
        s = Shop(t)
        other = Branch.objects.create(legal_entity=s.main.legal_entity, name_ar="الثاني", code="B2", business_type="retail")
        item, sup = s.product("منتج", "5.000"), Supplier.objects.create(name="S")

        def twice(path, body=None, key=None):
            """Both answers, the accepted one first."""
            got, gate = [], threading.Barrier(2)

            def desk():
                try:
                    c = client_for(s.owner, t)
                    gate.wait()
                    r = c.post(API + path, body or {}, **({"HTTP_IDEMPOTENCY_KEY": key} if key else {}))
                    got.append((r.status_code, r.json()))
                finally:
                    connection.close()
            desks = [threading.Thread(target=desk) for _ in range(2)]
            for x in desks:
                x.start()
            for x in desks:
                x.join()
            return sorted(got, key=lambda x: x[0])

        def once(path, body=None):
            a, b = twice(path, body)
            assert a[0] in (200, 201) and b[0] in (409, 422), (path, a, b)
            return a[1]
        order = s.post("purchasing/orders", {"branch_id": s.main.id, "supplier_id": sup.id, "lines": [{"product_id": item.id, "qty": "20", "unit_cost": "2.000"}]})
        s.post(f"purchasing/orders/{order['id']}/submit")
        once(f"purchasing/orders/{order['id']}/approve")
        once(f"purchasing/orders/{order['id']}/receive", {"lines": [{"line_id": order["lines"][0]["id"], "qty": "20"}]})
        assert level(item, s.main).qty == 20
        tr = s.post("stock/transfers", {"from_branch_id": s.main.id, "to_branch_id": other.id, "lines": [{"product_id": item.id, "qty": "5"}]})
        for step in ("approve", "send", "receive"):
            once(f"stock/transfers/{tr['id']}/{step}")
        assert (level(item, s.main).qty, level(item, other).qty) == (15, 5)
        n = s.post("stock/counts", {"branch_id": s.main.id, "scope": "products", "product_ids": [item.id]})
        s.post(f"stock/counts/{n['id']}/entries", {"entries": [{"client_id": str(uuid.uuid4()), "product_id": item.id, "qty": "14"}]})
        s.post(f"stock/counts/{n['id']}/submit")
        once(f"stock/counts/{n['id']}/approve")
        assert level(item, s.main).qty == 14
        s.open()
        # one press sent twice by the network: one invoice, and both answers name it or the second says to wait
        a, b = twice("pos/checkout", s.cart([{"product_id": item.id, "qty": "1"}]) | {"payments": [{"method": "cash", "amount": "5.000"}]}, key="same-press")
        assert a[0] == 201 and (b[0] == 409 or b[1]["id"] == a[1]["id"]) and Invoice.objects.count() == 1
        person = s.post("customers", {"full_name": "Buyer", "phone": "55550019"})["id"]
        s.c.patch(API + f"customers/{person}", {"credit_limit": "50.000"})
        s.sell([{"product_id": item.id, "qty": "2"}], ("cash", "2.000"), customer_id=person)
        once(f"customers/{person}/payments", {"branch_id": s.main.id, "method": "cash", "amount": "8.000"})
        assert s.get(f"customers/{person}/account")["owed"] == "0.000" and balance("AR_CUSTOMERS") == 0
        s.books()
