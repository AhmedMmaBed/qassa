"""The cart, the checkout and a customer's order page: a service of its own (qassa/checkout_settings.py), apart from the one that runs themes.
It may write, so no theme is rendered here and no theme's style is used: nothing a designer uploads can hide a price or read an address.

No sign-in. A form is only taken from the shop's own pages (`_ours`), the cart's cookie is not sent along from other sites, and an order is
opened by its token alone. Pages work without any script."""
import hashlib
import re
import uuid
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode, urlsplit

from django.db.models import Q
from django.http import HttpResponse, HttpResponseRedirect
from django.template.loader import render_to_string
from django.urls import path
from django.utils import translation
from django.views.decorators.http import require_http_methods, require_safe
from rest_framework import serializers

from apps.core.errors import DomainError
from apps.core.money import qty_text
from apps.core.throttling import AtomicScopedRateThrottle
from apps.customers.services.phone import normalize_phone
from apps.inventory.services.pricing import Pricer
from apps.orders.models import Order
from apps.orders.services import cart, place, quotes, slots, trade, work
from apps.orders.texts import TEXTS
from apps.storefront.pages import Page, _plain, healthz, shop_page
from apps.storefront.services import visit
from apps.themes.services.engine import OWN_PATH

CSS = (Path(__file__).parent / "checkout.css").read_text()
CSS_PATH = f"/cart/{hashlib.sha256(CSS.encode()).hexdigest()[:12]}.css"
SHEET = 40          # products on a page of the trade list
ADDRESS = ("area", "block", "street", "building")


class Checkout(Page):
    def __init__(self, request, shop, lang, preview=None):
        super().__init__(request, shop, lang)
        self.w = TEXTS[lang]
        self.wanted = cart.read(request.COOKIES.get(cart.COOKIE, ""))
        self.customer = trade.holder(request.COOKIES.get(trade.COOKIE, ""))

    def page(self, template, data, *, title, where="/cart", status=200):
        with translation.override("en"):          # 6.500 and never 6,500: an amount reads the same in both languages, and the form sends it back
            body = render_to_string(f"orders/{template}.html", {**data, "w": self.w, "base": self.base, "shop_name": self.name, "title": title, "lang": self.lang, "customer": self.customer, "trade": self.customer is not None or self.shop.hide_prices,
                                                                 "other_url": ("" if self.lang == "en" else "/en") + (data.get("here") or where), "whatsapp": visit.whatsapp(self.shop, data.get("say", ""))})
        r = self.frame(body, title=title, where=where, index=False, css=[CSS_PATH], status=status)
        r["Cache-Control"] = "no-store"
        return r

    def go(self, where, wanted=None, *, back=""):
        """back: a whole path of this shop, already checked, in place of `where`."""
        r = HttpResponseRedirect(back or self.base + where)
        r.status_code = 303
        r["Cache-Control"] = "no-store"
        if wanted:
            self.keep(r, cart.COOKIE, cart.write(wanted), 7)
        elif wanted is not None:
            r.delete_cookie(cart.COOKIE, samesite="Lax")
        return r

    def keep(self, r, name, value, days):
        r.set_cookie(name, value, max_age=days * 86400, httponly=True, samesite="Lax", secure=self.request.is_secure())

    def rows(self, rows):
        """For showing: names in the visitor's language, and never how many are left."""
        return [{"id": r.product_id, "name": self.goods.name(r.product) if r.product else self.w["removed"], "options": " / ".join(str(x) for x in r.product.attributes.values()) if r.product and r.product.parent_id else "",
                 "qty": qty_text(r.qty), "price": r.price, "total": r.total, "priced": r.price > 0, "problem": self.w[f"p_{r.problem}"].replace("#", qty_text(r.least)) if r.problem else "", "ask": r.problem == "ask",
                 "step": "0.25" if r.product and r.product.base_unit_id and r.product.base_unit.decimals > 1 else "1"} for r in rows]

    def why(self, exc) -> str:
        return self.w.get(f"e_{exc.code}", self.w["e_other"])


