"""Phase 8: the shop till without internet, the customer's screen, and the settings of printers and scales."""
import uuid
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core.dates import accounting_date, business_date
from apps.customers.models import Customer, CustomerGroup
from apps.features.models import Feature, TenantFeature
from apps.finance.services import tax
from apps.inventory.models import PriceList, PriceListItem, ProductUnit, ScaleFormat, StockLevel, Unit
from apps.inventory.services import barcodes
from apps.loyalty.models import PromotionUse
from apps.pos.models import CashSession, DeviceEvent, HardwareDevice, Invoice, PosDisplay, Register
from apps.pos.services import offline, sales
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch
from tests.conftest import add_member
from tests.test_features import make_shop
from tests.test_retail_products import API, client_for, product
from tests.test_retail_products import shop as base_shop  # noqa: F401
from tests.test_retail_promotions import offer

ON = ("retail_pos", "price_lists", "customer_groups", "wholesale_pricing", "promotions", "weighed_products", "units", "customer_display", "hardware", "registers", "offline_pos")


@pytest.fixture
def shop(base_shop):  # noqa: F811
    t, owner, branch = base_shop
    for f in ON:
        TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code=f), defaults={"enabled": True})
    return t, owner, branch


@pytest.fixture
def device(shop):
    t, owner, branch = shop
    sales.open_session(branch, "0", owner)
    CashSession.objects.update(opened_at=timezone.now() - timedelta(hours=2))
    return offline.register_device(branch=branch, name="Till 1", user=owner)


def bundle(shop):
    t, owner, branch = shop
    r = client_for(owner, t).get(f"{API}pos/offline/bundle?branch_id={branch.id}")
    assert r.status_code == 200, r.content
    return r.json()


def goods(shop, p):
    return next(x for x in bundle(shop)["retail"]["products"] if x["id"] == p.id)


def send(shop, device, lines, total, seq=1, method="cash", minutes=10, **extra):
    t, owner, _ = shop
    payload = {"uuid": str(uuid.uuid4()), "seq": seq, "created_at": (timezone.now() - timedelta(minutes=minutes)).isoformat(), "lines": lines,
               "payments": [{"method": method, "amount": total, "reference": extra.pop("reference", "")}], "total": total, **extra}
    r = client_for(owner, t).post(f"{API}pos/offline/sync", {"device_id": device.id, "sales": [{"payload": payload, "signature": offline.sign(device.secret, payload)}]}, format="json")
    assert r.status_code == 200, r.content
    return r.json()["results"][0]


# ---------- the snapshot ----------
def test_a_salon_gets_the_old_snapshot(base_shop):
    t, owner, branch = base_shop
    product(owner, qty=3, branch=branch)
    TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code="retail_pos"), defaults={"enabled": False})
    b = bundle((t, owner, branch))
    assert "retail" not in b and b["products"][0]["price"] == "0.500"


def test_snapshot_has_codes_units_steps_and_group_prices(shop):
    t, owner, branch = shop
    p = product(owner, "Water", "0.200", qty=100, branch=branch, wholesale_price=D("0.150"), barcodes=[{"code": "6281007030014"}])
    box = ProductUnit.objects.create(product=p, unit=Unit.objects.get(code="carton"), factor=12, price=D("2.000"))
    pl = PriceList.objects.create(name="Many")
    PriceListItem.objects.create(price_list=pl, product=p, method="fixed", value=D("0.180"), min_qty=D("6"))
    trade = CustomerGroup.objects.create(name_ar="تجار", wholesale=True)
    x = goods(shop, p)
    assert x["codes"] == [["6281007030014", None]] and x["units"][0]["factor"] == "12" and x["stock"] == "100"
    assert x["prices"][""] == [["1", "0.200"], ["6", "0.180", 1]]
    assert x["prices"][str(box.id)] == [["1", "2.160", 1]]        # twelve pieces are more than six
    assert x["group_prices"][str(trade.id)][""][0] == ["1", "0.150", 1]
    text = str(bundle(shop))
    assert "secret" not in text and "avg_cost" not in text and "purchase_price" not in text


