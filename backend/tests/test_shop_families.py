"""What each kind of shop needs besides a cart (docs/ecommerce/PLAN.md, 5): one walk through a shop for each of the six families, then the edges."""
import re
import threading
from datetime import datetime, time, timedelta
from decimal import Decimal as D
from uuid import uuid4

import pytest
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from apps.accounting.services.integrity import check_books
from apps.core.errors import DomainError
from apps.customers.models import Customer, CustomerGroup
from apps.inventory.models import PriceList, PriceListItem, Product, StockLevel, Unit
from apps.inventory.services import stock
from apps.orders.models import Order, QuoteRequest, Slot, TradeKey
from apps.orders.services import cart, place, slots, trade, work
from apps.pos.models import Invoice, Quotation
from apps.storefront.models import Listing, Photo, Shop, SizeChart
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch
from tests.conftest import add_member, client_for
from tests.test_features import code
from tests.test_orders import HOME, PICK, World, _place, noor  # noqa: F401 — fixtures
from tests.test_storefront import picture, visitor

SHOP = "/api/v1/shop"


def put(w, path, body, c=None):
    return (c or w.c).patch(f"/api/v1/{path}", body, format="json")


def details(w, p, **kw):
    r = put(w, f"shop/products/{p.id}/details", kw)
    assert r.status_code == 200, r.content
    return r.json()


def settings(w, **kw):
    r = put(w, "shop", kw)
    assert r.status_code == 200, r.content
    return r.json()


def page(w, path):
    r = visitor(w.t, path)
    assert r.status_code == 200, (path, r.status_code)
    return r.content.decode()


def sizes(w, model, *kinds):
    """Variants with five of each on the shelf."""
    with tenant_context(w.t.id):
        out = []
        for i, (attributes, qty) in enumerate(kinds):
            v = Product.objects.create(sku=f"{model.sku}-{i}", name_ar=model.name_ar, sale_price=D("5"), parent=model, attributes=attributes)
            StockLevel.objects.create(branch=w.branch, product=v, qty=D(qty))
            out.append(v)
    return out


def kilo(w, name="طماطم", price="1.000", qty="20"):
    with tenant_context(w.t.id):
        unit, _ = Unit.objects.get_or_create(code="kg", defaults={"name_ar": "كيلو", "name_en": "kg", "decimals": 3})
    return w.goods(name, price, qty, type="weighted", base_unit=unit)


def piece(w):
    """Goods with a unit may be sold by the hundred; the till takes 50 at most of those without."""
    with tenant_context(w.t.id):
        return Unit.objects.get_or_create(code="pcs", defaults={"name_ar": "قطعة", "name_en": "pc", "decimals": 0})[0]


def every_day(w, start="10:00", end="12:00", **kw):
    r = w.c.post("/api/v1/orders/slots", {"days": [0, 1, 2, 3, 4, 5, 6], "start": start, "end": end, **kw}, format="json", HTTP_IDEMPOTENCY_KEY=uuid4().hex)
    assert r.status_code == 201, r.content
    return r.json()["id"]


def tomorrow(slot):
    return f"{timezone.localdate() + timedelta(days=1)}_{slot}"


def confirm(w, who):
    fields, text = w.review(who)
    assert "attempt" in fields, text
    r = w.web("post", "/checkout", {**fields, "confirm": "1"})
    assert r.status_code == 303 and "/o/" in r["Location"], r.content.decode()
    with tenant_context(w.t.id):
        return Order.objects.get(token=r["Location"].rsplit("/", 1)[1])


def second_branch(w, name="الجهراء"):
    with tenant_context(w.t.id):
        return Branch.objects.create(legal_entity=w.branch.legal_entity, name_ar=name, code=f"B{uuid4().hex[:4]}", business_type="retail", address="الجهراء، قطعة 3")


# ---------- one walk for each family ----------
def test_clothes_a_picture_for_each_colour_and_a_size_chart(noor):  # noqa: F811
    w = noor
    shirt = w.goods("قميص", None, "0", type="variable", attributes={"color": ["أحمر", "أزرق"], "size": ["M"]})
    red, blue = sizes(w, shirt, ({"color": "أحمر", "size": "M"}, 5), ({"color": "أزرق", "size": "M"}, 0))
    for _ in range(2):
        assert w.c.post(f"{SHOP}/products/{shirt.id}/photos", {"file": picture()}, format="multipart").status_code == 200
    a, b = w.c.get(f"{SHOP}/products/{shirt.id}/photos").json()
    assert put(w, f"shop/photos/{b['id']}", {"option": "أحمر"}).json()["option"] == "أحمر"
    assert code(put(w, f"shop/photos/{a['id']}", {"option": "أخضر"})) == "shop_option_unknown"
    chart = w.c.post(f"{SHOP}/charts", {"name_ar": "قمصان رجالي", "rows": "المقاس | الصدر\nM\t52\nL | 55 | 74"}, format="json").json()
    assert details(w, shirt, size_chart=chart["id"])["options"] == ["M", "أحمر", "أزرق"]
    text = page(w, f"/p/{shirt.id}")
    assert f'href="#shot-{b["id"]}"' in text and f'id="shot-{b["id"]}"' in text and f'href="#shot-{a["id"]}"' not in text
    assert "قمصان رجالي" in text and re.search(r"<td>\s*55\s*</td><td>\s*74\s*</td>", text)
    assert "نفدت الكمية" in text and f'<option value="{red.id}"' in text and f'<option value="{blue.id}"' not in text       # a size that is sold out is said, and not offered
    assert w.order(PICK, (red, 1)).total == D("5.000")
    w.agree()


