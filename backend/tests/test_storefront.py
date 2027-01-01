"""The online shops: what the company sets, what a visitor sees, and what an address of a shop must never open."""
import io
import json
import re
from decimal import Decimal as D

import pytest
from django.db import IntegrityError, transaction
from django.test import Client, override_settings
from PIL import Image

from apps.audit.models import AuditLog
from apps.features.services import manage as features
from apps.inventory.models import BundleItem, PriceList, PriceListItem, Product, ProductCategory, StockLevel
from apps.storefront.models import Listing, Photo, Shop
from apps.storefront.services import visit
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Tenant
from tests.conftest import add_member, client_for
from tests.test_features import closure, code, make_shop

DOMAIN = "shops.test"
VISITORS = dict(ROOT_URLCONF="apps.storefront.pages", MIDDLEWARE=["django.middleware.security.SecurityMiddleware", "apps.tenancy.middleware.TenantContextResetMiddleware"])
DETAILS = {"name_ar": "متجر النور", "name_en": "Noor Shop", "licence_number": "L-123", "phone": "22223333", "whatsapp": "55512345", "address": "حولي، شارع تونس", "returns_ar": "خلال 14 يومًا", "is_open": True}


@pytest.fixture(autouse=True)
def _place(settings, tmp_path):
    settings.SHOP_DOMAIN, settings.MEDIA_ROOT = DOMAIN, tmp_path


def shop_company(email="owner@noor.test", name="Noor", **kw):
    t = make_shop(email, name=name, codes=closure({"retail_pos", "ecommerce", "variants", "price_lists", "units"}), **kw)
    features.set_tenant_feature(t, "ecommerce", enabled=True, actor=None)
    for f in ("variants", "price_lists"):
        features.set_tenant_feature(t, f, enabled=True, actor=None)
    from apps.identity.models import User
    return t, client_for(User.objects.get(email=email), t)


def product(t, name="حليب", price="1.250", qty="10", listed=True, **kw):
    with tenant_context(t.id):
        p = Product.objects.create(sku=kw.pop("sku", f"S{Product.objects.count()}"), name_ar=name, sale_price=D(price) if price else None, **kw)
        if qty is not None:
            StockLevel.objects.create(branch=Branch.objects.first(), product=p, qty=D(qty))
        if listed:
            Listing.objects.create(product=p)
    return p


def test_a_company_in_review_has_no_shop(db):
    t, c = shop_company()
    p = product(t)
    open_shop(t, c)
    assert visitor(t, "/").status_code == 200
    Tenant.objects.filter(id=t.id).update(in_review=True)
    assert visitor(t, "/").status_code == 404 and visitor(t, f"/p/{p.id}").status_code == 404
    Shop.unscoped.update(is_open=False)
    r = c.patch("/api/v1/shop", {"is_open": True}, format="json")
    assert r.status_code == 403 and code(r) == "in_review"
    for path in ("shop/logo", f"shop/products/{p.id}/photos"):
        assert code(c.post(f"/api/v1/{path}", {}, format="multipart")) == "in_review"
    Tenant.objects.filter(id=t.id).update(in_review=False)
    assert c.patch("/api/v1/shop", {"is_open": True}, format="json").status_code == 200 and visitor(t, "/").status_code == 200


def open_shop(t, c, **kw):
    with tenant_context(t.id):
        b = Branch.objects.first().id
    r = c.patch("/api/v1/shop", {**DETAILS, "branch": b, **kw}, format="json")
    assert r.status_code == 200, r.content
    return r.json()


def visitor(t, path="/", **kw):
    with override_settings(**VISITORS):
        return Client(raise_request_exception=True).get(path, headers={"host": f"{t.slug}.{DOMAIN}"}, **kw)


def picture(colour="red", size=(40, 30)):
    f = io.BytesIO()
    Image.new("RGB", size, colour).save(f, "PNG")
    f.seek(0)
    f.name = "x.png"
    return f


@pytest.fixture
def noor(db):
    return shop_company()