def test_a_list_made_for_one_customer_is_not_in_the_snapshot(shop):
    t, owner, branch = shop
    p = product(owner, qty=5, branch=branch)
    c = Customer.objects.create(full_name="Sara", phone="+96550000001")
    PriceListItem.objects.create(price_list=PriceList.objects.create(name="Hers", customer=c), product=p, method="fixed", value=D("0.100"))
    assert goods(shop, p)["prices"][""] == [["1", "0.500"]]


def test_catalogue_size_does_not_change_the_number_of_queries(shop, django_assert_max_num_queries):
    t, owner, branch = shop
    PriceListItem.objects.create(price_list=PriceList.objects.create(name="Plus"), method="markup", value=D("20"))
    for i in range(12):
        product(owner, f"P{i}", qty=2, branch=branch, purchase_price=D("0.300"))
    from apps.pos.services import offline_retail
    with django_assert_max_num_queries(30):
        got = offline_retail.bundle(branch, business_date())
    assert got["products"][0]["prices"][""] == [["1", "0.360", 1]]


def test_only_offers_the_till_can_work_out_alone_are_sent(shop):
    t, owner, branch = shop
    p = product(owner, qty=5, branch=branch)
    ten = offer("percent", "10", [p])
    offer("buy_get", "100", [p], buy_qty=1, get_qty=1, name="gift")
    offer("percent", "50", [p], max_uses=3, name="few")
    r = bundle(shop)["retail"]
    assert [o["id"] for o in r["offers"]] == [ten.id] and {o["name_ar"] for o in r["offers_online_only"]} == {"gift", "few"}


# ---------- receipts ----------
def test_carton_and_weight_are_sold_offline_and_leave_the_stock(shop, device):
    t, owner, branch = shop
    p = product(owner, "Water", "0.200", qty=100, branch=branch)
    box = ProductUnit.objects.create(product=p, unit=Unit.objects.get(code="carton"), factor=12, price=D("2.000"))
    w = product(owner, "Cheese", "4.000", unit="kg", qty="10", branch=branch, type="weighted")
    got = send(shop, device, [{"product_id": p.id, "unit_id": box.id, "qty": "2", "unit_price": "2.000"}, {"product_id": w.id, "qty": "0.375", "unit_price": "4.000"}], "5.500")
    assert got["status"] == "synced" and got["flags"] == [], got
    assert StockLevel.objects.get(product=p).qty == 76 and StockLevel.objects.get(product=w).qty == D("9.625")


def test_price_label_keeps_the_printed_total(shop, device):
    t, owner, branch = shop
    w = product(owner, "Meat", "3.700", unit="kg", qty="10", branch=branch, type="weighted", plu="12345")
    ScaleFormat.objects.create(prefix="21", item_digits=5, value_digits=5, value_decimals=3, holds="price")
    body = "211234501000"
    label = body + barcodes.check_digit(body)
    got = send(shop, device, [{"product_id": w.id, "qty": "0.271", "unit_price": "3.700", "barcode": label}], "1.000")
    assert got["status"] == "synced", got
    # the price went up before the receipt arrived: the customer still paid the label
    w.sale_price = D("4.000"); w.save()
    got = send(shop, device, [{"product_id": w.id, "qty": "0.271", "unit_price": "3.700", "barcode": label}], "1.000", seq=2)
    assert got["flags"] == ["price_changed:0"] and Invoice.objects.get(id=got["invoice_id"]).lines.get().qty == D("0.271")


def test_offer_given_offline_is_recorded(shop, device):
    t, owner, branch = shop
    p = product(owner, "Shirt", "5.000", qty=10, branch=branch)
    o = offer("percent", "10", [p])
    got = send(shop, device, [{"product_id": p.id, "qty": "2", "unit_price": "5.000", "offers": [{"id": o.id, "amount": "1.000"}]}], "9.000")
    assert got["status"] == "synced", got
    use = PromotionUse.objects.get()
    assert use.discount == D("1.000") and use.invoice_id == got["invoice_id"]
    assert Invoice.objects.get().lines.get().promotions[0]["id"] == o.id