def test_groceries_by_weight_at_a_chosen_time_with_a_substitute(noor):  # noqa: F811
    w = noor
    tomatoes, milk, other = kilo(w), w.goods("حليب المراعي", "0.500"), w.goods("حليب كي دي دي", "0.700")
    settings(w, substitutes=True, notice_hours=0)
    slot = every_day(w)
    # a card's button leaves the visitor where they were
    r = w.web("post", "/cart", {"add": tomatoes.id, "qty": "2", "back": "/products?page=1"})
    assert r["Location"] == f"/products?page=1#added-{tomatoes.id}"
    w.fill((milk, 4))
    _, text = w.review(HOME)
    assert "اختر موعد التوصيل" in text
    o = confirm(w, {**HOME, "slot": tomorrow(slot), "missing": "similar"})
    assert (o.total, o.day, o.slot_start, o.missing) == (D("5.500"), timezone.localdate() + timedelta(days=1), time(10), "similar")
    w.post(f"{o.id}/accept")
    a, b = w.c.get(f"/api/v1/orders/{o.id}").json()["lines"]
    assert a["weighed"] and not b["weighed"]
    # it weighs a little more, and the milk is another make: never dearer than what was agreed
    r = w.post(f"{o.id}/change", {"lines": [{"line": a["id"], "qty": "2.150"}, {"line": b["id"], "qty": "4", "product": other.id}]})
    assert r.status_code == 200, r.content
    assert (r.json()["goods_total"], r.json()["total"]) == ("4.150", "5.650") and r.json()["lines"][1]["unit_price"] == "0.500"
    assert r.json()["lines"][0]["ordered"]["qty"] == "2"
    assert w.level(tomatoes) == (20, D("2.150")) and w.level(milk) == (10, 0) and w.level(other) == (10, 4)
    w.agree()
    text = w.web("get", f"/o/{o.token}").content.decode()
    assert "عدّل المتجر الطلب" in text and "حليب المراعي × 4" in text and "5.650" in text
    w.shift()
    w.post(f"{o.id}/leave", {"driver": "علي"})
    assert w.post(f"{o.id}/paid", {"payments": [{"method": "cash", "amount": "5.650"}]}).json()["status"] == "done"
    assert w.level(other) == (6, 0) and w.level(milk) == (10, 0)
    w.agree()
    # the same again: what was ordered, not what was sent instead
    r = w.web("post", f"/o/{o.token}", {"again": "1"})
    assert r.status_code == 303 and cart.read(w.browser.cookies["cart"].value) == {tomatoes.id: D(2), milk.id: D(4)}


def test_electronics_specs_side_by_side_warranty_and_the_serial(noor):  # noqa: F811
    w = noor
    a, b, c = (w.goods(n, "90", "3", warranty_months=m) for n, m in (("هاتف أ", 24), ("هاتف ب", 12), ("هاتف ج", 0)))
    details(w, a, specs_ar="الشاشة: 6.1\nالذاكرة: 128: كبيرة\nسطر بلا قيمة", specs_en="Screen: 6.1")
    details(w, b, specs_ar="الشاشة: 6.7\nالبطارية: 5000")
    with tenant_context(w.t.id):
        Product.objects.filter(id__in=[a.id, b.id, c.id]).update(category=_category())
    text = page(w, f"/p/{a.id}")
    assert "الضمان" in text and "24 شهر" in text and "128: كبيرة" in text and "سطر بلا قيمة" not in text and f'href="/compare/{a.id}-{b.id}"' in text
    text = page(w, f"/compare/{a.id}-{b.id}")
    row = lambda name: re.findall(r"<td>([^<]*)</td>", re.search(rf'<th scope="row">{name}</th>(.*?)</tr>', text, re.S)[1])      # noqa: E731
    assert row("الشاشة") == ["6.1", "6.7"] and row("البطارية") == ["—", "5000"] and row("الضمان") == ["24 شهر", "12 شهر"]
    assert f'href="/compare/{a.id}-{b.id}-{c.id}"' in text and "noindex" in text
    assert "Screen" in page(w, f"/en/compare/{a.id}-{b.id}")
    for wrong in ("/compare/", "/compare/0", "/compare/1-2-3-4-5", "/compare/999999"):
        assert visitor(w.t, wrong).status_code == 404
    with tenant_context(w.t.id):       # named piece by piece when it is handed over (test_orders has the refusals)
        d = Product.objects.create(sku="SER", name_ar="هاتف برقم", sale_price=D("90"), track_serial=True)
        Listing.objects.create(product=d)
        stock.receive(branch_id=w.branch.id, product_id=d.id, qty=D(2), unit_cost=D(50), serials=["SN0", "SN1"])
    o = w.order(PICK, (d, 1))
    w.shift()
    line = w.c.get(f"/api/v1/orders/{o.id}").json()["lines"][0]
    r = w.post(f"{o.id}/leave", {"payments": [{"method": "cash", "amount": "90.000"}], "pieces": [{"line": line["id"], "serials": ["SN1"]}]})
    assert r.status_code == 200, r.content


