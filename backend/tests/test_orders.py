"""Orders of the online shop, from the visitor's cart to the money: prices are the server's, goods are held once, and the books agree at every step."""
import html
import re
import threading
import uuid
from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from django.db import connection
from django.test import Client, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounting.services.integrity import check_books
from apps.core.errors import DomainError
from apps.customers.models import Customer
from apps.features.models import CashRule
from apps.identity.models import User
from apps.inventory.models import BundleItem, Product, StockLevel, Supplier
from apps.inventory.services.purchasing import ReceiptLineIn, receive_goods
from apps.orders.models import DeliveryZone, Order
from apps.orders.services import cart, place, work
from apps.pos.models import Invoice
from apps.pos.services import sales
from apps.storefront.models import Shop
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Membership, Tenant
from tests.conftest import add_member, client_for
from tests.test_features import code
from tests.test_storefront import DOMAIN, open_shop, shop_company, visitor
from tests.test_storefront import product as _product

CHECKOUT = dict(ROOT_URLCONF="apps.orders.pages", MIDDLEWARE=["django.middleware.security.SecurityMiddleware", "apps.tenancy.middleware.TenantContextResetMiddleware"])
API = "/api/v1/orders"
HOME = {"how": "delivery", "name": "سارة", "phone": "55512345", "area": "السالمية", "block": "4", "street": "سالم المبارك", "building": "12 الدور 3"}
PICK = {"how": "pickup", "name": "سارة", "phone": "55512345"}


@pytest.fixture(autouse=True)
def _place(settings, tmp_path):
    settings.SHOP_DOMAIN, settings.MEDIA_ROOT = DOMAIN, tmp_path


class World:
    def __init__(self, email="owner@noor.test", name="Noor"):
        self.t, self.c = shop_company(email, name)
        with tenant_context(self.t.id):
            self.user, self.branch = User.objects.get(email=email), Branch.objects.first()
            self.zone = DeliveryZone.objects.create(name_ar="حولي", price=D("1.500"), minimum=D("2"), free_from=D("20"))
        open_shop(self.t, self.c, sells=True, delivers=True)
        self.browser = Client()

    def goods(self, name="قهوة", price="2.500", qty="10", cost="1.000", **kw):
        """On the shelf by a receipt, so the ledger knows its value."""
        p = _product(self.t, name, price, None, **kw)
        if D(qty):
            with tenant_context(self.t.id):
                s, _ = Supplier.objects.get_or_create(name="مورد")
                receive_goods(branch=self.branch, supplier_id=s.id, lines=[ReceiptLineIn(product_id=p.id, qty=D(qty), unit_cost=D(cost))], user=self.user)
        return p

    def web(self, method, path, data=None, **headers):
        with override_settings(**CHECKOUT):
            return getattr(self.browser, method)(path, data, headers={"host": f"{self.t.slug}.{DOMAIN}", **headers})

    def fill(self, *pairs):
        for p, n in pairs:
            r = self.web("post", "/cart", {"add": p.id, "qty": n})
            assert r.status_code == 303, r.content

    def review(self, who):
        who = {**who, "zone": self.zone.id} if who["how"] == "delivery" and "zone" not in who else who
        text = self.web("post", "/checkout", who).content.decode()
        return {k: html.unescape(v) for k, v in re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)">', text)}, text

    def order(self, who, *pairs) -> Order:
        self.fill(*pairs)
        fields, text = self.review(who)
        assert "attempt" in fields, text
        r = self.web("post", "/checkout", {**fields, "confirm": "1"})
        assert r.status_code == 303 and "/o/" in r["Location"], r.content.decode()
        with tenant_context(self.t.id):
            return Order.objects.get(token=r["Location"].rsplit("/", 1)[1])

    def post(self, path, body=None, c=None, key=None):
        return (c or self.c).post(f"{API}/{path}", body or {}, format="json", HTTP_IDEMPOTENCY_KEY=key or uuid.uuid4().hex)

    def shift(self):
        with tenant_context(self.t.id):
            return sales.open_session(self.branch, "0", self.user)

    def level(self, p):
        with tenant_context(self.t.id):
            lv = StockLevel.objects.get(product=p, branch=self.branch, warehouse=None)
            return lv.qty, lv.reserved

    def agree(self):
        """The books, and the shelf: what is reserved is exactly what open orders hold."""
        with tenant_context(self.t.id):
            assert check_books(self.branch.legal_entity) == []
            held = {}
            for o in Order.objects.all():
                for pid, n in o.held:
                    held[o.branch_id, pid] = held.get((o.branch_id, pid), D(0)) + D(n)
            assert {(lv.branch_id, lv.product_id): lv.reserved for lv in StockLevel.objects.filter(reserved__gt=0)} == held