# ---------- opening ----------
def test_a_shop_opens_only_when_the_seller_can_be_known(noor):
    t, c = noor
    r = c.patch("/api/v1/shop", {"name_ar": "متجر", "is_open": True}, format="json")
    assert code(r) == "shop_incomplete" and set(r.json()["error"]["details"]["missing"]) == {"licence_number", "phone", "address", "returns_ar", "branch_id"}
    assert visitor(t).status_code == 404
    out = open_shop(t, c)
    assert out["is_open"] and out["missing"] == [] and out["address_url"] == f"https://{t.slug}.{DOMAIN}" and out["whatsapp"] == "96555512345"
    assert visitor(t).status_code == 200
    r = c.patch("/api/v1/shop", {"licence_number": ""}, format="json")      # nor may an open shop lose it
    assert code(r) == "shop_incomplete" and c.get("/api/v1/shop").json()["licence_number"] == "L-123"
    c.patch("/api/v1/shop", {"is_open": False}, format="json")
    assert visitor(t).status_code == 404
    assert list(AuditLog.objects.filter(tenant_id=t.id, action__startswith="shop.").order_by("id").values_list("action", flat=True)) == ["shop.opened", "shop.closed"]


def test_no_domain_no_shop(noor, settings):
    t, c = noor
    open_shop(t, c, is_open=False)
    settings.SHOP_DOMAIN = ""
    assert code(c.patch("/api/v1/shop", {"is_open": True}, format="json")) == "shop_no_address"
    assert c.get("/api/v1/shop").json()["address_url"] == ""


def test_a_pharmacy_cannot_open_yet(db):
    t, c = shop_company("owner@ph.test", "Pharma", activity="pharmacy")
    with tenant_context(t.id):
        b = Branch.objects.first().id
    assert code(c.patch("/api/v1/shop", {**DETAILS, "branch": b}, format="json")) == "shop_regulated"


@pytest.mark.parametrize("bad", [{"colour": "red"}, {"colour": "#fff;}"}, {"whatsapp": "12"}, {"email": "x"}, {"keep_back": -1}, {"keep_back": 101}, {"branch": 999999}])
def test_wrong_details_are_refused(noor, bad):
    assert noor[1].patch("/api/v1/shop", bad, format="json").status_code in (400, 422)


# ---------- who may ----------
def test_permissions(noor):
    from rest_framework.test import APIClient
    t, c = noor
    p = product(t, listed=False)
    calls = [("get", "/api/v1/shop", None), ("patch", "/api/v1/shop", {"name_ar": "x"}), ("get", "/api/v1/shop/products", None), ("post", "/api/v1/shop/products", {"ids": [p.id], "listed": True}),
             ("post", "/api/v1/shop/logo", {}), ("delete", "/api/v1/shop/logo", None), ("get", f"/api/v1/shop/products/{p.id}/photos", None), ("post", f"/api/v1/shop/products/{p.id}/photos", {}),
             ("delete", "/api/v1/shop/photos/1", None)]
    for m, url, body in calls:
        assert getattr(APIClient(), m)(url, body, format="json", headers={"X-Tenant": str(t.id)}).status_code in (401, 403), url
    with tenant_context(t.id):
        b = Branch.objects.first()
    cashier = client_for(add_member(t, "till@noor.test", "cashier", b), t)
    assert cashier.get("/api/v1/shop").status_code == 200                       # may look
    store = client_for(add_member(t, "store@noor.test", "inventory_officer", b), t)
    for who, refused in ((cashier, [1, 3, 4, 5, 7, 8]), (store, [1, 4, 5])):
        for i in refused:
            m, url, body = calls[i]
            kw = {"format": "multipart"} if m == "post" and "products/" in url + "/" and url.endswith(("photos", "logo")) else {"format": "json"}
            assert getattr(who, m)(url, body, **kw).status_code == 403, url
    assert store.post("/api/v1/shop/products", {"ids": [p.id], "listed": True}, format="json").json() == {"changed": 1}


def test_without_the_feature_there_is_nothing(db):
    t = make_shop("owner@plain.test", codes=closure({"retail_pos"}))
    from apps.identity.models import User
    c = client_for(User.objects.get(email="owner@plain.test"), t)
    for url in ("/api/v1/shop", "/api/v1/shop/products"):
        assert code(c.get(url)) == "feature_disabled"


def test_a_shop_whose_feature_ended_is_closed_to_visitors(noor):
    from django.core.cache import cache
    t, c = noor
    open_shop(t, c)
    assert visitor(t).status_code == 200
    features.set_tenant_feature(t, "ecommerce", enabled=False, actor=None)
    cache.clear()       # it notices within a minute
    assert visitor(t).status_code == 404