def test_offer_that_was_over_or_gave_too_much_is_kept_but_reviewed(shop, device):
    t, owner, branch = shop
    p = product(owner, "Shirt", "5.000", qty=10, branch=branch)
    o = offer("percent", "10", [p], valid_to=business_date() - timedelta(days=3))
    got = send(shop, device, [{"product_id": p.id, "qty": "1", "unit_price": "5.000", "offers": [{"id": o.id, "amount": "0.500"}]}], "4.500")
    assert got["status"] == "review" and got["flags"] == ["offer_changed:0"]
    o2 = offer("percent", "10", [p], name="x")
    got = send(shop, device, [{"product_id": p.id, "qty": "1", "unit_price": "5.000", "offers": [{"id": o2.id, "amount": "4.000"}]}], "1.000", seq=2)
    assert got["status"] == "review" and got["flags"] == ["offer_changed:0"]
    got = send(shop, device, [{"product_id": p.id, "qty": "1", "unit_price": "5.000", "offers": [{"id": 999999, "amount": "1.000"}]}], "4.000", seq=3)
    assert got["status"] == "review"


def test_shortage_waits_for_a_manager_then_posts(shop, device):
    t, owner, branch = shop
    p = product(owner, qty=1, branch=branch)
    got = send(shop, device, [{"product_id": p.id, "qty": "3", "unit_price": "0.500"}], "1.500")
    assert got["status"] == "conflict" and got["error"] == "stock_insufficient" and not Invoice.objects.exists()
    from apps.inventory.services import stock
    stock.receive(branch_id=branch.id, product_id=p.id, qty=D("5"), unit_cost=D("0.300"))
    r = client_for(owner, t).post(f"{API}pos/offline/sales/{got['id']}/retry", {}, format="json").json()
    assert r["status"] == "synced" and StockLevel.objects.get(product=p).qty == 3


def test_a_piece_with_a_serial_number_is_never_sold_blind(shop, device):
    t, owner, branch = shop
    TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code="serials"), defaults={"enabled": True})
    p = product(owner, "Phone", "90.000", track_serial=True)
    assert goods(shop, p)["serial"] is True
    got = send(shop, device, [{"product_id": p.id, "qty": "1", "unit_price": "90.000"}], "90.000")
    assert got["status"] == "conflict" and not Invoice.objects.exists()


@pytest.mark.parametrize("method,error", [("store", "store_credit_offline"), ("gift", "gift_card_offline")])
def test_money_kept_at_the_server_is_not_spent_offline(shop, device, method, error):
    t, owner, branch = shop
    p = product(owner, qty=5, branch=branch)
    c = Customer.objects.create(full_name="Sara", phone="+96550000001")
    got = send(shop, device, [{"product_id": p.id, "qty": "1", "unit_price": "0.500"}], "0.500", method=method, reference="x", customer_id=c.id)
    assert got["status"] == "conflict" and got["error"] == error


def test_tax_is_inside_an_offline_sale(shop, device):
    t, owner, branch = shop
    tax.register(branch.legal_entity, number="TRN-1", starts_on=accounting_date(), user=owner,
                 default={"code": "VAT", "name_ar": "ضريبة", "name_en": "VAT", "kind": "standard", "percent": D("10")})
    p = product(owner, "Pen", "1.100", qty=5, branch=branch)
    assert bundle(shop)["retail"]["tax"] == {"number": "TRN-1", "default": "VAT", "rates": {"VAT": "10.00"}}
    got = send(shop, device, [{"product_id": p.id, "qty": "1", "unit_price": "1.100"}], "1.100", minutes=0)      # rung now: ten minutes ago is yesterday just after midnight, before the tax starts
    assert Invoice.objects.get(id=got["invoice_id"]).tax_total == D("0.100")


# ---------- the customer's screen ----------
def screen(shop, **kw):
    t, owner, branch = shop
    r = client_for(owner, t).post(f"{API}pos/displays", {"branch_id": branch.id, "name": "Front", **kw}, format="json")
    assert r.status_code == 201, r.content
    return r.json()