def _ours(request) -> bool:
    """Browsers say where a form was sent from. Not said: the cart's SameSite cookie is what stops other sites."""
    origin = request.headers.get("Origin")
    return origin is None or urlsplit(origin).netloc == request.get_host()


def _often(request, scope) -> bool:
    return not AtomicScopedRateThrottle().allow_request(request, SimpleNamespace(throttle_scope=scope))


def checkout_page(view):
    def guarded(page, **kwargs):
        if page.request.method == "POST":
            if not _ours(page.request):
                return _plain("—", 403)
            if _often(page.request, "shop_form"):
                return page.page("message", {"message": page.w["e_many"]}, title=page.w["cart"], status=429)
        return view(page, **kwargs)
    return shop_page(guarded, require_http_methods(["GET", "HEAD", "POST"]), Checkout)


def _stuck(rows, places) -> bool:
    """Something in the cart keeps it from being ordered. What is missing here may be had at another branch, so that is decided once one is chosen."""
    return any(r.problem and (r.problem != "stock" or len(places) < 2) for r in rows)


def _places(page) -> list:
    return visit.points(page.shop) if page.shop.pickup else []


# ---------- the cart ----------
@checkout_page
def basket(page):
    form, wanted = page.request.POST, dict(page.wanted)
    if page.request.method == "POST":
        if "sheet" in form:       # the trade list: many products at once, a quantity for each
            for k in form:
                if re.fullmatch(r"q[1-9]\d{0,14}", k) and (qty := cart.quantity(form[k])) > 0 and (int(k[1:]) in wanted or len(wanted) < cart.MOST_LINES):
                    wanted[int(k[1:])] = qty
        elif add := form.get("add", ""):
            qty = cart.quantity(form.get("qty", "1"))
            if add.isascii() and add.isdigit() and len(add) < 15 and qty > 0 and (int(add) in wanted or len(wanted) < cart.MOST_LINES):
                wanted[int(add)] = min(wanted.get(int(add), cart.ZERO) + qty, 99999)
                if OWN_PATH.fullmatch(back := form.get("back", "")) and len(back) < 300:      # a card's button: stay where the visitor is, next to a word that it was added
                    return page.go("", wanted, back=f"{back}#added-{int(add)}")
        else:
            wanted = {pid: cart.quantity(form.get(f"q{pid}", "0")) for pid in wanted if form.get("remove") != str(pid)}
        return page.go("/cart", {pid: q for pid, q in wanted.items() if q > 0})
    rows, sells, asks = cart.price(page.shop, wanted, page.customer), visit.selling(page.shop), visit.quoting(page.shop)
    return page.page("cart", {"rows": page.rows(rows), "total": cart.total(rows), "ready": bool(rows) and sells and not _stuck(rows, _places(page)),
                              "may_ask": asks and bool(quotes.askable(rows)), "shut": "" if sells or asks else page.w["e_order_shut"]}, title=page.w["cart"])


# ---------- the checkout: who and where, then the whole price, then the order ----------
class Caller(serializers.Serializer):
    name = serializers.CharField(min_length=2, max_length=80)
    phone = serializers.CharField(max_length=20)
    note = serializers.CharField(max_length=300, allow_blank=True, default="")

    def validate_phone(self, v):
        try:
            return normalize_phone(v)
        except DomainError:
            raise serializers.ValidationError("phone")