def _category():
    from apps.inventory.models import ProductCategory
    return ProductCategory.objects.get_or_create(name_ar="أجهزة")[0]


def test_gifts_wrapped_with_a_message_on_a_chosen_day(noor):  # noqa: F811
    w, p = noor, noor.goods("باقة ورد", "12")
    settings(w, gift_wrap=True, wrap_price="0.750", notice_hours=0)
    slot = every_day(w, most=1)
    w.fill((p, 1))
    o = confirm(w, {**HOME, "slot": tomorrow(slot), "gift": "1", "gift_message": "كل عام وأنتِ بخير <b>"})
    assert (o.gift, o.gift_message, o.wrap_price, o.total) == (True, "كل عام وأنتِ بخير <b>", D("0.750"), D("14.250"))
    assert "كل عام وأنتِ بخير &lt;b&gt;" in w.web("get", f"/o/{o.token}").content.decode()
    # that time is full now; another day is not
    w.fill((p, 1))
    fields, text = w.review({**HOME, "slot": tomorrow(slot)})
    assert "attempt" not in fields and "امتلأ" in text and f'value="{tomorrow(slot)}"' not in text
    w.shift()
    w.post(f"{o.id}/leave", {"driver": "علي"})
    with tenant_context(w.t.id):
        assert sorted((x.product.sku, x.line_total) for x in Invoice.objects.get().lines.select_related("product"))[:2] == [("ONLINE-DELIVERY", D("1.500")), ("ONLINE-WRAP", D("0.750"))]
    assert w.post(f"{o.id}/refused", {"reason": "لا يرد"}).json()["status"] == "refused"
    w.agree()
    # a price that is only told when asked
    ring = w.goods("خاتم", "300")
    details(w, ring, on_request=True)
    settings(w, quotes=True)
    text = page(w, f"/p/{ring.id}")
    assert "300" not in text and "اسأل عن السعر" in text and "أضف إلى طلب عرض السعر" in text


def test_furniture_installed_and_collected_from_another_branch(noor):  # noqa: F811
    w, p = noor, noor.goods("خزانة", "50", "1")
    details(w, p, installs=True, specs_ar="العرض: 180 سم\nالارتفاع: 210 سم")
    far = second_branch(w)
    with tenant_context(w.t.id):
        StockLevel.objects.create(branch=far, product=p, qty=D(4))
        pl = PriceList.objects.create(name="الجهراء", branch=far)
        PriceListItem.objects.create(price_list=pl, product=p, value=D("48"))
    settings(w, install_price="5", pickup_branches=[far.id, w.branch.id])
    text = page(w, f"/p/{p.id}")
    assert "180 سم" in text and "الجهراء، قطعة 3" in text and "يمكن طلب التركيب" in text
    w.fill((p, 1))
    o = confirm(w, {**HOME, "install": "1"})
    assert (o.install, o.install_price, o.total) == (True, D("5.000"), D("55.000"))       # delivery is free from 20
    assert confirm_at(w, p, far, 3).total == D("144.000")            # its own shelf and its own prices, seen before confirming
    with tenant_context(w.t.id):
        far_level = StockLevel.objects.get(branch=far, product=p)
        assert (far_level.reserved, Order.objects.get(branch=far).branch_id) == (3, far.id)
    w.fill((p, 2))
    fields, text = w.review({**PICK, "branch": far.id})
    assert "attempt" not in fields and "الفرع المختار" in text
    w.agree()
    w.shift()
    w.post(f"{o.id}/leave", {"driver": "علي"})
    with tenant_context(w.t.id):
        assert Invoice.objects.get().lines.filter(product__sku="ONLINE-INSTALL", line_total=D("5")).exists()
    w.agree()


def confirm_at(w, p, branch, n):
    w.fill((p, n))
    return confirm(w, {**PICK, "branch": branch.id})


