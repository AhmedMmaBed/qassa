"""The cart, the checkout and a customer's order page: a service of its own (qassa/checkout_settings.py), apart from the one that runs themes.
It may write, so no theme is rendered here and no theme's style is used: nothing a designer uploads can hide a price or read an address.

No sign-in. A form is only taken from the shop's own pages (`_ours`), the cart's cookie is not sent along from other sites, and an order is
opened by its token alone. Pages work without any script."""
import hashlib
import uuid
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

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
from apps.orders.models import Order
from apps.orders.services import cart, place, work
from apps.orders.texts import TEXTS
from apps.storefront.pages import Page, _plain, healthz, shop_page
from apps.storefront.services import visit

CSS = (Path(__file__).parent / "checkout.css").read_text()
CSS_PATH = f"/cart/{hashlib.sha256(CSS.encode()).hexdigest()[:12]}.css"
ADDRESS = ("area", "block", "street", "building")


class Checkout(Page):
    def __init__(self, request, shop, lang, preview=None):
        super().__init__(request, shop, lang)
        self.w = TEXTS[lang]
        self.wanted = cart.read(request.COOKIES.get(cart.COOKIE, ""))

    def page(self, template, data, *, title, where="/cart", status=200):
        with translation.override("en"):          # 6.500 and never 6,500: an amount reads the same in both languages, and the form sends it back
            body = render_to_string(f"orders/{template}.html", {**data, "w": self.w, "base": self.base, "shop_name": self.name, "title": title, "lang": self.lang,
                                                                 "other_url": ("" if self.lang == "en" else "/en") + (data.get("here") or where), "whatsapp": visit.whatsapp(self.shop, data.get("say", ""))})
        r = self.frame(body, title=title, where=where, index=False, css=[CSS_PATH], status=status)
        r["Cache-Control"] = "no-store"
        return r

    def go(self, where, wanted=None):
        r = HttpResponseRedirect(self.base + where)
        r.status_code = 303
        r["Cache-Control"] = "no-store"
        if wanted:
            r.set_cookie(cart.COOKIE, cart.write(wanted), max_age=7 * 86400, httponly=True, samesite="Lax", secure=self.request.is_secure())
        elif wanted is not None:
            r.delete_cookie(cart.COOKIE, samesite="Lax")
        return r

    def rows(self, rows):
        """For showing: names in the visitor's language, and never how many are left."""
        return [{"id": r.product_id, "name": self.goods.name(r.product) if r.product else self.w["removed"], "options": " / ".join(str(x) for x in r.product.attributes.values()) if r.product and r.product.parent_id else "",
                 "qty": qty_text(r.qty), "price": r.price, "total": r.total, "problem": self.w[f"p_{r.problem}"] if r.problem else "",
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


# ---------- the cart ----------
@checkout_page
def basket(page):
    form, wanted = page.request.POST, dict(page.wanted)
    if page.request.method == "POST":
        if add := form.get("add", ""):
            qty = cart.quantity(form.get("qty", "1"))
            if add.isascii() and add.isdigit() and len(add) < 15 and qty > 0 and (int(add) in wanted or len(wanted) < cart.MOST_LINES):
                wanted[int(add)] = min(wanted.get(int(add), cart.ZERO) + qty, 99999)
        else:
            wanted = {pid: cart.quantity(form.get(f"q{pid}", "0")) for pid in wanted if form.get("remove") != str(pid)}
        return page.go("/cart", {pid: q for pid, q in wanted.items() if q > 0})
    rows = cart.price(page.shop, wanted)
    return page.page("cart", {"rows": page.rows(rows), "total": cart.total(rows), "ready": bool(rows) and not any(r.problem for r in rows) and visit.selling(page.shop),
                              "shut": "" if visit.selling(page.shop) else page.w["e_order_shut"]}, title=page.w["cart"])


# ---------- the checkout: who and where, then the whole price, then the order ----------
class Who(serializers.Serializer):
    how = serializers.ChoiceField(choices=Order.How.choices)
    zone = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=2 ** 62)
    name = serializers.CharField(min_length=2, max_length=80)
    phone = serializers.CharField(max_length=20)
    area = serializers.CharField(max_length=60, allow_blank=True, default="")
    block = serializers.CharField(max_length=20, allow_blank=True, default="")
    street = serializers.CharField(max_length=80, allow_blank=True, default="")
    building = serializers.CharField(max_length=80, allow_blank=True, default="")
    note = serializers.CharField(max_length=300, allow_blank=True, default="")

    def validate_phone(self, v):
        try:
            return normalize_phone(v)
        except DomainError:
            raise serializers.ValidationError("phone")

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
    rows = cart.price(page.shop, page.wanted)
    if not ways or any(r.problem for r in rows):
        return page.go("/cart")

    def ask(values, error="", wrong=(), status=200):
        z = [{"id": x.id, "name": (page.lang == "en" and x.name_en) or x.name_ar, "price": x.price, "minimum": x.minimum, "free_from": x.free_from} for x in place.zones()] if "delivery" in ways else []
        return page.page("checkout", {"ways": ways, "zones": z, "v": values, "error": error, "wrong": wrong, "goods": cart.total(rows)}, title=page.w["checkout"], where="/checkout", status=status)
    if page.request.method != "POST":
        return ask({"how": ways[0]})
    typed = {k: form.get(k, "").replace("\x00", "") for k in Who().fields}
    who = Who(data={**typed, "zone": typed["zone"] or None})
    if not who.is_valid():
        return ask(typed, page.w["e_phone" if list(who.errors) == ["phone"] else "e_fields"], list(who.errors), 422)
    if form.get("edit"):
        return ask(typed)
    said, error = {**who.validated_data, "zone": who.validated_data.get("zone")}, ""
    if form.get("confirm"):
        if _often(page.request, "shop_order"):
            return ask(typed, page.w["e_many"], status=429)
        try:
            o = place.place(page.shop, wanted=page.wanted, who=said, attempt=_uuid(form.get("attempt")), seen_total=cart.quantity(form.get("total")), lang=page.lang)
            return page.go(f"/o/{o.token}", {})
        except DomainError as exc:
            if exc.code == "order_changed" or exc.code == "stock_insufficient":
                return page.go("/cart")
            if exc.code != "order_price":
                return ask(typed, page.why(exc), status=422)
            error = page.why(exc)
    try:
        got = place.offer(page.shop, page.wanted, said["how"], said["zone"])
    except DomainError as exc:
        return page.go("/cart") if exc.code == "order_changed" else ask(typed, page.why(exc), status=422)
    zone = got.zone and ((page.lang == "en" and got.zone.name_en) or got.zone.name_ar)
    return page.page("review", {"rows": page.rows(got.rows), "goods": got.goods, "delivery": got.delivery, "total": got.total, "zone": zone, "v": typed, "error": error, "attempt": uuid.uuid4(),
                                "away": bool(got.zone), "pickup_at": _branch(page)}, title=page.w["review"], where="/checkout")


def _uuid(text):
    try:
        return uuid.UUID(str(text))
    except ValueError:
        return uuid.uuid4()


def _branch(page) -> str:
    b = page.shop.branch
    return f"{(page.lang == 'en' and b.name_en) or b.name_ar} — {page.shop.address}"


# ---------- the customer's order ----------
@checkout_page
def order(page, token):
    o = Order.objects.select_related("invoice", "branch").filter(token=token).first()
    if o is None:
        return _plain("—")
    error = ""
    if page.request.method == "POST":
        try:
            work.cancel(o, by="customer")
            return page.go(f"/o/{o.token}")
        except DomainError as exc:
            error = page.why(exc)
            o.refresh_from_db()
    lines = [{"name": (page.lang == "en" and x.name_en) or x.name_ar, "qty": qty_text(x.qty), "total": x.total} for x in o.lines.order_by("id")]
    return page.page("order", {"o": o, "lines": lines, "state": page.w[f"s_{o.status}"], "error": error, "may_cancel": o.status == Order.Status.NEW, "away": o.how == Order.How.DELIVERY, "pickup_at": _branch(page),
                               "here": f"/o/{o.token}", "say": f"{page.w['order']} {o.number}"}, title=f"{page.w['order']} {o.number}")


@require_safe
def style(request, version):
    r = HttpResponse(CSS, content_type="text/css; charset=utf-8")
    r["Cache-Control"] = "public, max-age=31536000, immutable" if request.path == CSS_PATH else "no-cache"
    return r


def not_found(request, exception=None):
    return _plain("—")


PAGES = [("cart", basket), ("checkout", checkout), ("o/<slug:token>", order)]
urlpatterns = [path("healthz", healthz), path("cart/<slug:version>.css", style), *(path(where, view) for where, view in PAGES), *(path(f"en/{where}", view, {"lang": "en"}) for where, view in PAGES)]
handler404 = "apps.orders.pages.not_found"