CART = {"status": "cart", "lines": [{"name": "Milk", "qty": "2", "price": "0.500", "total": "1.000"}], "subtotal": "1.000", "total": "1.000"}


def test_screen_shows_the_cart_and_nothing_private(shop):
    from rest_framework.test import APIClient
    t, owner, branch = shop
    d = screen(shop)
    r = client_for(owner, t).post(f"{API}pos/display-state", {"branch_id": branch.id, **CART, "customer": "Sara", "phone": "+96550000001", "cost": "0.300", "staff": "Ali"}, format="json")
    assert r.json() == {"screens": 1}
    got = APIClient().get(f"{API}public/display/{d['token']}")
    assert got.status_code == 200 and got["Cache-Control"] == "no-store"
    body = got.json()
    assert body["state"]["total"] == "1.000" and body["state"]["lines"][0]["name"] == "Milk"
    assert set(body) == {"shop", "branch_ar", "branch_en", "state"} and not any(x in str(body) for x in ("Sara", "9655", "0.300", "Ali"))
    with tenant_context(t.id):
        assert PosDisplay.objects.get().token_hash != d["token"]
    assert d["token"] not in str(client_for(owner, t).get(f"{API}pos/displays").json())


def test_screen_follows_its_own_register(shop):
    from rest_framework.test import APIClient
    t, owner, branch = shop
    one, two = (Register.objects.create(branch=branch, name=n) for n in "12")
    a, b = screen(shop, register_id=one.id), screen(shop, register_id=two.id)
    client_for(owner, t).post(f"{API}pos/display-state", {"branch_id": branch.id, **CART}, format="json", HTTP_X_REGISTER=str(one.id))
    show = lambda x: APIClient().get(f"{API}public/display/{x['token']}").json()["state"]["status"]  # noqa: E731
    assert (show(a), show(b)) == ("cart", "idle")


def test_removed_or_unknown_screen_and_feature_off(shop):
    from rest_framework.test import APIClient
    t, owner, branch = shop
    d = screen(shop)
    url = f"{API}public/display/{d['token']}"
    assert APIClient().get(f"{API}public/display/nope").status_code == 404
    TenantFeature.objects.filter(tenant=t, feature__code="customer_display").update(enabled=False)
    from django.core.cache import cache
    cache.clear()
    assert APIClient().get(url).status_code == 404
    assert client_for(owner, t).get(f"{API}pos/displays").status_code == 403
    TenantFeature.objects.filter(tenant=t, feature__code="customer_display").update(enabled=True)
    cache.clear()
    assert client_for(owner, t).delete(f"{API}pos/displays/{d['id']}").status_code == 204
    assert APIClient().get(url).status_code == 404


# ---------- printers, scales ----------
def test_hardware_settings_are_checked_and_logged(shop):
    t, owner, branch = shop
    c = client_for(owner, t)
    add = lambda **kw: c.post(f"{API}pos/hardware", {"branch_id": branch.id, "name": "x", **kw}, format="json")  # noqa: E731
    r = add(kind="receipt", link="usb", settings={"paper": 80, "drawer": True, "evil": "x"})
    assert r.status_code == 201 and r.json()["settings"] == {"paper": 80, "drawer": True}
    assert add(kind="scale", link="dialog").status_code == 400 and add(kind="label", link="usb", settings={"dpi": 72}).status_code == 400
    pk = r.json()["id"]
    assert c.patch(f"{API}pos/hardware/{pk}", {"link": "bridge", "settings": {"printer": "front"}}, format="json").json()["settings"] == {"printer": "front"}
    assert c.post(f"{API}pos/hardware/{pk}/events", {"action": "test", "ok": False, "detail": "no paper"}, format="json").status_code == 201
    assert c.post(f"{API}pos/hardware/{pk}/events", {"action": "hack", "ok": False}, format="json").status_code == 400
    assert c.get(f"{API}pos/hardware/{pk}/events").json()[0]["detail"] == "no paper" and DeviceEvent.objects.count() == 1
    assert c.delete(f"{API}pos/hardware/{pk}").status_code == 204 and not HardwareDevice.objects.exists()