@pytest.fixture
def noor(db):
    return World()


# ---------- from the cart to the money ----------
def test_a_delivered_order_from_beginning_to_end(noor):
    w, p = noor, noor.goods()
    o = w.order(HOME, (p, 2))
    assert (o.status, o.goods_total, o.delivery_price, o.total, o.phone, o.zone_name) == ("new", D("5.000"), D("1.500"), D("6.500"), "96555512345", "حولي")
    assert w.level(p) == (10, 2) and w.web("get", "/cart").content.decode().count('class="line"') == 0
    with tenant_context(w.t.id):
        assert not Invoice.objects.exists() and not Customer.objects.exists()          # a visitor writes an order and nothing else
    w.agree()
    page = w.web("get", f"/o/{o.token}").content.decode()
    assert o.number in page and "بانتظار قبول المتجر" in page
    assert [x["id"] for x in w.c.get(API).json()["results"]] == [o.id]
    assert w.post(f"{o.id}/accept").json()["status"] == "preparing" and w.post(f"{o.id}/ready").json()["status"] == "ready"
    assert code(w.post(f"{o.id}/leave", {"driver": "علي"})) == "no_open_session" and w.level(p) == (10, 2)      # nothing half done
    w.shift()
    assert code(w.post(f"{o.id}/leave", {})) == "order_driver"
    r = w.post(f"{o.id}/leave", {"driver": "علي"})
    assert r.status_code == 200 and (r.json()["status"], r.json()["balance"]) == ("out", "6.500")
    assert w.level(p) == (8, 0)
    w.agree()
    with tenant_context(w.t.id):
        inv = Invoice.objects.get()
        assert (inv.total, inv.note, inv.customer.phone, inv.customer.full_name) == (D("6.500"), o.number, "96555512345", "سارة")
        assert not inv.payments.exists()
    assert code(w.post(f"{o.id}/paid", {"payments": [{"method": "cash", "amount": "6.000"}]})) == "order_not_paid"
    assert code(w.post(f"{o.id}/paid", {"payments": [{"method": "cash", "amount": "7.000"}]})) == "overpayment"
    assert code(w.post(f"{o.id}/paid", {})) == "payment_empty"
    r = w.post(f"{o.id}/paid", {"payments": [{"method": "cash", "amount": "6.500"}]})
    assert r.json()["status"] == "done"
    w.agree()
    with tenant_context(w.t.id):
        assert [x.amount for x in inv.payments.all()] == [D("6.500")]
    assert inv.number in w.web("get", f"/en/o/{o.token}").content.decode()


def test_collected_from_the_branch(noor):
    w, p = noor, noor.goods()
    o = w.order(PICK, (p, 1))
    assert o.delivery_price == 0 and o.area == ""
    w.shift()
    r = w.post(f"{o.id}/leave", {"payments": [{"method": "cash", "amount": "2.500"}]})       # straight away: a small shop has no steps
    assert r.json()["status"] == "done" and w.level(p) == (9, 0)
    w.agree()
    # not paid in full is an ordinary credit sale: only for who may give credit
    o = w.order(PICK, (p, 1))
    till = client_for(add_member(w.t, "till@noor.test", "cashier", w.branch), w.t)
    assert code(w.post(f"{o.id}/leave", {"payments": [{"method": "cash", "amount": "1.000"}]}, till)) == "credit_sale_forbidden"
    assert w.level(p) == (9, 1)