def test_another_company_is_out_of_reach(noor):
    t, c = noor
    other, oc = shop_company("owner@layl.test", "Layl")
    p, theirs = product(t, "قهوة نور"), product(other, "قهوة ليل", listed=False)
    open_shop(t, c)
    r = oc.post(f"/api/v1/shop/products/{theirs.id}/photos", {"file": picture()}, format="multipart")
    assert r.status_code == 200                                                 # the owner can, so the refusals below mean something
    with tenant_context(other.id):
        photo, b = Photo.objects.get(), Branch.objects.first().id
    assert c.get(f"/api/v1/shop/products/{theirs.id}/photos").status_code == 404
    assert c.post(f"/api/v1/shop/products/{theirs.id}/photos", {"file": picture()}, format="multipart").status_code == 404
    assert c.delete(f"/api/v1/shop/photos/{photo.id}").status_code == 404
    assert c.post("/api/v1/shop/products", {"ids": [theirs.id], "listed": True}, format="json").json() == {"changed": 0}
    assert c.patch("/api/v1/shop", {"branch": b}, format="json").status_code == 422
    from apps.identity.models import User
    assert client_for(User.objects.get(email="owner@noor.test"), other).get("/api/v1/shop").status_code == 403
    with tenant_context(other.id):
        assert Photo.objects.count() == 1 and not Listing.objects.exists()
    # and on the visitors' side: a closed shop's product and picture do not open at another shop's address
    assert visitor(t, f"/p/{p.id}").status_code == 200
    assert visitor(t, f"/p/{theirs.id}").status_code == 404 and visitor(t, f"/m/{photo.key}.jpg").status_code == 404
    assert "ليل" not in visitor(t, "/products").content.decode()


def test_the_database_refuses_a_mix_of_companies(noor):
    t, _ = noor
    other, _ = shop_company("owner@layl.test", "Layl")
    p = product(other, listed=False)
    with pytest.raises(IntegrityError), transaction.atomic():
        Listing.unscoped.bulk_create([Listing(tenant_id=t.id, product_id=p.id)])


# ---------- the address ----------
def test_a_shop_address_opens_no_back_office(noor):
    t, c = noor
    open_shop(t, c)
    for path in ("/api/v1/auth/me", "/api/v1/shop", "/admin/", "/admin/login/", "/dashboard", "/api/v1/version"):
        assert visitor(t, path).status_code == 404, path
    r = visitor(t)
    assert not r.cookies and "sessionid" not in str(r.headers)
    with override_settings(**VISITORS):
        assert Client().post("/", headers={"host": f"{t.slug}.{DOMAIN}"}).status_code == 405
        for host in (DOMAIN, f"nobody.{DOMAIN}", f"a.{t.slug}.{DOMAIN}", f"{t.slug}.localhost", "evil.test"):
            assert Client().get("/", headers={"host": host}).status_code == 404, host
    # the back-office does not answer at a shop's address either, even with a good session
    assert c.get("/api/v1/shop", headers={"host": f"{t.slug}.{DOMAIN}"}).status_code == 400


def test_a_company_cannot_take_a_shop_address_as_its_own_domain(noor):
    from apps.identity.models import User
    from apps.platform.models import Plan
    Plan.objects.update(custom_domain=True)
    boss = client_for(User.objects.create_user("p@qassa.test", "Plat-Pass-2026!", is_platform_staff=True))
    for host in (f"x.{DOMAIN}", DOMAIN):
        assert code(boss.post(f"/api/v1/platform/tenants/{noor[0].id}/domains", {"host": host}, format="json")) == "domain_reserved"


def test_suspended_and_training(db):
    t, c = shop_company(training=True)
    open_shop(t, c)
    assert 'content="noindex"' in visitor(t).content.decode() and "Disallow: /\n" in visitor(t, "/robots.txt").content.decode()
    Tenant.objects.filter(id=t.id).update(status=Tenant.Status.SUSPENDED)
    assert visitor(t).status_code == 404