def test_cashier_sees_devices_but_does_not_change_them(shop):
    t, owner, branch = shop
    client_for(owner, t).post(f"{API}pos/hardware", {"branch_id": branch.id, "name": "x", "kind": "receipt", "link": "dialog"}, format="json")
    cashier = add_member(t, "c@shop.test", "cashier", branch)
    c = client_for(cashier, t)
    assert len(c.get(f"{API}pos/hardware?branch_id={branch.id}").json()) == 1
    pk = HardwareDevice.objects.get().id
    assert c.patch(f"{API}pos/hardware/{pk}", {"name": "y"}, format="json").status_code == 403
    assert c.post(f"{API}pos/displays", {"branch_id": branch.id, "name": "y"}, format="json").status_code == 403


def test_devices_belong_to_one_company(shop):
    t, owner, branch = shop
    other = Branch.unscoped.get(tenant=make_shop("o2@shop.test", name="Other"))
    with pytest.raises(IntegrityError), transaction.atomic():
        HardwareDevice.objects.create(branch=other, name="x", kind="receipt", link="dialog")


def test_carts_priced_by_the_server_for_the_tills_own_test(shop):
    """Prices sixty carts. With PARITY_OUT=<file> it writes the snapshot, the carts and the answers that
    frontend/src/offline/retail.test.ts must reach by itself: the till and the server are held to the same numbers."""
    import json
    import os
    import random
    t, owner, branch = shop
    rnd = random.Random(8)
    tax.register(branch.legal_entity, number="TRN-1", starts_on=accounting_date(), user=owner,
                 default={"code": "VAT", "name_ar": "ضريبة", "name_en": "VAT", "kind": "standard", "percent": D("15")})
    from apps.inventory.models import ProductCategory
    from apps.loyalty.models import Coupon
    cat = ProductCategory.objects.create(name_ar="طعام")
    sub = ProductCategory.objects.create(name_ar="جبن", parent=cat)
    for c, d in (("kg", 3), ("l", 2), ("box", 0)):
        Unit.objects.update_or_create(code=c, defaults={"name_ar": c, "decimals": d})
    ps = [product(owner, f"P{i}", price, unit=unit, qty=1000, branch=branch, category=c, min_price=D(floor) if floor else None, wholesale_price=D(w) if w else None, type=kind)
          for i, (price, unit, c, floor, w, kind) in enumerate([("0.335", "pc", cat, None, "0.300", "simple"), ("7.777", "pc", None, "7.000", None, "simple"), ("3.333", "kg", sub, None, "2.905", "weighted"),
                                                                 ("12.500", "pc", None, None, None, "simple"), ("0.055", "pc", sub, "0.050", None, "simple"), ("1.005", "l", None, None, "0.995", "simple")])]
    boxes = {ps[0].id: ProductUnit.objects.create(product=ps[0], unit=Unit.objects.get(code="carton"), factor=24, price=D("7.500")),
             ps[4].id: ProductUnit.objects.create(product=ps[4], unit=Unit.objects.get(code="box"), factor=D("12"))}
    many = PriceList.objects.create(name="Many")
    PriceListItem.objects.create(price_list=many, product=ps[3], method="percent", value=D("7.5"), min_qty=D("3"))
    PriceListItem.objects.create(price_list=many, category=sub, method="percent", value=D("3.33"), min_qty=D("2.5"))
    trade = CustomerGroup.objects.create(name_ar="تجار", wholesale=True)
    offer("percent", "12.5", [cat], name="cat")
    offer("amount", "0.275", [ps[5]], name="amt", on_special_price=False)
    offer("price", "7.250", [ps[1]], name="low", priority=20)
    offer("percent", "33.333", [ps[1], ps[3]], name="third")
    Coupon.objects.create(code="SEVEN", kind="percent", value=D("7"), valid_from=business_date(), valid_to=business_date())
    buyer = Customer.objects.create(full_name="Trader", phone="+96550000009", group=trade)
    out = []
    for _ in range(60):
        lines = []
        for p in rnd.sample(ps, rnd.randint(1, 5)):
            whole = p.base_unit.decimals == 0
            box = boxes.get(p.id) if rnd.random() < 0.4 else None
            qty = str(rnd.randint(1, 6)) if whole or box else str(D(rnd.randint(50, 4000)) / 1000) if p.base_unit.decimals == 3 else str(D(rnd.randint(1, 400)) / 100)
            lines.append({"product_id": p.id, "unit_id": box.id if box else None, "qty": qty, "discount": rnd.choice(["0", "0", "0.005"])})
        who, code_ = rnd.choice([None, buyer]), rnd.choice(["", "SEVEN"])
        q = sales.quote(sales.CheckoutIn(branch=branch, lines=[sales.LineIn(**{**x, "discount": D(x["discount"])}) for x in lines], customer_id=who and who.id, coupon_code=code_))
        out.append({"lines": lines, "group": trade.id if who else None, "coupon": code_, "quote": {k: q[k] for k in ("subtotal", "discount_total", "total", "tax_total")}, "each": [x["total"] for x in q["lines"]]})
    assert any(D(x["quote"]["discount_total"]) > 0 for x in out)
    if path := os.environ.get("PARITY_OUT"):
        b = bundle(shop)
        with open(path, "w") as f:
            json.dump({"bundle": {**b, "customers": []}, "carts": out}, f, ensure_ascii=False, indent=0)