def test_refused_at_the_door(noor):
    w, p = noor, noor.goods()
    o = w.order(HOME, (p, 3))
    w.shift()
    assert code(w.post(f"{o.id}/refused", {"reason": "x"})) == "order_state"
    w.post(f"{o.id}/leave", {"driver": "علي"})
    r = w.post(f"{o.id}/refused", {"reason": "العميل لم يرد"})
    assert r.json()["status"] == "refused" and w.level(p) == (10, 0)
    w.agree()
    with tenant_context(w.t.id):
        inv = Invoice.objects.get()
        assert sales.invoice_state(inv)["balance"] == 0 and inv.credit_notes.get().total == D("9.000")
    assert code(w.post(f"{o.id}/paid", {"payments": [{"method": "cash", "amount": "9.000"}]})) == "order_state"


def test_part_of_it_refused_is_a_return_on_the_invoice(noor):
    w, p = noor, noor.goods()
    o = w.order(HOME, (p, 2))
    w.shift()
    w.post(f"{o.id}/leave", {"driver": "علي"})
    with tenant_context(w.t.id):
        inv = Invoice.objects.get()
        ln = inv.lines.get(product=p)
        sales.credit_note(inv, lines=[(ln.id, D("2.500"), 1)], reason="قطعة واحدة", refund=None, user=w.user)
    assert w.post(f"{o.id}/paid", {"payments": [{"method": "cash", "amount": "4.000"}]}).json()["status"] == "done"
    assert w.level(p) == (9, 0)
    w.agree()


def test_money_already_collected_on_the_invoice_is_not_taken_twice_or_forgotten(noor):
    w, p = noor, noor.goods()
    w.shift()
    a, b = w.order(HOME, (p, 1)), w.order(HOME, (p, 1))
    for o in (a, b):
        w.post(f"{o.id}/leave", {"driver": "علي"})
    with tenant_context(w.t.id):
        for o in (a, b):
            sales.collect(Order.objects.get(id=o.id).invoice, [sales.PaymentIn("cash", D("4.000"))], user=w.user)
    assert code(w.post(f"{a.id}/refused", {"reason": "x"})) == "order_partly_paid"
    assert code(w.post(f"{a.id}/paid", {"payments": [{"method": "cash", "amount": "4.000"}]})) == "overpayment"
    assert w.post(f"{a.id}/paid").json()["status"] == "done"
    w.agree()


# ---------- the price ----------
def test_a_changed_price_is_never_charged_unseen(noor):
    w, p = noor, noor.goods()
    w.fill((p, 2))
    fields, _ = w.review(HOME)
    assert fields["total"] == "6.500"
    r = w.web("post", "/checkout", {**fields, "total": "0.100", "confirm": "1"})                 # made up by the visitor
    assert r.status_code == 200 and "6.500" in r.content.decode()
    with tenant_context(w.t.id):
        Product.objects.filter(id=p.id).update(sale_price=D("3.000"))
    r = w.web("post", "/checkout", {**fields, "confirm": "1"})
    assert r.status_code == 200 and "7.500" in r.content.decode() and "تغيّر السعر" in r.content.decode()
    with tenant_context(w.t.id):
        assert not Order.objects.exists()
    o = w.order(HOME)
    assert o.total == D("7.500")
    with tenant_context(w.t.id):
        Product.objects.filter(id=p.id).update(sale_price=D("9.000"))
    w.shift()
    assert w.post(f"{o.id}/leave", {"driver": "علي"}).json()["balance"] == "7.500"               # and what was promised stays


def test_zones(noor):
    w, p = noor, noor.goods(price="1.000", qty="50")
    w.fill((p, 1))
    assert "أقل من الحد الأدنى" in w.review(HOME)[1]
    assert "اختر منطقة التوصيل" in w.review({**HOME, "zone": ""})[1] and "اختر منطقة التوصيل" in w.review({**HOME, "zone": 999999})[1]
    w.fill((p, 19))
    fields, text = w.review(HOME)
    assert fields["total"] == "20.000" and "مجاني" in text
    other = World("o@other.test", "Other")
    assert "attempt" not in w.review({**HOME, "zone": other.zone.id})[0]        # another shop's zone is no zone here
    with tenant_context(w.t.id):
        DeliveryZone.objects.update(is_active=False)
    text = w.web("get", "/checkout").content.decode()
    assert 'value="pickup"' in text and 'value="delivery"' not in text
    assert "attempt" not in w.review(HOME)[0]