def test_the_service_runs_on_settings_of_its_own():
    """In a process of its own: what it must not have, and a database connection that cannot write."""
    import os
    import subprocess
    import sys
    env = {**os.environ, "QASSA_SHOP_DOMAIN": DOMAIN, "DJANGO_SETTINGS_MODULE": "qassa.shop_settings"}
    run = lambda text, **kw: subprocess.run([sys.executable, "-c", text], env={**env, "POSTGRES_DB": "postgres", **kw}, capture_output=True, text=True, timeout=60)    # noqa: E731
    r = run("import django; django.setup()\nfrom django.conf import settings as s\nassert not [m for m in s.MIDDLEWARE if 'session' in m.lower() or 'auth' in m.lower()]\n"
            "from django.urls import get_resolver\nassert not [p for p in get_resolver().url_patterns if str(p.pattern).startswith(('api', 'admin'))]\n"
            "from django.db import connection\nc = connection.cursor()\nc.execute('show default_transaction_read_only')\nprint(c.fetchone()[0])")
    assert r.stdout.strip() == "on", r.stderr
    assert "domain of its own" in run("import django; django.setup()", QASSA_SHOP_DOMAIN="shops.kuw1.com", QASSA_TENANT_BASE_DOMAIN="kuw1.com").stderr


# ---------- what is shown ----------
def test_only_listed_products_that_may_be_sold(noor):
    t, c = noor
    shown, hidden = product(t, "شاي ظاهر"), product(t, "شاي مخفي", listed=False)
    smoke, off, supply = product(t, "شاي تبغ", restricted="tobacco"), product(t, "شاي موقوف", is_active=False), product(t, "شاي صبغة", kind="supply")
    pack = product(t, "شاي علبة", type="bundle", qty=None)
    with tenant_context(t.id):
        BundleItem.objects.create(bundle=pack, component=smoke, qty=1)
    open_shop(t, c)
    for path in ("/", "/products", "/search?q=شاي", "/sitemap.xml"):
        text = visitor(t, path).content.decode()
        assert (f"/p/{shown.id}" in text) and not any(re.search(rf"/p/{p.id}\b", text) for p in (hidden, smoke, off, supply)), path
    for p in (hidden, smoke, off, supply, pack):
        assert visitor(t, f"/p/{p.id}").status_code == 404
    r = c.post("/api/v1/shop/products", {"ids": [hidden.id, smoke.id, off.id, supply.id], "listed": True}, format="json")
    assert r.status_code == 200 and visitor(t, f"/p/{hidden.id}").status_code == 200
    with tenant_context(t.id):
        assert not Listing.objects.filter(product__in=[]).exists() and c.get("/api/v1/shop/products?search=شاي").json()["count"] == 3     # shown, hidden, pack


def test_the_price_is_the_tills_price(noor):
    t, c = noor
    p, ask, free = product(t, "سعر", "2.000"), product(t, "بالاتفاق", "9.000", open_price=True), product(t, "بدون سعر", None)
    open_shop(t, c)
    assert "2.000" in visitor(t, f"/p/{p.id}").content.decode()
    with tenant_context(t.id):
        pl = PriceList.objects.create(name="عرض", priority=1)
        PriceListItem.objects.create(price_list=pl, product=p, method="percent", value=D("25"))
        from apps.inventory.services.pricing import Pricer
        till = Pricer(Branch.objects.first()).price(p).amount
    text = visitor(t, f"/p/{p.id}").content.decode()
    assert till == D("1.500") and "1.500" in text and "2.000" not in text
    facts = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', text)[1])
    assert facts["offers"]["price"] == "1.500" and facts["offers"]["availability"].endswith("InStock")
    for x in (ask, free):
        text = visitor(t, f"/p/{x.id}").content.decode()
        assert "اسأل عن السعر" in text and "9.000" not in text and '"offers"' not in text


def test_stock_says_enough_and_never_how_many(noor):
    t, c = noor
    many, few, none = product(t, "كثير", qty="4321"), product(t, "قليل", qty="3"), product(t, "نافد", qty="0")
    with tenant_context(t.id):
        held = product(t, "محجوز", qty="5")
        StockLevel.objects.filter(product=held).update(reserved=5)
        glass, box = product(t, "كوب", qty="7", listed=False), product(t, "طقم", qty=None, type="bundle")
        BundleItem.objects.create(bundle=box, component=glass, qty=4)
    open_shop(t, c)
    see = lambda p: visitor(t, f"/p/{p.id}").content.decode()       # noqa: E731
    assert 'class="state in"' in see(many) and "4321" not in see(many)
    assert 'class="state few"' in see(few) and 'class="state out"' in see(none) and 'class="state out"' in see(held) and 'class="state few"' in see(box)
    c.patch("/api/v1/shop", {"keep_back": 3}, format="json")
    assert 'class="state out"' in see(few) and 'class="state in"' in see(many)