class Who(Caller):
    how = serializers.ChoiceField(choices=Order.How.choices)
    zone = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=2 ** 62)
    area = serializers.CharField(max_length=60, allow_blank=True, default="")
    block = serializers.CharField(max_length=20, allow_blank=True, default="")
    street = serializers.CharField(max_length=80, allow_blank=True, default="")
    building = serializers.CharField(max_length=80, allow_blank=True, default="")
    branch = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=2 ** 62)
    slot = serializers.CharField(max_length=40, allow_blank=True, default="")
    gift = serializers.BooleanField(default=False)
    gift_message = serializers.CharField(max_length=200, allow_blank=True, default="")
    install = serializers.BooleanField(default=False)
    missing = serializers.ChoiceField(choices=Order.Missing.choices, allow_blank=True, default="")

    def validate(self, d):
        if d["how"] == Order.How.DELIVERY and (empty := [f for f in ADDRESS if not d[f]]):
            raise serializers.ValidationError({f: "needed" for f in empty})
        return d


@checkout_page
def checkout(page):
    form = page.request.POST
    if not page.wanted:
        # a second press after the first one worked: the cart is gone, the order is there
        done = Order.objects.filter(attempt=_uuid(form.get("attempt"))).first() if form.get("attempt") else None
        return page.go(f"/o/{done.token}") if done else page.go("/cart")
    ways = place.ways(page.shop) if visit.selling(page.shop) else []
    rows, places = cart.price(page.shop, page.wanted, page.customer), _places(page)
    if not ways or _stuck(rows, places):
        return page.go("/cart")
    shop, times = page.shop, slots.choices(page.shop) if "delivery" in ways else []
    extras = {"gift": shop.gift_wrap, "wrap_price": shop.wrap_price, "install": "delivery" in ways and place.installable(rows), "install_price": shop.install_price, "missing": shop.substitutes}

    def ask(values, error="", wrong=(), status=200):
        z = [{"id": x.id, "name": (page.lang == "en" and x.name_en) or x.name_ar, "price": x.price, "minimum": x.minimum, "free_from": x.free_from} for x in place.zones()] if "delivery" in ways else []
        return page.page("checkout", {"ways": ways, "zones": z, "places": [{"id": b.id, "name": visit.where(shop, b, page.lang)} for b in places] if len(places) > 1 else [], "x": extras,
                                      "times": [{"id": c.value, "name": _when(page, c.day, c.slot.start, c.slot.end)} for c in times], "no_time": "delivery" in ways and not times and slots.used(), "v": values, "error": error, "wrong": wrong, "goods": cart.total(rows)}, title=page.w["checkout"], where="/checkout", status=status)
    if page.request.method != "POST":
        return ask({"how": ways[0]})
    typed = {k: form.get(k, "").replace("\x00", "") for k in Who().fields}
    who = Who(data={**typed, **{k: typed[k] or None for k in ("zone", "branch")}, **{k: typed[k] == "1" for k in ("gift", "install")}})
    if not who.is_valid():
        return ask(typed, page.w["e_phone" if list(who.errors) == ["phone"] else "e_fields"], list(who.errors), 422)
    if form.get("edit"):
        return ask(typed)
    said, error = {**who.validated_data, "zone": who.validated_data.get("zone")}, ""
    if form.get("confirm"):
        if _often(page.request, "shop_order"):
            return ask(typed, page.w["e_many"], status=429)
        try:
            o = place.place(page.shop, wanted=page.wanted, who=said, attempt=_uuid(form.get("attempt")), seen_total=cart.quantity(form.get("total")), lang=page.lang, customer=page.customer)
            return page.go(f"/o/{o.token}", {})
        except DomainError as exc:
            if exc.code == "order_changed" or exc.code == "stock_insufficient":
                return page.go("/cart")
            if exc.code != "order_price":
                return ask(typed, page.why(exc), status=422)
            error = page.why(exc)
    try:
        at = place.chosen(shop, said)
        got = place.offer(at, page.wanted, said, page.customer)
    except DomainError as exc:
        if exc.code == "order_changed" and at is not shop:
            return ask(typed, page.w["e_branch_stock"], status=422)
        return page.go("/cart") if exc.code == "order_changed" else ask(typed, page.why(exc), status=422)
    zone = got.zone and ((page.lang == "en" and got.zone.name_en) or got.zone.name_ar)
    return page.page("review", {"rows": page.rows(got.rows), "goods": got.goods, "delivery": got.delivery, "total": got.total, "zone": zone, "v": typed, "error": error, "attempt": uuid.uuid4(),
                                "away": bool(got.zone), "pickup_at": visit.where(shop, at.branch, page.lang), "gift": got.gift, "wrap": got.wrap, "installs": got.installs, "install": got.install,
                                "time": _when(page, got.time.day, got.time.slot.start, got.time.slot.end) if got.time else "", "missing": page.w[f"m_{said['missing']}"] if shop.substitutes and said["missing"] else "",
                                "weighed": any(r.product.base_unit_id and r.product.base_unit.decimals for r in got.rows)}, title=page.w["review"], where="/checkout")


