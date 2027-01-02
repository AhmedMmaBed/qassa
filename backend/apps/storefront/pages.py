"""The shops' own pages, served by a service apart from the back-office (qassa/shop_settings.py): no sign-in, no cookies, no API, nothing written.
The theme makes the body; the head, the seller's legal details and the rules for the browser are written here, where a theme cannot reach them."""
import json
import logging
from datetime import timedelta
from urllib.parse import quote

from django.http import FileResponse, HttpResponse
from django.shortcuts import render
from django.urls import include, path, register_converter
from django.utils import timezone
from django.utils.functional import cached_property
from django.views.decorators.http import require_safe

from apps.inventory.models import ProductCategory
from apps.platform.middleware import host_of
from apps.storefront.services import design, sections, visit
from apps.storefront.services.texts import TEXTS
from apps.tenancy.context import tenant_context
from apps.themes.services import builtin
from apps.themes.services.engine import ThemeError, csp

log = logging.getLogger("qassa.shops")
LAST_PAGE, MAP_MOST, COMPARE = 200, 5000, 4


def _plain(text, status=404):
    r = HttpResponse(text, status=status, content_type="text/plain; charset=utf-8")
    r["X-Robots-Tag"] = "noindex"
    return r


class Page:
    """One request to one shop: the shop, the language and what every page of it carries."""

    def __init__(self, request, shop, lang, preview=None):
        self.request, self.shop, self.lang, self.t = request, shop, lang, TEXTS[lang]
        self.origin = f"{request.scheme}://{request.get_host()}"
        self.preview = preview
        self.root = f"/_p/{preview.key}" if preview else ""        # a preview is a shop inside the shop: its links stay in it, and nginx keeps it apart
        self.base = self.root + ("/en" if lang == "en" else "")    # links inside the shop carry no host: a theme may only name https addresses
        self.goods = visit.Goods(shop, lang, self.base, self.origin, self.root)
        self.design = design.editing(shop) if preview else design.live()
        self.name = (lang == "en" and shop.name_en) or shop.name_ar

    def text(self, field):
        return (self.lang == "en" and getattr(self.shop, f"{field}_en")) or getattr(self.shop, f"{field}_ar")

    @cached_property
    def site(self) -> dict:
        """What every page of a theme is given."""
        shop = self.shop
        return {"name": self.name, "about": self.text("about"), "logo": self.goods.picture(shop.logo_key), "whatsapp": visit.whatsapp(shop), "phone": shop.phone, "address": shop.address,
                "categories": visit.categories(self.goods), "home_url": self.base + "/", "products_url": f"{self.base}/products", "search_url": f"{self.base}/search",
                "cart_url": f"{self.base}/cart" if visit.selling(shop) or visit.quoting(shop) else "", "trade_url": f"{self.base}/trade" if shop.hide_prices else ""}

    def show(self, template, data, *, title="", about="", where="/", image="", index=True, facts=None, status=200):
        """where: this page's address inside the shop, the same in both languages."""
        ready, options = design.theme(self.design)
        values = {**data, "t": self.t, "lang": self.lang, "title": title, "site": {**self.site, "other_language_url": self.root + ("" if self.lang == "en" else "/en") + where, "here": self.base + where, "options": options}}
        try:
            body = ready.theme.render(template, values)
        except ThemeError as exc:
            log.error("shop %s: theme %s, %s: %s", self.shop.tenant_id, self.design.theme, template, exc)
            return _plain("—", 500)
        return self.frame(body, title=title, about=about, where=where, image=image, index=index, facts=facts, status=status, css=[ready.css_path], options=options)

    def frame(self, body, *, title="", about="", where="/", image="", index=True, facts=None, status=200, css=(), options=None):
        """The document around a body: the head, the seller's legal details and the rules for the browser."""
        shop, look = self.shop, design.look(self.design)
        colour, logo = look["colour"], self.goods.picture(shop.logo_key)
        dark = sum(int(colour[i:i + 2], 16) * w for i, w in ((1, 299), (3, 587), (5, 114))) < 150_000
        r = render(self.request, "storefront/page.html", {
            "lang": self.lang, "dir": "ltr" if self.lang == "en" else "rtl", "title": f"{title} | {self.name}" if title else self.name, "about": " ".join((about or self.text("about") or self.name).split())[:170],
            "url": self.origin + self.base + where, "ar_url": self.origin + where, "en_url": f"{self.origin}/en{where}", "image": self.origin + (image or logo) if image or logo else "", "index": index and not shop.tenant.training and not self.preview,
            "css": css, "colour": colour, "font": look["font"], "corners": look["corners"], "options": options or {}, "preview": self.preview, "ink": "#ffffff" if dark else "#111111", "body": body, "shop": shop, "name": self.name, "t": self.t, "returns_url": f"{self.base}/returns",
            "facts": json.dumps(facts, ensure_ascii=False).replace("<", "\\u003c") if facts else ""}, status=status)
        r["Content-Security-Policy"] = csp(self.origin, **({"framed_by": self.preview.origin, "forms": [f"{self.root}{x}/search" for x in ("", "/en")]} if self.preview else {}))
        if self.preview:
            r["Cache-Control"] = "no-store"
        r["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return r

    def missing(self):
        return self.show("message", {"message": self.t["missing"]}, title=self.t["missing"], index=False, status=404)

    def listing(self, rows, *, title, where, index=True, extra=None):
        number = self.request.GET.get("page", "1")
        n = min(int(number), LAST_PAGE) if number.isdecimal() and len(number) < 6 and int(number) else 1
        got = list(rows.order_by("-listing__featured", "name_ar", "id")[(n - 1) * visit.PAGE:n * visit.PAGE + 1])
        if n > 1 and not got:
            return self.missing()
        here = f"{self.base}{where}{'&' if '?' in where else '?'}page="
        return self.show("list", {"products": self.goods.cards(got[:visit.PAGE]), "previous_url": f"{here}{n - 1}" if n > 1 else "", "next_url": f"{here}{n + 1}" if len(got) > visit.PAGE and n < LAST_PAGE else "",
                                  **(extra or {})}, title=title, where=where if n == 1 else f"{where}{'&' if '?' in where else '?'}page={n}", index=index)


def shop_page(view, allowed=require_safe, kind=Page):
    """Finds the shop by the address. An address with no open shop says so and no more: not whether the company exists."""
    @allowed
    def run(request, lang="ar", preview=None, **kwargs):
        shop, pass_ = visit.previewed(host_of(request), preview) if preview else (visit.shop_at(host_of(request)), None)
        if shop is None:
            return _plain("لا يوجد متجر على هذا العنوان\nNo shop at this address")
        with tenant_context(shop.tenant_id):
            return view(kind(request, shop, lang, pass_), **kwargs)
    return run


# ---------- pages ----------
@shop_page
def home(page):
    facts = {"@context": "https://schema.org", "@type": "Store", "name": page.name, "url": page.origin + page.base + "/", "telephone": page.shop.phone, "address": page.shop.address}
    return page.show("home", {"sections": sections.fill(page.design.sections, page.goods, page.site, page.t)}, facts=facts)


@shop_page
def products(page):
    return page.listing(visit.shown(), title=page.t["all"], where="/products")


@shop_page
def category(page, pk):
    ids = visit.below(pk)
    c = ProductCategory.objects.filter(id=pk, is_active=True).first()
    rows = visit.shown().filter(category_id__in=ids)
    if c is None or not rows.exists():
        return page.missing()
    return page.listing(rows, title=page.goods.name(c), where=f"/c/{pk}")


@shop_page
def search(page):
    q = " ".join(page.request.GET.get("q", "").replace("\x00", "").split())[:60]
    rows = visit.search(visit.shown(), q) if len(q) > 1 else visit.shown().none()
    return page.listing(rows, title=f"{page.t['results']} {q}" if q else page.t["search"], where=f"/search?q={quote(q)}", index=False, extra={"query": q})


@shop_page
def product(page, pk):
    p = visit.shown().filter(id=pk).first()
    full = page.goods.full(p) if p else None
    if full is None:
        return page.missing()
    near = page.goods.cards(visit.shown().filter(category_id=p.category_id).exclude(id=pk).order_by("-listing__featured", "-listing__id")[:4]) if p.category_id else []
    facts = {"@context": "https://schema.org", "@type": "Product", "name": full["name"], "sku": full["sku"], "image": [page.origin + x for x in full["images"]], "description": full["text"][:500]}
    if full["brand"]:
        facts["brand"] = {"@type": "Brand", "name": full["brand"]}
    if full["price"] is not None and not full["from"]:
        facts["offers"] = {"@type": "Offer", "priceCurrency": "KWD", "price": str(full["price"]), "url": page.origin + full["url"],
                           "availability": "https://schema.org/" + ("OutOfStock" if full["state"] == "out" else "InStock"), "priceValidUntil": str(timezone.localdate() + timedelta(days=1))}
    versus = [{"name": x["name"], "url": f"{page.base}/compare/{pk}-{x['id']}"} for x in near] if full["specs"] else []
    return page.show("product", {"product": full, "products": near, "compare": versus}, title=full["name"], about=full["text"], where=f"/p/{pk}", image=full["images"][0] if full["images"] else "", facts=facts)


@shop_page
def compare(page, ids):
    """Products side by side. Which ones is in the address itself, so the page needs no cookie and is kept like any other."""
    wanted = list(dict.fromkeys(int(i) for i in ids.split("-")))
    rows = {p.id: p for p in visit.shown().filter(id__in=wanted)}
    found = [x for x in (page.goods.full(rows[i]) for i in wanted if i in rows) if x]
    if not found:
        return page.missing()
    names = list(dict.fromkeys(s["name"] for x in found for s in x["specs"]))
    lines = [{"name": n, "values": [next((s["value"] for s in x["specs"] if s["name"] == n), "—") for x in found]} for n in names]
    have = "-".join(str(x["id"]) for x in found)
    for x in found:
        x["drop_url"] = f"{page.base}/compare/" + "-".join(str(y["id"]) for y in found if y is not x) if len(found) > 1 else ""
    first = rows[found[0]["id"]]
    more = page.goods.cards(visit.shown().filter(category_id=first.category_id).exclude(id__in=rows).order_by("-listing__featured", "-listing__id")[:8]) if first.category_id and len(found) < COMPARE else []
    return page.show("compare", {"products": found, "rows": lines, "more": [{"name": x["name"], "url": f"{page.base}/compare/{have}-{x['id']}"} for x in more]}, title=page.t["compare"], where=f"/compare/{ids}", index=False)


@shop_page
def returns(page):
    return page.show("message", {"message": page.text("returns")}, title=page.t["returns"], where="/returns")


@shop_page
def no_cart(page):
    """In a preview the cart is only shown to be there: nothing can be ordered from a draft."""
    return page.show("message", {"message": page.t["preview_cart"]}, title=page.t["cart"], where="/cart", index=False)


# ---------- files ----------
@shop_page
def image(page, key):
    owner, f = visit.picture(key)
    if owner is None or owner.id != page.shop.tenant_id:
        return _plain("—")
    r = FileResponse(f.open("rb"), content_type="image/jpeg")
    r["Cache-Control"] = "public, max-age=604800, immutable"
    return r


@require_safe
def style(request, name, **_):
    """The same file for every shop that uses the theme."""
    try:
        ready = builtin.load(name)
    except LookupError:
        return _plain("—")
    r = HttpResponse(ready.css, content_type="text/css; charset=utf-8")
    r["Cache-Control"] = "public, max-age=31536000, immutable" if request.path == ready.css_path else "no-cache"
    return r


@require_safe
def font(_request, name):
    if name not in builtin.FONTS:
        return _plain("—")
    r = FileResponse(builtin.FONTS[name].open("rb"), content_type="font/woff2")
    r["Cache-Control"] = "public, max-age=31536000, immutable"
    return r


@shop_page
def robots(page):
    body = "User-agent: *\nDisallow: /\n" if page.shop.tenant.training else f"User-agent: *\nDisallow: /search\nDisallow: /en/search\nDisallow: /compare\nDisallow: /en/compare\nDisallow: /trade\nDisallow: /en/trade\nDisallow: /cart\nDisallow: /en/cart\nDisallow: /checkout\nDisallow: /en/checkout\nSitemap: {page.origin}/sitemap.xml\n"
    return HttpResponse(body, content_type="text/plain; charset=utf-8")


@shop_page
def sitemap(page):
    where = ["/", "/products", "/returns", *(c["url"].removeprefix(page.base) for c in visit.categories(page.goods))]
    where += [f"/p/{i}" for i in visit.shown().order_by("id").values_list("id", flat=True)[:MAP_MOST]]
    urls = "".join(f"<url><loc>{page.origin}{pre}{w}</loc></url>" for w in where for pre in ("", "/en"))
    return HttpResponse(f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>', content_type="application/xml")


@require_safe
def healthz(_request):
    return HttpResponse("ok", content_type="text/plain")


def not_found(request, exception=None):
    return shop_page(Page.missing)(request, lang="en" if request.path.startswith("/en/") else "ar")


class Together:
    """Up to four product numbers: 12-7-40."""
    regex = r"[1-9]\d{0,14}(?:-[1-9]\d{0,14}){0,%d}" % (COMPARE - 1)

    def to_python(self, value):
        return value

    def to_url(self, value):
        return value


register_converter(Together, "together")
PAGES = [("", home), ("compare/<together:ids>", compare), ("products", products), ("c/<int:pk>", category), ("p/<int:pk>", product), ("search", search), ("returns", returns)]
PICTURE = path("m/<uuid:key>.jpg", image)
BOTH = [*(path(where, view) for where, view in PAGES), *(path(f"en/{where}", view, {"lang": "en"}) for where, view in PAGES)]
PREVIEW = [PICTURE, *BOTH, path("cart", no_cart), path("en/cart", no_cart, {"lang": "en"})]
urlpatterns = [
    path("healthz", healthz), path("robots.txt", robots), path("sitemap.xml", sitemap), PICTURE, path("_t/<slug:name>/<slug:version>.css", style),
    path("_t/fonts/<slug:name>.woff2", font), *BOTH, path("_p/<uuid:preview>/", include(PREVIEW)),
]
handler404 = "apps.storefront.pages.not_found"