def test_wholesale_prices_after_the_link_quantities_and_a_quotation(noor):  # noqa: F811
    w = noor
    p, q = w.goods("كرتون ماء", "2.000", "500", base_unit=piece(w)), w.goods("سكر", "9.000", "500")
    with tenant_context(w.t.id):
        buyer = Customer.objects.create(full_name="بقالة السلام", phone="96566600000")
        pl = PriceList.objects.create(name="السلام", customer=buyer)
        PriceListItem.objects.create(price_list=pl, product=p, value=D("1.800"))
        PriceListItem.objects.create(price_list=pl, product=p, value=D("1.500"), min_qty=D(50))
    settings(w, hide_prices=True, quotes=True)
    details(w, p, min_qty="10")
    for path in (f"/p/{p.id}", "/products", "/"):
        text = page(w, path)
        assert "2.000" not in text and "1.800" not in text and "/trade" in text
    # a visitor without the link cannot order, nor learn the price from the cart
    w.fill((p, 20))
    text = w.web("get", "/cart").content.decode()
    assert "2.000" not in text and "40.000" not in text and "/checkout" not in text
    assert w.web("get", "/checkout")["Location"] == "/cart"
    r = w.c.post("/api/v1/orders/trade", {"customer": buyer.id}, format="json")
    url = r.json()["url"]
    token = url.rsplit("/", 1)[1]
    assert r.status_code == 201 and "HttpOnly" in str(w.web("get", f"/trade/{token}").cookies["trade"]) and token not in w.c.get("/api/v1/orders/trade").content.decode()
    text = w.web("get", "/trade").content.decode()
    assert "1.800" in text and "1.500" in text and "9.000" in text and "بقالة السلام" in text
    w.web("post", "/cart", {"sheet": "1", f"q{p.id}": "5", f"q{q.id}": "", "q0": "4", "qx": "1"})
    text = w.web("get", "/cart").content.decode()
    assert "أقل كمية للطلب من هذا المنتج: 10" in text
    w.web("post", "/cart", {"sheet": "1", f"q{p.id}": "60"})
    o = confirm(w, HOME)
    assert (o.goods_total, o.customer_id) == (D("90.000"), buyer.id)
    w.shift()
    w.post(f"{o.id}/leave", {"driver": "علي"})
    with tenant_context(w.t.id):
        assert Invoice.objects.get().customer_id == buyer.id            # whatever phone was typed
    w.agree()
    # the link is ended, and with it the prices
    [key] = w.c.get("/api/v1/orders/trade").json()
    assert w.c.delete(f"/api/v1/orders/trade/{key['id']}").status_code == 204
    text = w.web("get", "/trade").content.decode()
    assert "1.800" not in text and w.web("get", f"/trade/{token}").status_code == 404


def test_a_price_request_becomes_a_quotation(noor):  # noqa: F811
    w = noor
    _quotations_on(w)
    p, r_ = w.goods("أسمنت", "2.000", "500", base_unit=piece(w)), w.goods("حديد", "9.000", "0")
    settings(w, quotes=True)
    details(w, r_, on_request=True)
    w.fill((p, 100), (r_, 7))
    text = w.web("get", "/cart").content.decode()
    assert "طلب عرض سعر" in text and "9.000" not in text
    attempt = str(uuid4())
    assert w.web("post", "/quote", {"name": "x", "phone": "1", "attempt": attempt}).status_code == 422
    saved = w.browser.cookies["cart"].value
    for _ in range(2):       # pressed twice, from a page that still had its cart
        w.browser.cookies["cart"] = saved
        r = w.web("post", "/quote", {"name": "شركة البناء", "phone": "55512345", "note": "التسليم في الصباح", "attempt": attempt})
        assert r["Location"] == "/quote?done=1", r.content.decode()
    assert "وصل طلبك" in w.web("get", "/quote?done=1").content.decode()
    with tenant_context(w.t.id):
        assert not Order.objects.exists() and w.level(p) == (500, 0)
    [x] = w.c.get("/api/v1/orders/quotes").json()["results"]
    assert [(ln["name_ar"], ln["qty"]) for ln in x["lines"]] == [("أسمنت", "100"), ("حديد", "7")] and x["phone"] == "96555512345"

    def answer(**body):
        return w.post(f"quotes/{x['id']}/answer", body)
    for wrong in ([], [{"position": 0, "price": "0"}], [{"position": 0, "price": "-1"}], [{"position": 0, "price": "1e12"}]):
        assert answer(lines=wrong).status_code == 400
    assert code(answer(lines=[{"position": 2, "price": "1"}])) == "order_line_unknown"
    r = answer(lines=[{"position": 0, "price": "1.750"}, {"position": 1, "price": "8.500"}], valid_days=3)
    assert r.status_code == 200, r.content
    with tenant_context(w.t.id):
        got = Quotation.objects.get()
        assert got.total == D("234.500") and "شركة البناء" in got.customer_name and r.json()["quotation_number"] == got.number and not r.json()["is_open"]
    assert code(answer(lines=[{"position": 0, "price": "1"}])) == "quote_answered"
    assert code(w.post(f"quotes/{x['id']}/close")) == "quote_answered"