def test_how_much_may_be_paid_at_the_door(noor):
    w, p = noor, noor.goods()
    w.c.patch("/api/v1/shop", {"cod_max": "6.000"}, format="json")
    w.fill((p, 2))
    assert "أكبر من المسموح" in w.review(HOME)[1] and "attempt" in w.review(PICK)[0]
    w.c.patch("/api/v1/shop", {"cod_max": None}, format="json")
    assert "attempt" in w.review(HOME)[0]
    from apps.features.services.resolve import resolve
    with tenant_context(w.t.id):
        CashRule.objects.create(activity=resolve(w.t.id, w.branch.id).activity, mode="whole", amount=D("6"), starts_on=date(2026, 1, 1), is_active=True)
    assert "أكبر من المسموح" in w.review(HOME)[1]


@pytest.mark.parametrize("bad", [{"name": ""}, {"phone": "12"}, {"phone": ""}, {"how": "drone"}, {"area": ""}, {"building": "x" * 81}, {"zone": "1; drop"}, {"name": "x" * 81}])
def test_wrong_details_are_asked_again(noor, bad):
    w = noor
    w.fill((w.goods(), 1))
    r = w.web("post", "/checkout", {**HOME, "zone": w.zone.id, **bad, "confirm": "1", "total": "4.000", "attempt": uuid.uuid4()})
    assert r.status_code == 422 and 'role="alert"' in r.content.decode()
    with tenant_context(w.t.id):
        assert not Order.objects.exists()


# ---------- what may be ordered ----------
def test_a_cart_is_not_believed(noor):
    w, p = noor, noor.goods()
    other = World("o@other.test", "Other")
    theirs, hidden = other.goods("غريب"), w.goods("مخفي", listed=False)
    smoke, ask, free = w.goods("تبغ", restricted="tobacco"), w.goods("بالاتفاق", open_price=True), w.goods("صفر", "0.000")
    for bad in (theirs, hidden, smoke, ask, free):
        w.browser.cookies.clear()
        w.fill((p, 1), (bad, 1))
        text = w.web("get", "/cart").content.decode()
        assert ("سعر هذا المنتج عند الطلب" if bad is ask else "لم يعد متاحًا") in text and "/checkout" not in text, bad.name_ar
        assert "غريب" not in text
        with tenant_context(w.t.id), pytest.raises(DomainError):
            place.place(Shop.objects.select_related("tenant", "branch").get(), wanted={p.id: D(1), bad.id: D(1)}, who={**PICK}, attempt=uuid.uuid4(), seen_total=D("2.500"), lang="ar")
    for text in ("", "x", "1", "1-0", "1--5", "1-1e5", "0-1", "-1-1", "1-99999999", "1-1.2345", "9" * 30 + "-1", "1-²", "٣-1"):
        assert cart.read(text) == {}, text
    assert len(cart.read("_".join(f"{i}-1" for i in range(1, 100)))) == cart.MOST_LINES
    w.browser.cookies.clear()
    for n in ("-1", "0", "abc", "1e3"):
        w.fill((p, n))
    assert 'class="line"' not in w.web("get", "/cart").content.decode()
    w.fill((p, "1.5"))
    assert "غير مقبولة" in w.web("get", "/cart").content.decode()


def test_sizes_sets_and_the_last_pieces(noor):
    w = noor
    shirt = _product(w.t, "قميص", None, qty=None, type="variable")
    m = w.goods("قميص M", "6.000", "2", listed=False, parent=shirt, attributes={"size": "M"})
    cup = w.goods("كوب", "1.000", "7")
    box = _product(w.t, "طقم", "3.000", None, type="bundle")
    with tenant_context(w.t.id):
        BundleItem.objects.create(bundle=box, component=cup, qty=3)
    w.fill((shirt, 1))
    assert "لم يعد متاحًا" in w.web("get", "/cart").content.decode()             # a model is not a product
    w.browser.cookies.clear()
    w.fill((box, 2), (cup, 2))
    assert "غير متوفرة" in w.web("get", "/cart").content.decode()                # 6 + 2 of 7
    w.browser.cookies.clear()
    o = w.order(PICK, (m, 2), (box, 2), (cup, 1))
    assert o.total == D("19.000") and w.level(cup) == (7, 7) and w.level(m) == (2, 2)
    w.agree()
    text = visitor(w.t, f"/p/{shirt.id}").content.decode()
    assert 'class="state out"' in text and 'action="/cart"' not in text          # nobody else is offered them
    w.shift()
    with tenant_context(w.t.id):                                                 # nor may the till sell them
        with pytest.raises(DomainError):
            sales.checkout(sales.CheckoutIn(branch=w.branch, lines=[sales.LineIn(product_id=cup.id)], payments=[sales.PaymentIn("cash", D(1))]), user=w.user, membership=Membership.objects.get(user=w.user))
    assert w.post(f"{o.id}/leave", {"payments": [{"method": "cash", "amount": "19.000"}]}).json()["status"] == "done"
    assert w.level(cup) == (0, 0)
    w.agree()