def _uuid(text):
    try:
        return uuid.UUID(str(text))
    except ValueError:
        return uuid.uuid4()


def _when(page, day, start, end) -> str:
    return f"{page.w['days'][day.weekday()]} {day.day}/{day.month} · {start:%H:%M} – {end:%H:%M}"


# ---------- the customer's order ----------
@checkout_page
def order(page, token):
    o = Order.objects.select_related("invoice", "branch").filter(token=token).first()
    if o is None:
        return _plain("—")
    error = ""
    if page.request.method == "POST" and "again" in page.request.POST:        # the same goods, as they were ordered, priced as they are today
        first = [(x.ordered["product"], cart.quantity(x.ordered["qty"])) if x.ordered else (x.product_id, x.qty) for x in o.lines.order_by("id")]
        return page.go("/cart", dict(first))
    if page.request.method == "POST":
        try:
            work.cancel(o, by="customer")
            return page.go(f"/o/{o.token}")
        except DomainError as exc:
            error = page.why(exc)
            o.refresh_from_db()
    def named(name_ar, name_en):
        return (page.lang == "en" and name_en) or name_ar
    lines = [{"name": named(x.name_ar, x.name_en), "qty": qty_text(x.qty), "total": x.total, "gone": x.qty == 0,
              "was": f"{named(x.ordered['name_ar'], x.ordered['name_en'])} × {qty_text(x.ordered['qty'])}" if x.ordered else ""} for x in o.lines.order_by("id")]
    return page.page("order", {"o": o, "lines": lines, "state": page.w[f"s_{o.status}"], "error": error, "may_cancel": o.status == Order.Status.NEW, "away": o.how == Order.How.DELIVERY, "pickup_at": visit.where(page.shop, o.branch, page.lang),
                               "time": _when(page, o.day, o.slot_start, o.slot_end) if o.day else "", "missing": page.w[f"m_{o.missing}"] if o.missing else "", "changed": any(x["was"] for x in lines),
                               "here": f"/o/{o.token}", "say": f"{page.w['order']} {o.number}"}, title=f"{page.w['order']} {o.number}")


# ---------- a price request ----------
@checkout_page
def quote(page):
    form, rows = page.request.POST, quotes.askable(cart.price(page.shop, page.wanted, page.customer)) if page.wanted else []
    if not rows or not visit.quoting(page.shop):
        return page.page("message", {"message": page.w["asked"], "good": True}, title=page.w["ask"], where="/quote") if "done" in page.request.GET else page.go("/cart")

    def show(values, error="", wrong=(), status=200):
        return page.page("quote", {"rows": page.rows(rows), "v": values, "error": error, "wrong": wrong, "attempt": uuid.uuid4()}, title=page.w["ask"], where="/quote", status=status)
    if page.request.method != "POST":
        return show({"name": page.customer.full_name, "phone": page.customer.phone} if page.customer else {})
    typed = {k: form.get(k, "").replace("\x00", "") for k in Caller().fields}
    who = Caller(data=typed)
    if not who.is_valid():
        return show(typed, page.w["e_phone" if list(who.errors) == ["phone"] else "e_fields"], list(who.errors), 422)
    if _often(page.request, "shop_order"):
        return show(typed, page.w["e_many"], status=429)
    try:
        quotes.ask(page.shop, wanted=page.wanted, who=who.validated_data, attempt=_uuid(form.get("attempt")), customer=page.customer)
    except DomainError as exc:
        return show(typed, page.why(exc), status=422)
    return page.go("/quote?done=1", {})