def _quotations_on(w):
    from apps.features.models import Feature, FeatureGrant, TenantFeature
    with tenant_context(w.t.id):
        for c in ("quotations", "customer_groups"):
            f = Feature.objects.get(code=c)
            FeatureGrant.objects.get_or_create(tenant=w.t, feature=f, defaults={"starts_at": timezone.now()})
            TenantFeature.objects.update_or_create(tenant=w.t, feature=f, defaults={"enabled": True})


# ---------- changing an order while preparing it ----------
def test_what_the_shop_may_change_and_what_not(noor):  # noqa: F811
    w = noor
    p, q, other = w.goods("شاي", "2.000"), kilo(w), w.goods("شاي آخر", "3.000")
    o = w.order(HOME, (p, 3), (q, 2))
    a, b = w.c.get(f"/api/v1/orders/{o.id}").json()["lines"]

    def change(*lines, c=None, key=None):
        return w.post(f"{o.id}/change", {"lines": [dict(zip(("line", "qty", "product"), x)) for x in lines]}, c, key)
    assert code(change((a["id"], "1"))) == "order_state"           # accepted first
    w.post(f"{o.id}/accept")
    for wrong, why in (((a["id"], "4"), "order_more_than_ordered"), ((b["id"], "2.300"), "order_more_than_ordered"), ((a["id"], "1.5"), "qty_invalid"), ((a["id"], "1", other.id), "order_no_substitute"),
                       ((999999, "1"), "order_line_unknown")):
        assert code(change(wrong)) == why, wrong
    assert code(change((a["id"], "0"), (b["id"], "0"))) == "order_nothing_left"
    for bad in ((a["id"], "-1"), (a["id"], "1e20"), (a["id"], "x")):
        assert change(bad).status_code == 400
    assert change((a["id"], "1"), (a["id"], "2")).status_code == 400 and change().status_code == 400
    assert w.level(p) == (10, 3) and w.level(q) == (20, 2)         # nothing of all that was kept
    key = uuid4().hex
    first = change((a["id"], "0"), (b["id"], "2.200"), key=key).json()
    assert first["goods_total"] == "2.200" and change((a["id"], "0"), (b["id"], "2.200"), key=key).json()["goods_total"] == "2.200"
    assert w.level(p) == (10, 0) and w.level(q) == (20, D("2.2"))
    assert "غير متوفر" in w.web("get", f"/o/{o.token}").content.decode()
    r = change((a["id"], "3"), (b["id"], "2")).json()               # found after all: as it was ordered
    assert r["goods_total"] == "8.000" and [x["ordered"] for x in r["lines"]] == [None, None]
    change((a["id"], "0"))
    w.agree()
    w.shift()
    assert w.post(f"{o.id}/leave", {"driver": "علي"}).status_code == 200
    with tenant_context(w.t.id):
        assert not Invoice.objects.get().lines.filter(product=p).exists() and Invoice.objects.get().total == D("3.500")
    assert code(change((b["id"], "1"))) == "order_state"
    w.agree()


def test_a_substitute_is_never_dearer_and_must_be_there(noor):  # noqa: F811
    w = noor
    settings(w, substitutes=True)
    p, dear, cheap, hidden, few = w.goods("أ", "2.000"), w.goods("ب", "9.999"), w.goods("ج", "0.500"), w.goods("د", "1.000", listed=False), w.goods("هـ", "1.000", "1")
    o = w.order({**PICK, "missing": "similar"}, (p, 3))
    w.post(f"{o.id}/accept")
    w.post(f"{o.id}/ready")
    [a] = w.c.get(f"/api/v1/orders/{o.id}").json()["lines"]

    def instead(x, n="3"):
        return w.post(f"{o.id}/change", {"lines": [{"line": a["id"], "qty": n, "product": x.id}]})
    assert instead(dear, "7").json()["goods_total"] == "5.999"           # 6.000 was agreed: rounded down, never up
    assert instead(cheap).json()["goods_total"] == "1.500"
    assert code(instead(hidden)) == "product_unknown" and code(instead(few)) == "stock_insufficient"
    with tenant_context(w.t.id):
        assert Order.objects.get().hold_until is not None                # still let go by itself if nobody comes
    assert w.level(cheap) == (10, 3) and w.level(dear) == (10, 0) and w.level(p) == (10, 0)
    w.agree()


@pytest.mark.django_db(transaction=True)
def test_two_people_change_it_at_once():
    w = World()
    p = w.goods(qty="10")
    o = w.order(PICK, (p, 5))
    w.post(f"{o.id}/accept")
    with tenant_context(w.t.id):
        line = o.lines.get().id
    gate, seen = threading.Barrier(2), []

    def run(n):
        try:
            with tenant_context(w.t.id):
                gate.wait()
                work.change(o, lines=[{"line": line, "qty": D(n)}], user=w.user)
                seen.append(n)
        except DomainError as exc:
            seen.append(exc.code)
        finally:
            connection.close()
    ts = [threading.Thread(target=run, args=(n,)) for n in (2, 4)]
    [x.start() for x in ts]
    [x.join(20) for x in ts]
    assert sorted(map(str, seen)) == ["2", "4"]
    w.agree()