def test_kept_back_pieces_are_not_promised(noor):
    w, p = noor, noor.goods(qty="5")
    w.c.patch("/api/v1/shop", {"keep_back": 2}, format="json")
    w.fill((p, 4))
    assert "غير متوفرة" in w.web("get", "/cart").content.decode()


def test_pieces_with_a_number_are_named_when_they_leave(noor):
    w = noor
    p = _product(w.t, "هاتف", "90.000", None, track_serial=True)
    from apps.inventory.services import stock
    with tenant_context(w.t.id):
        stock.receive(branch_id=w.branch.id, product_id=p.id, qty=D(2), unit_cost=D(50), serials=["AAA111", "BBB222"])
    o = w.order(HOME, (p, 1))
    w.shift()
    line = w.c.get(f"{API}/{o.id}").json()["lines"][0]
    assert line["serials"] is True and w.post(f"{o.id}/leave", {"driver": "علي"}).status_code == 422
    assert w.level(p) == (2, 1)
    assert w.post(f"{o.id}/leave", {"driver": "علي", "pieces": [{"line": line["id"], "serials": ["BBB222"]}]}).status_code == 200
    with tenant_context(w.t.id):
        assert [s["serial"] for s in Invoice.objects.get().lines.get(product=p).serials] == ["BBB222"]


# ---------- once, and not without end ----------
def test_pressing_twice_makes_one_order(noor):
    w, p = noor, noor.goods()
    w.fill((p, 1))
    fields, _ = w.review(PICK)
    jar = dict(w.browser.cookies)
    a = w.web("post", "/checkout", {**fields, "confirm": "1"})["Location"]
    b = w.web("post", "/checkout", {**fields, "confirm": "1"})["Location"]        # the cart is empty by now
    w.browser.cookies.update(jar)
    w.fill((p, 1))
    c = w.web("post", "/checkout", {**fields, "confirm": "1"})["Location"]
    assert a == b == c and w.level(p)[1] == 1


def test_steps_are_done_once(noor):
    w, p = noor, noor.goods()
    o = w.order(HOME, (p, 1))
    w.shift()
    key = uuid.uuid4().hex
    a, b = (w.post(f"{o.id}/leave", {"driver": "علي"}, key=key) for _ in range(2))
    assert a.json() == b.json() and code(w.post(f"{o.id}/leave", {"driver": "علي"})) == "order_state"
    assert w.c.post(f"{API}/{o.id}/paid", {}, format="json").status_code == 422      # no Idempotency-Key
    with tenant_context(w.t.id):
        assert Invoice.objects.count() == 1


def test_one_visitor_cannot_hold_everything(noor):
    w, p = noor, noor.goods()
    for _ in range(3):
        w.order(PICK, (p, 1))
    w.fill((p, 1))
    fields, _ = w.review(PICK)
    r = w.web("post", "/checkout", {**fields, "confirm": "1"})
    assert r.status_code == 422 and "طلبات سابقة" in r.content.decode() and w.level(p)[1] == 3