def test_sizes_come_with_their_model(noor):
    t, c = noor
    shirt = product(t, "قميص", None, qty=None, type="variable")
    small = product(t, "قميص S", "5.000", "0", listed=False, parent=shirt, attributes={"size": "S"})
    product(t, "قميص M", "6.000", "9", listed=False, parent=shirt, attributes={"size": "M"})
    product(t, "قميص XL", "1.000", "9", listed=False, parent=shirt, attributes={"size": "XL"}, is_active=False)
    open_shop(t, c)
    text = visitor(t, f"/p/{shirt.id}").content.decode()
    assert "يبدأ من" in text and "5.000" in text and "6.000" in text and "XL" not in text and 'class="state in"' in text
    assert visitor(t, f"/p/{small.id}").status_code == 404      # part of its model, not a page


def test_categories_pages_and_search(noor):
    t, c = noor
    with tenant_context(t.id):
        ProductCategory.objects.all().delete()
        top = ProductCategory.objects.create(name_ar="مشروبات", name_en="Drinks")
        sub, empty = ProductCategory.objects.create(name_ar="ساخنة", parent=top), ProductCategory.objects.create(name_ar="فارغ")
        closed = ProductCategory.objects.create(name_ar="مغلق", is_active=False)
    p = product(t, "قهوة", category=sub, name_en="Coffee")
    for i in range(30):
        product(t, f"صنف {i:02}")
    lost = product(t, "في المغلق", category=closed)
    open_shop(t, c)
    home = visitor(t).content.decode()
    assert "مشروبات" in home and "فارغ" not in home
    assert f"/p/{p.id}" in visitor(t, f"/c/{top.id}").content.decode() and visitor(t, f"/c/{empty.id}").status_code == 404 and visitor(t, f"/p/{lost.id}").status_code == 404
    first, second = visitor(t, "/products").content.decode(), visitor(t, "/products?page=2").content.decode()
    ids = [set(re.findall(r"/p/(\d+)", x)) for x in (first, second)]
    assert (len(ids[0]), len(ids[1])) == (24, 7) and not ids[0] & ids[1] and "page=2" in first and "page=3" not in second
    assert visitor(t, "/products?page=3").status_code == 404
    for wrong in ("0", "-1", "x", "٢٢٢٢٢٢٢", "9" * 50, "²"):
        assert visitor(t, f"/products?page={wrong}").status_code in (200, 404)
    assert f"/p/{p.id}" in visitor(t, "/en/search?q=coffee").content.decode() and f"/p/{p.id}" not in visitor(t, "/search?q=شاي").content.decode()
    r = visitor(t, "/search", data={"q": '"><script>alert(1)</script>\x00'})
    assert r.status_code == 200 and "<script>alert" not in r.content.decode() and 'content="noindex"' in r.content.decode()


def test_what_the_company_types_stays_text(noor):
    t, c = noor
    bad = "</script><script>alert(1)</script><img src=x onerror=alert(2)>"
    p = product(t, bad[:100], description_ar=bad)
    open_shop(t, c, name_ar=bad[:80], about_ar=bad, address=bad, returns_ar=bad)
    for path in ("/", f"/p/{p.id}", "/returns", "/products"):
        r = visitor(t, path)
        text = r.content.decode()
        assert "<script>" not in text and "<img src=x" not in text, path
        assert text.count("</script>") == text.count('<script type="application/ld+json">')
        assert "script-src http" in r["Content-Security-Policy"] and "default-src 'none'" in r["Content-Security-Policy"]