# ---------- a sale whose answer never came back ----------
def _online(shop, p, key, qty="1"):
    t, owner, branch = shop
    body = {"branch_id": branch.id, "lines": [{"product_id": p.id, "qty": qty}], "payments": [{"method": "cash", "amount": "2.000"}], "expected_total": "2.000"}
    return client_for(owner, t).post(f"{API}pos/checkout", body, format="json", HTTP_IDEMPOTENCY_KEY=key)


def _again(shop, device, p, key, total="2.000", **o):
    return send(shop, device, [{"product_id": p.id, "qty": "1", "unit_price": total, "discount": "0"}], total, attempt=key, **o)


def test_a_sale_that_went_through_is_not_posted_twice(shop, device):
    t, owner, branch = shop
    p = product(owner, qty=5, branch=branch, price="2.000")
    inv = _online(shop, p, "k-1").json()
    r = _again(shop, device, p, "k-1")
    assert (r["status"], r["invoice_id"], r["flags"]) == ("synced", inv["id"], [])
    with tenant_context(t.id):
        assert Invoice.objects.count() == 1 and StockLevel.objects.get(product=p, branch=branch).qty == 4


def test_a_joined_sale_with_another_total_is_reviewed(shop, device):
    t, owner, branch = shop
    p = product(owner, qty=5, branch=branch, price="2.000")
    _online(shop, p, "k-1")
    r = _again(shop, device, p, "k-1", total="1.900")
    assert r["status"] == "review" and r["flags"] == ["first_total_differs:2.000"]
    with tenant_context(t.id):
        assert Invoice.objects.count() == 1


def test_cash_of_a_joined_sale_is_not_taken_off_a_counted_drawer(shop, device):
    from apps.pos.models import LateCash
    t, owner, branch = shop
    p = product(owner, qty=5, branch=branch, price="2.000")
    _online(shop, p, "k-1")
    with tenant_context(t.id):
        sales.close_session(CashSession.objects.get(status="open"), "2.000", owner, "")
    assert _again(shop, device, p, "k-1")["status"] == "synced"
    with tenant_context(t.id):
        assert not LateCash.objects.exists()


def test_a_sale_that_never_arrived_is_posted_and_its_late_copy_refused(shop, device):
    t, owner, branch = shop
    p = product(owner, qty=5, branch=branch, price="2.000")
    assert _again(shop, device, p, "k-1")["status"] == "synced"
    late = _online(shop, p, "k-1")
    assert late.status_code >= 400 and late.json()["error"]["code"] == "idempotency_key_mismatch"
    with tenant_context(t.id):
        assert Invoice.objects.count() == 1