def test_orders_are_counted_by_address(noor, settings):
    w, p = noor, noor.goods()
    settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "DEFAULT_THROTTLE_RATES": {**settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"], "shop_order": "2/hour"}}
    from apps.core.throttling import AtomicScopedRateThrottle
    before, AtomicScopedRateThrottle.THROTTLE_RATES = AtomicScopedRateThrottle.THROTTLE_RATES, settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
    try:
        w.order(PICK, (p, 1))
        w.order(PICK, (p, 1))
        w.fill((p, 1))
        assert w.web("post", "/checkout", {**w.review(PICK)[0], "confirm": "1"}).status_code == 429
    finally:
        AtomicScopedRateThrottle.THROTTLE_RATES = before


def test_cancelling_and_running_out_of_time(noor):
    w, p = noor, noor.goods()
    a, b, c, d = (w.order({**PICK, "phone": f"5551234{i}"}, (p, 1)) for i in range(4))
    assert w.web("post", f"/o/{a.token}").status_code == 303 and w.level(p) == (10, 3)
    assert "ملغي" in w.web("get", f"/o/{a.token}").content.decode()
    w.post(f"{b.id}/accept")
    r = w.web("post", f"/o/{b.token}")
    assert "بدأ المتجر" in r.content.decode() and w.level(p) == (10, 3)           # too late for the customer, not for the shop
    assert w.post(f"{b.id}/cancel", {}).status_code == 400 and w.post(f"{b.id}/cancel", {"reason": "نفد"}).json()["status"] == "cancelled"
    assert "نفد" in w.web("get", f"/o/{b.token}").content.decode()
    w.post(f"{c.id}/accept")
    assert work.expire() == 0 and work.expire(timezone.now() + timedelta(hours=49)) == 1      # d waited; c is being prepared
    with tenant_context(w.t.id):
        d.refresh_from_db()
        assert (d.status, d.ended_by) == ("cancelled", "time")
    assert w.level(p) == (10, 1)
    w.agree()


@pytest.mark.django_db(transaction=True)
def test_the_last_piece_is_sold_once(settings):
    """Two visitors and the till reach for it together."""
    w = World()
    p = w.goods(qty="1")
    w.shift()
    barrier, got = threading.Barrier(5), []

    def run(how, i):
        try:
            with tenant_context(w.t.id):
                shop = Shop.objects.select_related("tenant", "branch").get()
                m = Membership.objects.get(user=w.user)
                barrier.wait()
                if how == "web":
                    place.place(shop, wanted={p.id: D(1)}, who={**PICK, "phone": f"9655551234{i}"}, attempt=uuid.uuid4(), seen_total=D("2.500"), lang="ar")
                else:
                    sales.checkout(sales.CheckoutIn(branch=w.branch, lines=[sales.LineIn(product_id=p.id)], payments=[sales.PaymentIn("cash", D("2.500"))]), user=w.user, membership=m)
            got.append("ok")
        except DomainError as exc:
            got.append(exc.code)
        except Exception as exc:  # noqa: BLE001
            got.append(repr(exc))
        finally:
            connection.close()
    ts = [threading.Thread(target=run, args=("web" if i < 3 else "till", i)) for i in range(5)]
    [t.start() for t in ts]
    [t.join(30) for t in ts]
    assert got.count("ok") == 1 and set(got) <= {"ok", "order_changed", "stock_insufficient"}, got
    w.agree()


@pytest.mark.django_db(transaction=True)
def test_two_people_press_together(settings):
    """Sent and cancelled at once: one of them happens."""
    w = World()
    p = w.goods(qty="5")
    w.shift()
    for _ in range(4):
        o = w.order(HOME, (p, 1))
        barrier, got = threading.Barrier(3), []

        def run(what):
            c = client_for(w.user, w.t)
            barrier.wait()
            r = w.post(f"{o.id}/{what}", {"leave": {"driver": "علي"}, "cancel": {"reason": "x"}}[what], c)
            got.append(r.status_code)
            connection.close()
        ts = [threading.Thread(target=run, args=(x,)) for x in ("leave", "cancel", "leave")]
        [t.start() for t in ts]
        [t.join(30) for t in ts]
        assert sorted(got) == [200, 409, 409], got
        w.agree()


# ---------- who may ----------
def test_permissions_and_other_companies(noor):
    w, p = noor, noor.goods()
    o = w.order(HOME, (p, 1))
    calls = [("get", "", None), ("get", f"/{o.id}", None), ("get", "/zones", None), ("post", "/zones", {"name_ar": "س", "price": "1"}), ("patch", f"/zones/{w.zone.id}", {"price": "0"}), ("delete", f"/zones/{w.zone.id}", None),
             ("post", f"/{o.id}/accept", {}), ("post", f"/{o.id}/ready", {}), ("post", f"/{o.id}/leave", {"driver": "x"}), ("post", f"/{o.id}/paid", {}), ("post", f"/{o.id}/refused", {"reason": "x"}), ("post", f"/{o.id}/cancel", {"reason": "x"})]

    def call(c, m, path, body, **kw):
        return getattr(c, m)(API + path, body, format="json", HTTP_IDEMPOTENCY_KEY=uuid.uuid4().hex, **kw)
    assert w.c.get(f"{API}/{o.id}").status_code == 200 and w.c.get(f"{API}/zones").json()[0]["id"] == w.zone.id      # the owner can
    helper = client_for(add_member(w.t, "h@noor.test", "service_provider", w.branch), w.t)
    other = World("o@other.test", "Other")
    theirs = client_for(User.objects.get(email="o@other.test"), w.t)
    for m, path, body in calls:
        assert call(APIClient(), m, path, body, headers={"X-Tenant": str(w.t.id)}).status_code in (401, 403), path
        assert call(helper, m, path, body).status_code == 403, path
        assert call(theirs, m, path, body).status_code == 403, path
        if re.search(r"\d", path):
            assert call(other.c, m, path, body).status_code == 404, path
    assert other.c.get(API).json()["results"] == [] and other.web("get", f"/o/{o.token}").status_code == 404     # nor on another shop's address
    till, store = (client_for(add_member(w.t, f"{r}@noor.test", r, w.branch), w.t) for r in ("cashier", "inventory_officer"))
    for c, refused in ((till, {3, 4, 5, 10}), (store, {3, 4, 5, 8, 9, 10})):
        for i in refused:
            assert call(c, *calls[i]).status_code == 403, calls[i]
    with tenant_context(w.t.id):
        o.refresh_from_db()
        w.zone.refresh_from_db()
        assert o.status == "new" and w.zone.price == D("1.500")
    assert call(store, *calls[6]).status_code == 200


def test_another_branch(noor):
    w, p = noor, noor.goods()
    o = w.order(PICK, (p, 1))
    with tenant_context(w.t.id):
        b2 = Branch.objects.create(name_ar="ثاني", name_en="Second", legal_entity=w.branch.legal_entity, business_type="retail", code="B2")
    c = client_for(add_member(w.t, "b2@noor.test", "branch_manager", b2), w.t)
    assert c.get(API).json()["count"] == 0 and c.get(f"{API}/{o.id}").status_code == 404 and w.post(f"{o.id}/accept", c=c).status_code == 404
    mine = client_for(add_member(w.t, "b1@noor.test", "branch_manager", w.branch), w.t)
    assert mine.get(API).json()["count"] == 1 and w.post(f"{o.id}/accept", c=mine).status_code == 200


def test_zones_are_checked(noor):
    w = noor
    for bad in ({"price": "-1"}, {"minimum": "-1"}, {"price": "x"}, {"name_ar": ""}):
        assert w.post("zones", {"name_ar": "س", "price": "1", **bad}).status_code == 400, bad
    assert code(w.post("zones", {"name_ar": "حولي", "price": "1"})) == "name_exists"
    z = w.post("zones", {"name_ar": "الجهراء", "price": "3"}).json()
    assert w.c.patch(f"{API}/zones/{z['id']}", {"price": "2.750"}, format="json").json()["price"] == "2.750"
    assert w.c.delete(f"{API}/zones/{z['id']}").status_code == 204
    assert code(w.c.patch("/api/v1/shop", {"pickup": False, "delivers": False}, format="json")) == "shop_no_way"


# ---------- the pages themselves ----------
def test_forms_come_from_the_shop_only(noor):
    w, p = noor, noor.goods()
    for origin in ("https://evil.test", "null", f"http://other.{DOMAIN}"):
        assert w.web("post", "/cart", {"add": p.id}, origin=origin).status_code == 403
    r = w.web("post", "/cart", {"add": p.id}, origin=f"http://{w.t.slug}.{DOMAIN}")
    c = r.cookies["cart"]
    assert r.status_code == 303 and c["httponly"] and c["samesite"] == "Lax" and not c["domain"]
    r = w.web("get", "/checkout")
    csp = r["Content-Security-Policy"]
    assert r["Cache-Control"] == "no-store" and "form-action 'self'" in csp and "frame-ancestors 'none'" in csp and "<script" not in r.content.decode() and 'content="noindex"' in r.content.decode()
    css = re.search(r'href="(/cart/\w+\.css)"', r.content.decode())[1]
    assert w.web("get", css).status_code == 200 and "/_t/" not in r.content.decode()                  # no theme's style here


def test_what_a_visitor_types_is_text(noor):
    w, p = noor, noor.goods()
    o = w.order({**HOME, "name": "<b>x</b>", "note": '"><script>alert(1)</script>'}, (p, 1))
    assert o.name == "<b>x</b>" and "<b>x</b>" not in w.web("get", f"/o/{o.token}").content.decode()
    w.fill((p, 1))
    assert "<script" not in w.review({**HOME, "note": "<script>alert(1)</script>"})[1]


def test_a_shop_that_does_not_sell(noor):
    w, p = noor, noor.goods()
    assert 'action="/cart"' in visitor(w.t, f"/p/{p.id}").content.decode()
    w.fill((p, 1))
    fields, _ = w.review(PICK)
    for stop, back in ((lambda: w.c.patch("/api/v1/shop", {"sells": False}, format="json"), lambda: w.c.patch("/api/v1/shop", {"sells": True}, format="json")),
                       (lambda: Tenant.objects.filter(id=w.t.id).update(status="read_only"), None)):
        stop()
        assert 'action="/cart"' not in visitor(w.t, f"/p/{p.id}").content.decode() and visitor(w.t, "/").status_code == 200
        assert w.web("post", "/checkout", {**fields, "confirm": "1"})["Location"] == "/cart"
        assert "لا يستقبل طلبات" in w.web("get", "/cart").content.decode()
        if back:
            back()
    with tenant_context(w.t.id):
        assert not Order.objects.exists()


def test_the_checkout_runs_on_settings_of_its_own():
    import os
    import subprocess
    import sys
    r = subprocess.run([sys.executable, "-c", "import django; django.setup()\nfrom django.conf import settings as s\nassert not [m for m in s.MIDDLEWARE if 'session' in m.lower() or 'auth' in m.lower()]\n"
                        "from django.urls import get_resolver\nprint(sorted({str(p.pattern).split('/')[0] for p in get_resolver().url_patterns}))\n"
                        "from django.db import connection\nc = connection.cursor()\nc.execute('show default_transaction_read_only')\nprint(c.fetchone()[0])"],
                       env={**os.environ, "QASSA_SHOP_DOMAIN": DOMAIN, "DJANGO_SETTINGS_MODULE": "qassa.checkout_settings", "POSTGRES_DB": "postgres"}, capture_output=True, text=True, timeout=60)
    assert r.stdout.split("\n")[:2] == ["['cart', 'checkout', 'en', 'healthz', 'o', 'quote', 'trade']", "off"], r.stderr


# ---------- around it ----------
def test_a_customer_who_leaves_takes_their_orders_details(noor):
    from apps.customers.services.erase import erase
    w, p = noor, noor.goods()
    done, waiting = w.order(PICK, (p, 1)), w.order(HOME, (p, 1))
    w.shift()
    w.post(f"{done.id}/leave", {"payments": [{"method": "cash", "amount": "2.500"}]})
    with tenant_context(w.t.id):
        erase(Customer.objects.get(phone="96555512345"))
        for o in Order.objects.all():
            assert (o.phone, o.area, o.building) == ("", "", "") and o.name != "سارة"
        assert Order.objects.get(id=waiting.id).status == "cancelled"
    assert w.level(p) == (9, 0)


def test_the_shop_is_told(noor):
    from apps.features.models import Feature, FeatureGrant, TenantFeature
    from apps.notifications import alerts
    from apps.notifications.models import Alert
    w, p = noor, noor.goods()
    o = w.order(PICK, (p, 1))
    with tenant_context(w.t.id):
        app = Feature.objects.get(code="management_app")
        FeatureGrant.objects.create(tenant=w.t, feature=app, starts_at=timezone.now())
        TenantFeature.objects.update_or_create(tenant=w.t, feature=app, defaults={"enabled": True})
    alerts.scan()
    with tenant_context(w.t.id):
        a = Alert.objects.get(kind="order.new")
        assert a.data["number"] == o.number and a.settled_at is None
    w.post(f"{o.id}/accept")
    alerts.scan()
    with tenant_context(w.t.id):
        assert Alert.objects.get(kind="order.new").settled_at is not None