def test_the_page_tells_who_sells_in_both_languages(noor):
    t, c = noor
    p = product(t, "عسل", name_en="Honey")
    open_shop(t, c)
    ar, en = visitor(t, f"/p/{p.id}").content.decode(), visitor(t, f"/en/p/{p.id}").content.decode()
    host = f"http://{t.slug}.{DOMAIN}"
    assert '<html lang="ar" dir="rtl">' in ar and '<html lang="en" dir="ltr">' in en and "عسل" in ar and "Honey" in en and "Noor Shop" in en
    for text in (ar, en):
        assert "L-123" in text and "22223333" in text and "حولي" in text and "https://wa.me/96555512345?text=" in text
        assert f'hreflang="ar" href="{host}/p/{p.id}"' in text and f'hreflang="en" href="{host}/en/p/{p.id}"' in text
    assert f'rel="canonical" href="{host}/en/p/{p.id}"' in en and "خلال 14" in visitor(t, "/returns").content.decode()
    css = re.search(r'rel="stylesheet" href="([^"]+)"', ar)[1]
    r = visitor(t, css)
    assert r["Content-Type"].startswith("text/css") and "immutable" in r["Cache-Control"] and visitor(t, "/_t/nope/1.css").status_code == 404
    missing = visitor(t, "/en/nothing/here")
    assert missing.status_code == 404 and "does not exist" in missing.content.decode()


# ---------- pictures ----------
def test_photos_and_logo(noor):
    t, c = noor
    p = product(t)
    open_shop(t, c)
    url = f"/api/v1/shop/products/{p.id}/photos"
    for _ in range(Photo.MOST):
        assert c.post(url, {"file": picture()}, format="multipart").status_code == 200
    assert code(c.post(url, {"file": picture()}, format="multipart")) == "shop_photos_limit"
    bad = io.BytesIO(b"<svg onload=alert(1)>")
    bad.name = "x.svg"
    assert code(c.post("/api/v1/shop/logo", {"file": bad}, format="multipart")) == "image_invalid"
    rows = c.get(url).json()
    r = c.get(rows[0]["image_url"])
    assert r.status_code == 200 and r["Content-Type"] == "image/jpeg"
    text = visitor(t, f"/p/{p.id}").content.decode()
    keys = re.findall(r'src="(/m/[^"]+)"', text)
    assert len(keys) == Photo.MOST and keys[0] in visitor(t).content.decode() and visitor(t, keys[0])["Content-Type"] == "image/jpeg"
    assert c.delete(f"/api/v1/shop/photos/{rows[0]['id']}").status_code == 204 and len(c.get(url).json()) == Photo.MOST - 1
    logo = c.post("/api/v1/shop/logo", {"file": picture("blue")}, format="multipart").json()["logo_url"]
    assert c.get(logo).status_code == 200 and "/m/" in visitor(t).content.decode()
    assert c.delete("/api/v1/shop/logo").json()["logo_url"] == "" and c.get(logo).status_code == 404


def test_choosing_many_at_once(noor):
    t, c = noor
    for i in range(5):
        product(t, f"تمر {i}", listed=False)
    product(t, "تمر تبغ", listed=False, restricted="tobacco")
    product(t, "ماء", listed=False)
    post = lambda **b: c.post("/api/v1/shop/products", b, format="json")        # noqa: E731
    assert post(everything=True, search="تمر", listed=True).json() == {"changed": 5}
    assert post(everything=True, search="تمر", listed=True).json() == {"changed": 0}
    got = c.get("/api/v1/shop/products?listed=yes").json()
    assert got["count"] == 5 and all(r["listed"] for r in got["results"]) and c.get("/api/v1/shop").json()["listed"] == 5
    assert post(ids=[got["results"][4]["id"]], featured=True).json() == {"changed": 1}
    open_shop(t, c)
    assert re.search(r"/p/(\d+)", visitor(t, "/products").content.decode())[1] == str(got["results"][4]["id"])      # featured first
    assert post(everything=True, listed=False).json() == {"changed": 5}
    for wrong in ({"listed": True}, {"ids": [1]}, {"ids": [], "listed": True}, {"ids": [1], "everything": True, "listed": True}):
        assert post(**wrong).status_code == 400


def test_a_long_page_costs_a_fixed_number_of_queries(noor, django_assert_max_num_queries):
    t, c = noor
    for i in range(24):
        product(t, f"صنف {i}")
    open_shop(t, c)
    visitor(t, "/products")
    with django_assert_max_num_queries(20):
        assert visitor(t, "/products").status_code == 200


def test_every_built_in_theme_has_its_pages():
    from apps.storefront.services.texts import TEXTS
    from apps.themes.services import builtin
    assert set(TEXTS["ar"]) == set(TEXTS["en"])
    for name in builtin.NAMES:
        ready = builtin.load(name)
        for page in ready.about["pages"]:
            assert ready.theme.render(page, {"t": TEXTS["ar"], "shop": {"name": "x"}, "product": {}}), page
    assert visit.PAGE == 24