# ---------- times ----------
def test_times_notice_and_limits(noor):  # noqa: F811
    w = noor
    with tenant_context(w.t.id):
        shop = Shop.objects.select_related("branch", "tenant").get()
        shop.days_ahead, shop.notice_hours = 2, 3
        assert slots.pick(shop, "") is None
        s = Slot.objects.create(days=[0, 2], start=time(10), end=time(12), most=1)
        monday = timezone.make_aware(datetime(2027, 1, 4, 6, 59))
        assert [(c.day.day, c.slot.id) for c in slots.choices(shop, monday)] == [(4, s.id), (6, s.id)]
        assert [c.day.day for c in slots.choices(shop, monday + timedelta(minutes=2))] == [6]
        for wrong in ("", "x", f"2020-01-01_{s.id}", f"{timezone.localdate()}_999"):
            with pytest.raises(DomainError) as e:
                slots.pick(shop, wrong)
            assert e.value.code == "order_slot"
    settings(w, notice_hours=0)
    with tenant_context(w.t.id):
        Slot.objects.update(days=list(range(7)))
    p = w.goods(qty="10")
    o = confirm_after(w, p, tomorrow(s.id))
    with tenant_context(w.t.id):
        who = {**HOME, "zone": w.zone.id, "slot": tomorrow(s.id)}
        shop = Shop.objects.select_related("branch", "tenant").get()
        with pytest.raises(DomainError) as e:       # between the look and the button somebody took it
            place.place(shop, wanted={p.id: D(1)}, who=who, attempt=uuid4(), seen_total=D("4.000"), lang="ar")
        assert e.value.code == "order_slot"
    w.post(f"{o.id}/cancel", {"reason": "x"})
    confirm_after(w, p, tomorrow(s.id))             # its place is free again
    assert w.order(PICK, (p, 1)).day is None        # collecting needs no time


def confirm_after(w, p, slot):
    w.fill((p, 1))
    return confirm(w, {**HOME, "slot": slot})


def test_extras_cannot_be_asked_of_a_shop_that_does_not_offer_them(noor):  # noqa: F811
    w, p = noor, noor.goods()
    w.fill((p, 1))
    o = confirm(w, {**HOME, "gift": "1", "gift_message": "x", "install": "1", "missing": "similar"})
    assert (o.gift, o.gift_message, o.install, o.missing, o.total) == (False, "", False, "", D("4.000"))
    w.fill((p, 1))
    other = second_branch(w)        # not among the branches to collect from
    _, text = w.review({**PICK, "branch": other.id})
    assert "اختر فرع الاستلام" in text
    for bad in ({"branch": "x"}, {"missing": "steal"}, {"gift_message": "x" * 201}):
        assert w.web("post", "/checkout", {**PICK, **bad}).status_code == 422


def test_a_card_button_goes_back_only_inside_the_shop(noor):  # noqa: F811
    w, p = noor, noor.goods()
    for bad in ("https://evil.test/", "//evil.test", "/\\evil.test", "x", "/a b"):
        assert w.web("post", "/cart", {"add": p.id, "qty": "1", "back": bad})["Location"] == "/cart"


def test_the_least_of_a_model_counts_all_its_sizes(noor):  # noqa: F811
    w = noor
    shirt = w.goods("قميص", None, "0", type="variable", attributes={"size": ["M", "L"]})
    m, size_l = sizes(w, shirt, ({"size": "M"}, 9), ({"size": "L"}, 9))
    details(w, shirt, min_qty="6")
    w.fill((m, 4))
    assert "أقل كمية" in w.web("get", "/cart").content.decode() and w.web("get", "/checkout")["Location"] == "/cart"
    w.fill((size_l, 2))
    assert w.web("get", "/checkout").status_code == 200


# ---------- trade links ----------
def test_a_trade_link_belongs_to_one_shop_and_one_customer(noor):  # noqa: F811
    w, far = noor, World("owner@two.test", "Two")
    with tenant_context(w.t.id):
        a = Customer.objects.create(full_name="أ", phone="96566600001")
        one, two = trade.issue(a, w.user), trade.issue(a, w.user)
        assert trade.holder(one) is None and trade.holder(two) == a and trade.holder("") is None and trade.holder("x" * 500) is None
        assert TradeKey.objects.get().token_hash != two
    with tenant_context(far.t.id):
        assert trade.holder(two) is None
    assert far.web("get", f"/trade/{two}").status_code == 404
    with tenant_context(w.t.id):
        Customer.objects.filter(id=a.id).update(is_active=False)
        assert trade.holder(two) is None
    with pytest.raises(IntegrityError), transaction.atomic(), tenant_context(far.t.id):
        TradeKey.objects.create(customer_id=a.id, token_hash="x")


