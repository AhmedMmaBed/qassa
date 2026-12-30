"""A stand-in for the online shops that are planned (docs/ecommerce/PLAN.md), to learn what they would cost the tills. NOT the feature: read only, one built-in
theme, no cart. The work of a page is real, though: the shop's own products, the price engine, stock, and the theme engine that will be used.

Runs inside the isolated copy only (`storefront.sh`), as `gunicorn storefront:application`."""
import os
import sys
from decimal import Decimal

sys.path[:0] = [os.getcwd()]
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "qassa.settings")
if os.environ.get("LOADTEST_ISOLATED") != "yes":
    sys.exit("refused: for the isolated copy only")
import django  # noqa: E402

django.setup()
from django.core.signals import request_finished, request_started  # noqa: E402
from django.db.models import F, Sum  # noqa: E402

from apps.inventory.models import Product, ProductCategory, StockLevel  # noqa: E402
from apps.inventory.services.pricing import Pricer  # noqa: E402
from apps.platform.middleware import tenant_for_host  # noqa: E402
from apps.tenancy.context import tenant_context  # noqa: E402
from apps.tenancy.models import Branch  # noqa: E402
from apps.themes.services.engine import Theme, csp  # noqa: E402

PAGE = 24
THEME = Theme({
    "card": """<article class="card"><a href="{{ p.url }}"><img src="{{ p.image }}" alt="{{ p.name }}" loading="lazy" width="300" height="300"><h3>{{ p.name | truncate: 60 }}</h3>
<p class="price">{{ p.price | money }} <small>د.ك</small></p>{% if p.left <= 0 %}<span class="out">نفدت الكمية</span>{% elsif p.left < 5 %}<span class="few">باقي {{ p.left }}</span>{% endif %}</a>
<form action="/cart/add" method="post"><input type="hidden" name="id" value="{{ p.id }}"><button type="submit">أضف إلى السلة</button></form></article>""",
    "head": """<header><a href="/">{{ shop }}</a><nav>{% for c in categories %}<a href="{{ c.url }}">{{ c.name }}</a>{% endfor %}</nav><kw-search></kw-search></header>""",
    "list": """{% render 'head', shop: shop, categories: categories %}<main><h1>{{ title }}</h1><section class="grid">{% for p in products %}{% render 'card', p: p %}{% endfor %}</section></main>
<footer>{{ shop }}</footer>""",
    "product": """{% render 'head', shop: shop, categories: categories %}<main><kw-gallery><img src="{{ product.image }}" alt="{{ product.name }}"></kw-gallery><h1>{{ product.name }}</h1>
<p>{{ product.text | newline_to_br }}</p><b>{{ product.price | money }}</b><form action="/cart/add" method="post"><input type="hidden" name="id" value="{{ product.id }}">
<button type="submit">أضف إلى السلة</button></form><h2>منتجات مشابهة</h2><section class="grid">{% for p in products %}{% render 'card', p: p %}{% endfor %}</section></main>"""})


def cards(rows, branch):
    left = dict(StockLevel.objects.filter(branch=branch, product__in=rows).values_list("product").annotate(n=Sum(F("qty") - F("reserved"))))
    pricer = Pricer(branch)
    return [{"id": p.id, "url": f"/p/{p.id}", "image": f"/m/{p.id}.webp", "name": p.name_ar, "text": p.description_ar or p.name_ar,
             "price": pricer.price(p).amount or Decimal(0), "left": left.get(p.id, Decimal(0))} for p in rows]


def page(tenant, path):
    with tenant_context(tenant):
        branch = Branch.objects.filter(is_active=True, business_type="retail").select_related("tenant").order_by("id").first()
        data = {"shop": branch.tenant.name, "categories": [{"name": n, "url": f"/c/{i}"} for i, n in ProductCategory.objects.filter(is_active=True, parent=None)
                                                            .order_by("sort", "id").values_list("id", "name_ar")[:12]]}
        goods = Product.objects.filter(is_active=True, kind="retail", parent=None).exclude(restricted__gt="").order_by("name_ar", "id")
        kind, _, number = path.strip("/").partition("/")
        if kind == "p":
            one = goods.filter(id=number).first()
            if one is None:
                return None
            (first, *rest) = cards([one, *goods.filter(category=one.category_id).exclude(id=one.id)[:8]], branch)
            return THEME.render("product", {**data, "product": first, "products": rest})
        if kind == "c":
            goods = goods.filter(category_id=number)
        return THEME.render("list", {**data, "title": "المنتجات", "products": cards(list(goods[:PAGE]), branch)})


def application(env, start):
    request_started.send(sender=None, environ=env)
    try:
        host = env["HTTP_HOST"].split(":")[0]
        tenant = tenant_for_host(host)
        body = page(tenant, env["PATH_INFO"]) if tenant else None
        out = f"<!doctype html><html lang=ar dir=rtl><head><meta charset=utf-8><title>.</title></head><body>{body}</body></html>".encode() if body else b"not here"
        start("200 OK" if body else "404 Not Found", [("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(out))), ("Content-Security-Policy", csp(f"https://{host}"))])
        return [out]
    finally:
        request_finished.send(sender=None)