# ---------- trade customers ----------
@checkout_page
def enter(page, token):
    """The link the company gave. The address is left at once, so it is not what gets copied from the browser."""
    if trade.holder(token) is None:
        return page.page("message", {"message": page.w["no_trade"]}, title=page.w["trade"], where="/trade", status=404)
    r = page.go("/trade")
    page.keep(r, trade.COOKIE, token, trade.DAYS)
    return r


@checkout_page
def sheet(page):
    """Every product with this customer's own prices, to be ordered by typing quantities."""
    if page.request.method == "POST":       # the only form here is the one that leaves
        r = page.go("/")
        r.delete_cookie(trade.COOKIE, samesite="Lax")
        return r
    if page.customer is None:
        return page.page("message", {"message": page.w["need_trade"]}, title=page.w["trade"], where="/trade")
    q, number = " ".join(page.request.GET.get("q", "").replace("\x00", "").split())[:60], page.request.GET.get("page", "1")
    n = min(int(number), 200) if number.isdecimal() and len(number) < 6 and int(number) else 1
    found = visit.pieces()
    for word in q.split()[:5]:
        found = found.filter(Q(name_ar__icontains=word) | Q(name_en__icontains=word) | Q(sku__icontains=word) | Q(parent__name_ar__icontains=word) | Q(parent__name_en__icontains=word))
    got = list(found.order_by("name_ar", "id")[(n - 1) * SHEET:n * SHEET + 1])
    told = visit.at(page.shop, page.shop.branch)
    told.hide_prices = False
    goods = visit.Goods(told, page.lang, page.base, page.origin)
    goods.pricer = Pricer(page.shop.branch, page.customer)
    byid = {p.id: p for p in got}
    rows = [{**c, "options": " / ".join(str(v) for v in byid[c["id"]].attributes.values()) if byid[c["id"]].parent_id else "", "qty": qty_text(page.wanted.get(c["id"], 0)) if c["id"] in page.wanted else "",
             "steps": [{"from": qty_text(a), "price": b} for a, b in goods.pricer.steps(byid[c["id"]])] if c["price"] is not None else [], "state": page.w["out"] if c["state"] == "out" else "", "buy": c["take"] == "buy"}
            for c in goods.cards(got[:SHEET])]
    here = f"/trade?{urlencode({'q': q})}&page=" if q else "/trade?page="
    return page.page("trade", {"rows": rows, "q": q, "before": f"{page.base}{here}{n - 1}" if n > 1 else "", "after": f"{page.base}{here}{n + 1}" if len(got) > SHEET else ""}, title=page.w["trade"], where="/trade")


@require_safe
def style(request, version):
    r = HttpResponse(CSS, content_type="text/css; charset=utf-8")
    r["Cache-Control"] = "public, max-age=31536000, immutable" if request.path == CSS_PATH else "no-cache"
    return r


def not_found(request, exception=None):
    return _plain("—")


PAGES = [("cart", basket), ("checkout", checkout), ("quote", quote), ("trade", sheet), ("trade/<slug:token>", enter), ("o/<slug:token>", order)]
urlpatterns = [path("healthz", healthz), path("cart/<slug:version>.css", style), *(path(where, view) for where, view in PAGES), *(path(f"en/{where}", view, {"lang": "en"}) for where, view in PAGES)]
handler404 = "apps.orders.pages.not_found"