def test_their_group_prices_are_theirs_alone(noor):  # noqa: F811
    w, p = noor, noor.goods(price="2.000")
    _quotations_on(w)
    with tenant_context(w.t.id):
        g = CustomerGroup.objects.create(name_ar="جملة")
        a = Customer.objects.create(full_name="أ", phone="96566600001", group=g)
        PriceListItem.objects.create(price_list=PriceList.objects.create(name="ج", customer_group=g), product=p, value=D("1.100"))
        token = trade.issue(a, w.user)
    w.fill((p, 1))
    assert "2.000" in w.web("get", "/cart").content.decode()
    w.web("get", f"/trade/{token}")
    assert "1.100" in w.web("get", "/cart").content.decode() and "1.100" not in page(w, f"/p/{p.id}")
    w.web("post", "/trade", {})
    assert "2.000" in w.web("get", "/cart").content.decode()


def test_a_customer_who_leaves_takes_link_requests_and_messages(noor):  # noqa: F811
    from apps.customers.services.erase import erase
    w, p = noor, noor.goods()
    settings(w, gift_wrap=True, quotes=True)
    with tenant_context(w.t.id):
        a = Customer.objects.create(full_name="أ", phone="96566600001")
        token = trade.issue(a, w.user)
    w.web("get", f"/trade/{token}")
    w.fill((p, 1))
    confirm(w, {**PICK, "gift": "1", "gift_message": "إلى أمي"})         # another phone than the customer's
    w.fill((p, 1))
    w.web("post", "/quote", {"name": "أ ب", "phone": "66600001", "attempt": str(uuid4())})
    with tenant_context(w.t.id):
        erase(Customer.objects.get(id=a.id))
        o, q = Order.objects.get(), QuoteRequest.objects.get()
        assert (o.phone, o.gift_message, o.status) == ("", "", "cancelled") and (q.phone, q.is_open) == ("", False) and q.name != "أ ب" and not TradeKey.objects.exists()


def test_price_requests_are_limited(noor):  # noqa: F811
    w, p = noor, noor.goods()
    assert w.web("get", "/quote")["Location"] == "/cart"
    w.fill((p, 1))
    assert w.web("get", "/quote")["Location"] == "/cart"               # the shop does not take them
    settings(w, quotes=True, sells=False)
    for i in range(4):
        w.fill((p, 1))
        r = w.web("post", "/quote", {"name": "سارة", "phone": "55512345", "attempt": str(uuid4())})
        assert r.status_code == (303 if i < 3 else 422)
    assert "quote" not in w.web("get", "/checkout")["Location"] and "أضف إلى السلة" not in page(w, f"/p/{p.id}")


# ---------- the company's side ----------
def test_settings_are_checked(noor):  # noqa: F811
    w = noor
    other = World("owner@two.test", "Two")
    for bad in ({"wrap_price": "-1"}, {"install_price": "-0.001"}, {"days_ahead": 0}, {"days_ahead": 31}, {"notice_hours": 169}, {"pickup_branches": ["x"]}):
        assert put(w, "shop", bad).status_code == 400, bad
    assert code(put(w, "shop", {"pickup_branches": [other.branch.id]})) == "branch_unknown" and settings(w)["pickup_branches"] == []
    assert settings(w)["suits"] == ["slots", "substitutes"]
    for bad in ({"days": [], "start": "10:00", "end": "11:00"}, {"days": [7], "start": "10:00", "end": "11:00"}, {"days": [1], "start": "11:00", "end": "11:00"}, {"days": [1], "start": "x", "end": "11:00"},
                {"days": [1], "start": "10:00", "end": "11:00", "most": 0}):
        assert w.post("slots", bad).status_code == 400, bad
    s = every_day(w)
    assert code(w.post("slots", {"days": [1], "start": "10:00", "end": "12:00"})) == "name_exists"
    assert put(w, f"orders/slots/{s}", {"end": "09:00"}).status_code == 400 and put(w, f"orders/slots/{s}", {"most": 5}).json()["most"] == 5
    for bad in ({"name_ar": "x", "rows": "سطر واحد"}, {"name_ar": "", "rows": "a\nb"}):
        assert w.c.post(f"{SHOP}/charts", bad, format="json").status_code == 400
    p = w.goods()
    assert put(w, f"shop/products/{p.id}/details", {"min_qty": "-1"}).status_code == 400
    with tenant_context(w.t.id):
        hidden = Product.objects.create(sku="H", name_ar="مخفي")
    assert w.c.get(f"{SHOP}/products/{hidden.id}/details").status_code == 404