def test_a_running_request_keeps_the_receipt_on_the_device_and_a_stuck_one_goes_to_a_manager(shop, device):
    from apps.core.models import IdempotencyRecord as Rec
    from apps.pos.models import OfflineSale
    t, owner, branch = shop
    p = product(owner, qty=5, branch=branch, price="2.000")
    rec = Rec.objects.create(tenant=t, key="k-1", user=owner, method="POST", path=f"{API}pos/checkout", request_hash="x")
    payload = {"uuid": str(uuid.uuid4()), "seq": 1, "created_at": timezone.now().isoformat(), "attempt": "k-1", "total": "2.000", "payments": [{"method": "cash", "amount": "2.000"}],
               "lines": [{"product_id": p.id, "qty": "1", "unit_price": "2.000", "discount": "0"}]}
    c = client_for(owner, t)
    body = {"device_id": device.id, "sales": [{"payload": payload, "signature": offline.sign(device.secret, payload)}]}
    assert c.post(f"{API}pos/offline/sync", body, format="json").json()["results"] == []
    with tenant_context(t.id):
        assert not OfflineSale.objects.exists()
    Rec.objects.filter(id=rec.id).update(created_at=timezone.now() - timedelta(minutes=11))
    r = c.post(f"{API}pos/offline/sync", body, format="json").json()["results"][0]
    assert (r["status"], r["error"]) == ("conflict", "attempt_unknown")
    done = c.post(f"{API}pos/offline/sales/{r['id']}/retry").json()
    assert done["status"] == "synced" and done["invoice_id"]


def test_another_branchs_request_is_not_joined(shop, device):
    from apps.core.models import IdempotencyRecord as Rec
    t, owner, branch = shop
    p = product(owner, qty=5, branch=branch, price="2.000")
    Rec.objects.create(tenant=t, key="k-1", user=owner, method="POST", path=f"{API}pos/checkout", request_hash="x", state="done", status_code=201, response_body={"id": 999999})
    assert _again(shop, device, p, "k-1")["error"] == "attempt_unknown"


def test_a_joined_receipt_that_says_something_else_is_reviewed(shop, device):
    t, owner, branch = shop
    a, b = product(owner, qty=5, branch=branch, price="2.000"), product(owner, qty=5, branch=branch, price="2.000")
    assert _online(shop, a, "k-1").status_code == 201
    r = _again(shop, device, b, "k-1")
    assert (r["status"], r["flags"]) == ("review", ["first_goods_differ"])
    body = {"branch_id": branch.id, "lines": [{"product_id": a.id, "qty": "1"}], "payments": [{"method": "knet", "amount": "2.000", "reference": "1234"}], "expected_total": "2.000"}
    assert client_for(owner, t).post(f"{API}pos/checkout", body, format="json", HTTP_IDEMPOTENCY_KEY="k-2").status_code == 201
    r = _again(shop, device, a, "k-2", seq=2)
    assert (r["status"], r["flags"]) == ("review", ["first_payment_differs"])
    with tenant_context(t.id):
        assert Invoice.objects.count() == 2


@pytest.mark.parametrize("key", ["k\x00", "k 1", "x" * 129, 5])
def test_a_malformed_attempt_refuses_that_receipt_only(shop, device, key):
    t, owner, branch = shop
    p = product(owner, qty=5, branch=branch, price="2.000")
    c = client_for(owner, t)

    def signed(seq, **o):
        x = {"uuid": str(uuid.uuid4()), "seq": seq, "created_at": timezone.now().isoformat(), "total": "2.000", "payments": [{"method": "cash", "amount": "2.000"}],
             "lines": [{"product_id": p.id, "qty": "1", "unit_price": "2.000", "discount": "0"}], **o}
        return {"payload": x, "signature": offline.sign(device.secret, x)}
    r = c.post(f"{API}pos/offline/sync", {"device_id": device.id, "sales": [signed(1, attempt=key), signed(2)]}, format="json")
    assert r.status_code == 200
    assert r.json()["results"][0].get("rejected") == "offline_payload_invalid" and r.json()["results"][1]["status"] == "synced"