def test_who_may_and_other_companies(noor):  # noqa: F811
    from rest_framework.test import APIClient
    w, two = noor, World("owner@two.test", "Two")
    p = w.goods()
    settings(w, quotes=True)
    o = w.order(HOME, (p, 2))
    w.post(f"{o.id}/accept")
    w.fill((p, 1))
    w.web("post", "/quote", {"name": "سارة", "phone": "55512345", "attempt": str(uuid4())})
    slot = every_day(w)
    chart = w.c.post(f"{SHOP}/charts", {"name_ar": "م", "rows": "a|b\n1|2"}, format="json").json()["id"]
    w.c.post(f"{SHOP}/products/{p.id}/photos", {"file": picture()}, format="multipart")
    with tenant_context(w.t.id):
        line, q, photo = o.lines.get().id, QuoteRequest.objects.get().id, Photo.objects.get().id
        a = Customer.objects.create(full_name="أ", phone="96566600001")
        trade.issue(a, w.user)
        key = TradeKey.objects.get().id
    till = client_for(add_member(w.t, "till@noor.test", "cashier", w.branch), w.t)
    changed = {"lines": [{"line": line, "qty": "1"}]}
    answered = {"lines": [{"position": 0, "price": "1"}]}
    # (method, path, body, what the cashier gets): the cashier prepares orders and sells, and changes no settings
    calls = [("post", f"orders/{o.id}/change", changed, 200), ("get", "orders/slots", None, 200), ("post", "orders/slots", {"days": [1], "start": "13:00", "end": "14:00"}, 403), ("patch", f"orders/slots/{slot}", {"most": 1}, 403),
             ("get", "orders/trade", None, 403), ("post", "orders/trade", {"customer": a.id}, 403), ("get", "orders/quotes", None, 200),
             ("get", f"shop/products/{p.id}/details", None, None), ("patch", f"shop/products/{p.id}/details", {"min_qty": "2"}, 403), ("patch", f"shop/photos/{photo}", {"option": ""}, 403),
             ("get", "shop/charts", None, None), ("post", "shop/charts", {"name_ar": "ن", "rows": "a\nb"}, 403), ("patch", f"shop/charts/{chart}", {"name_ar": "ص"}, 403),
             ("delete", f"orders/slots/{slot}", None, 403), ("delete", f"shop/charts/{chart}", None, 403), ("delete", f"orders/trade/{key}", None, 403),
             ("post", f"orders/quotes/{q}/answer", answered, None), ("post", f"orders/quotes/{q}/close", {}, 200)]

    def call(c, method, path, body):
        return getattr(c, method)(f"/api/v1/{path}", body, format="json", HTTP_IDEMPOTENCY_KEY=uuid4().hex)
    for method, path, body, want in calls:
        assert call(APIClient(), method, path, body).status_code in (401, 403), path
        if re.search(r"/\d+", path):
            assert call(two.c, method, path, body).status_code == 404, path           # the owner opens all of them below
        if want == 403:
            assert call(till, method, path, body).status_code == 403, path
    assert call(two.c, "post", "orders/trade", {"customer": a.id}).status_code == 404
    with tenant_context(w.t.id):
        assert (Slot.objects.count(), SizeChart.objects.count(), TradeKey.objects.count(), QuoteRequest.objects.filter(is_open=True).count()) == (1, 1, 1, 1)
        assert Order.objects.get(id=o.id).goods_total == D("5.000")
    for method, path, body, want in calls:
        if want == 200:
            assert call(till, method, path, body).status_code == 200, path
    for method, path, body, _ in calls:
        if "/quotes/" not in path and not path.endswith("/change"):
            assert call(w.c, method, path, body).status_code in (200, 201, 204), (method, path)
    # another branch's requests are not theirs
    assert till.get("/api/v1/orders").json()["counts"]["quotes"] == 0
    far = second_branch(w)
    with tenant_context(w.t.id):
        QuoteRequest.objects.update(branch=far, is_open=True)
    assert till.get("/api/v1/orders").json()["counts"]["quotes"] == 0 and w.c.get("/api/v1/orders").json()["counts"]["quotes"] == 1
    assert till.get("/api/v1/orders/quotes").json()["count"] == 0 and w.c.get("/api/v1/orders/quotes").json()["count"] == 1
    assert call(till, "post", f"orders/quotes/{q}/close", {}).status_code == 404


def test_without_quotations_a_request_can_only_be_closed(noor):  # noqa: F811
    w, p = noor, noor.goods()
    settings(w, quotes=True)
    w.fill((p, 1))
    w.web("post", "/quote", {"name": "سارة", "phone": "55512345", "attempt": str(uuid4())})
    [x] = w.c.get("/api/v1/orders/quotes").json()["results"]
    assert w.post(f"quotes/{x['id']}/answer", {"lines": [{"position": 0, "price": "1"}]}).status_code == 403
    assert w.post(f"quotes/{x['id']}/close").json()["is_open"] is False
    with tenant_context(w.t.id):
        assert not Quotation.objects.exists() and check_books(w.branch.legal_entity) == []
