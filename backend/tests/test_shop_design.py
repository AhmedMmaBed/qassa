"""How a shop looks: the draft, publishing, going back, the sections, the themes and the preview."""
import re
import uuid
from datetime import timedelta
from html import unescape

import pytest
from django.test import Client, override_settings
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.features.models import Activity, TenantProfile
from apps.inventory.models import Brand, ProductCategory
from apps.storefront.models import Design, Listing, Picture, Preview
from apps.storefront.services import sections
from apps.storefront.services.texts import TEXTS
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Tenant
from apps.themes.services import builtin
from tests.conftest import add_member, client_for
from tests.test_features import code
from tests.test_storefront import DOMAIN, VISITORS, _place, open_shop, picture, product, shop_company, visitor  # noqa: F401

URL = "/api/v1/shop/design"
LOOK = {"colour": "#123456", "font": "classic", "corners": "round"}


@pytest.fixture
def noor(db):
    return shop_company()


def draft(c):
    return c.get(URL).json()


def put(c, **kw):
    return c.put(URL, {"revision": draft(c)["revision"], **kw}, format="json")


def publish(c):
    return c.post(f"{URL}/publish", {"revision": draft(c)["revision"]}, format="json")


def section(kind, **values):
    return {"id": kind[:6], "type": kind, "on": True, "values": values}


def words(ar, en=""):
    return {"ar": ar, "en": en}


def upload(c):
    return c.post(f"{URL}/pictures", {"file": picture()}, format="multipart")


def body(t, path="/"):
    r = visitor(t, path)
    assert r.status_code == 200, r.content
    return unescape(r.content.decode())


# ---------- draft, publish, back ----------
def test_visitors_see_a_design_only_when_it_is_published(noor):
    t, c = noor
    product(t)
    open_shop(t, c)
    r = put(c, theme="bloom", look=LOOK, sections=[section("hero", title=words("أهلًا بكم", "Welcome"))])
    assert r.status_code == 200 and r.json()["changed"] and r.json()["theme"] == "bloom"
    assert "أهلًا بكم" not in body(t)
    assert publish(c).json()["changed"] is False
    page = body(t)
    assert "أهلًا بكم" in page and "--accent:#123456" in page and 'data-font="classic"' in page and "/_t/bloom/" in page
    assert "Welcome" in body(t, "/en/")
    assert AuditLog.objects.filter(tenant_id=t.id, action="shop.design_published").count() == 1


def test_publishing_twice_makes_one_version(noor):
    t, c = noor
    put(c, look=LOOK)
    publish(c)
    publish(c)
    assert Design.unscoped.filter(tenant=t).count() == 1


def test_two_people_do_not_undo_each_other(noor):
    _, c = noor
    old = draft(c)["revision"]
    assert c.put(URL, {"revision": old, "theme": "fresh"}, format="json").status_code == 200
    for r in (c.put(URL, {"revision": old, "theme": "depot"}, format="json"), c.post(f"{URL}/publish", {"revision": old}, format="json")):
        assert r.status_code == 409 and code(r) == "design_changed"
    assert draft(c)["theme"] == "fresh"


def test_an_older_design_comes_back_as_a_draft(noor):
    t, c = noor
    open_shop(t, c)
    put(c, theme="fresh", sections=[section("text", text=words("النص القديم"))])
    publish(c)
    put(c, theme="depot", sections=[section("text", text=words("النص الجديد"))])
    publish(c)
    old = c.get(f"{URL}/choices").json()["published"][1]
    r = c.post(f"{URL}/versions/{old['id']}/restore", {"revision": draft(c)["revision"]}, format="json")
    assert r.status_code == 200 and r.json()["theme"] == "fresh" and r.json()["changed"]
    assert "النص الجديد" in body(t)
    publish(c)
    assert "النص القديم" in body(t) and "النص الجديد" not in body(t)


def test_going_back_leaves_out_what_is_gone(noor):
    t, c = noor
    key = upload(c).json()
    with tenant_context(t.id):
        cat = ProductCategory.objects.create(name_ar="قسم")
    put(c, sections=[section("hero", picture=key["key"], goto=f"c/{cat.id}"), section("gallery", pictures=[key["key"]]), section("products", source="category", category=cat.id)])
    publish(c)
    put(c, sections=[section("hero")])
    publish(c)
    assert c.delete(f"{URL}/pictures/{key['id']}").status_code == 204
    with tenant_context(t.id):
        cat.delete()
    old = c.get(f"{URL}/choices").json()["published"][1]
    r = c.post(f"{URL}/versions/{old['id']}/restore", {"revision": draft(c)["revision"]}, format="json")
    hero, gallery, goods = (s["values"] for s in r.json()["sections"])
    assert (hero["picture"], hero["goto"], gallery["pictures"], goods["category"]) == ("", "", [], None)


def test_a_category_deleted_since_does_not_stop_the_editor(noor):
    t, c = noor
    with tenant_context(t.id):
        cat = ProductCategory.objects.create(name_ar="قسم")
    put(c, sections=[section("products", source="category", category=cat.id), section("hero", goto=f"c/{cat.id}")])
    with tenant_context(t.id):
        cat.delete()
    d = draft(c)
    assert d["sections"][0]["values"]["category"] is None and d["sections"][1]["values"]["goto"] == ""
    assert put(c, sections=d["sections"]).status_code == 200


def test_only_so_many_old_designs_are_kept(noor, monkeypatch):
    t, c = noor
    monkeypatch.setattr(Design, "KEPT", 3)
    for i in range(5):
        put(c, look={**LOOK, "colour": f"#00000{i}"})
        publish(c)
    assert sorted(d.look["colour"] for d in Design.unscoped.filter(tenant=t)) == ["#000002", "#000003", "#000004"]


def test_discarding_returns_to_what_visitors_see(noor):
    _, c = noor
    put(c, theme="fresh")
    publish(c)
    put(c, theme="depot")
    r = c.delete(URL)
    assert r.json()["theme"] == "fresh" and r.json()["changed"] is False


def test_changing_the_theme_loses_nothing(noor):
    _, c = noor
    put(c, theme="atelier", options={"atelier": {"frame": "square"}}, sections=[section("perks", one=words("توصيل سريع"))])
    before = draft(c)
    put(c, theme="depot")
    put(c, theme="atelier")
    after = draft(c)
    assert (after["sections"], after["options"], after["look"]) == (before["sections"], before["options"], before["look"])


# ---------- who may ----------
def test_permissions(noor):
    t, c = noor
    put(c, theme="fresh")
    publish(c)
    pic, version = upload(c).json()["id"], Design.unscoped.get(tenant=t).id
    rev = {"revision": draft(c)["revision"]}
    calls = [("get", URL, None), ("put", URL, rev), ("delete", URL, None), ("get", f"{URL}/choices", None), ("post", f"{URL}/publish", rev), ("post", f"{URL}/versions/{version}/restore", rev),
             ("post", f"{URL}/preview", {}), ("post", f"{URL}/pictures", {}), ("delete", f"{URL}/pictures/{pic}", None)]
    with tenant_context(t.id):
        branch = Branch.objects.first()
    viewer = client_for(add_member(t, "store@noor.test", "inventory_officer", branch), t)
    for method, url, data in calls:
        assert getattr(Client(), method)(url).status_code in (401, 403), url
        seen = getattr(viewer, method)(url, data, **({"format": "multipart"} if url.endswith("pictures") else {"format": "json"}))
        assert seen.status_code == (200 if method == "get" or url.endswith("preview") else 403), (method, url)
    assert draft(c)["theme"] == "fresh" and Picture.unscoped.filter(id=pic).exists()


def test_another_company_is_out_of_reach(noor):
    t, c = noor
    other, oc = shop_company("owner@other.test", "Other")
    put(oc, theme="fresh")
    publish(oc)
    theirs, version = upload(oc).json(), Design.unscoped.get(tenant=other).id
    with tenant_context(other.id):
        cat = ProductCategory.objects.create(name_ar="قسمهم")
    rev = {"revision": draft(c)["revision"]}
    assert oc.post(f"{URL}/versions/{version}/restore", {"revision": draft(oc)["revision"]}, format="json").status_code == 200      # theirs to use
    assert c.post(f"{URL}/versions/{version}/restore", rev, format="json").status_code == 404
    assert c.delete(f"{URL}/pictures/{theirs['id']}").status_code == 404 and Picture.unscoped.filter(id=theirs["id"]).exists()
    for bad in (section("hero", picture=theirs["key"]), section("hero", goto=f"c/{cat.id}"), section("products", source="category", category=cat.id), section("gallery", pictures=[theirs["key"]])):
        assert code(put(c, sections=[bad])) == "design_invalid"
    assert c.get(f"{URL}/choices").json()["pictures"] == [] and not Design.unscoped.filter(tenant=t).exists()


def test_without_the_feature_there_is_nothing(noor):
    from apps.features.services import manage
    t, c = noor
    manage.set_tenant_feature(t, "ecommerce", enabled=False, actor=None)
    assert c.get(URL).status_code == 403 and c.post(f"{URL}/preview", {}, format="json").status_code == 403


# ---------- what may be typed ----------
@pytest.mark.parametrize("bad", [
    {"theme": "../basic"}, {"theme": "other"}, {"look": {**LOOK, "colour": "red"}}, {"look": {**LOOK, "colour": "#fff;}"}}, {"look": {**LOOK, "font": "comic"}}, {"look": {"colour": "#123456"}},
    {"options": {"atelier": {"frame": "x\" onload="}}}, {"options": {"atelier": {"other": "tall"}}}, {"options": {"nobody": {"a": "b"}}},
    {"sections": [{"type": "script"}]}, {"sections": [{"type": ["hero"]}]}, {"sections": [{"type": "hero", "values": []}]}, {"sections": [section("hero", title="text")]},
    {"sections": [section("hero", title=words("x" * 81))]}, {"sections": [section("hero", title={"ar": 5})]}, {"sections": [section("hero", goto="https://evil.test")]},
    {"sections": [section("hero", goto="c/1/../../")]}, {"sections": [section("hero", picture="../../etc/passwd")]}, {"sections": [section("gallery", pictures="x")]},
    {"sections": [section("gallery", pictures=[["x"]])]}, {"sections": [section("products", count="9999")]}, {"sections": [section("products", category=True)]}, {"sections": [section("text")] * 16}])
def test_what_does_not_fit_is_refused(noor, bad):
    t, c = noor
    assert put(c, **bad).status_code in (400, 422)
    assert not Design.unscoped.filter(tenant=t).exists()


def test_odd_ids_and_letters_are_put_right(noor):
    _, c = noor
    got = put(c, sections=[{"id": '"><script>', "type": "hero", "values": {"title": words("مر\x00حبا  بكم"), "unknown": 1}}, {"id": "a", "type": "text"}, {"id": "a", "type": "text"}]).json()["sections"]
    ids = [s["id"] for s in got]
    assert len(set(ids)) == 3 and all(re.fullmatch("[a-z0-9]{1,12}", i) for i in ids)
    assert got[0]["values"]["title"]["ar"] == "مرحبا بكم" and "unknown" not in got[0]["values"]


def test_what_the_company_types_stays_text(noor):
    t, c = noor
    open_shop(t, c)
    evil = '<script>alert(1)</script><img src=x onerror=alert(1)>'
    put(c, sections=[section("hero", title=words(evil)), section("perks", one=words(evil[:55])), section("text", text=words(evil)), section("banner", title=words(evil), button=words("<b>x</b>"))])
    publish(c)
    page = visitor(t).content.decode()
    assert "<script>alert" not in page and "<img src=x" not in page and "<b>x</b>" not in page and "&lt;script&gt;" in page


# ---------- sections ----------
def test_every_section_in_every_theme(noor):
    """The same content in all six: a change of theme hides nothing."""
    t, c = noor
    key = upload(c).json()["key"]
    with tenant_context(t.id):
        cat, brand = ProductCategory.objects.create(name_ar="أجبان", name_en="Cheese"), Brand.objects.create(name_ar="المراعي", name_en="Almarai")
    p = product(t, "جبنة", category=cat, brand=brand, sku="CH-1", description_ar="الوزن: 200 جم\nبلد المنشأ: الكويت")
    product(t, "لبن")
    with tenant_context(t.id):
        Listing.objects.filter(product=p).update(featured=True)
    open_shop(t, c)
    rows = [section("hero", title=words("عنوان أول"), text=words("كلام"), picture=key), section("products", title=words("مختارات"), source="featured"), section("categories", title=words("تصفح")),
            section("banner", title=words("عرض كبير"), picture=key, side="end", goto="whatsapp"), section("perks", one=words("توصيل مجاني")), section("gallery", title=words("صور المحل"), pictures=[key]),
            section("brands", title=words("ماركات")), section("text", title=words("من نحن"), text=words("نص طويل")), section("contact", title=words("كلمنا"))]
    for name in builtin.NAMES:
        put(c, theme=name, sections=rows)
        publish(c)
        page = body(t)
        for text in ("عنوان أول", "كلام", "مختارات", "جبنة", "1.250", "تصفح", "أجبان", "عرض كبير", "توصيل مجاني", "صور المحل", "ماركات", "المراعي", "من نحن", "نص طويل", "كلمنا", "L-123"):
            assert text in page, (name, text)
        assert page.count(f"/m/{key}.jpg") >= 3 and "https://wa.me/" in page, name
        assert [m for m in re.findall(r'id="s-(\w+)"', page)] == [r["id"] for r in rows], name
        for path in ("/products", f"/c/{cat.id}", "/search?q=جبنة", f"/p/{p.id}"):
            assert "جبنة" in body(t, path), (name, path)
        assert "200 جم" in body(t, f"/p/{p.id}") and "Cheese" in body(t, "/en/")
    assert visitor(t, f"/m/{key}.jpg").status_code == 200


def test_a_section_with_nothing_to_show_is_left_out(noor):
    t, c = noor
    open_shop(t, c)
    put(c, sections=[section("hero"), section("products", source="featured", title=words("المميزة")), section("categories", title=words("الأقسام هنا")), section("gallery", title=words("الصور هنا")),
                     section("brands", title=words("الماركات هنا")), {**section("text", text=words("مخفي")), "on": False}])
    publish(c)
    page = body(t)
    assert not any(x in page for x in ("المميزة", "الأقسام هنا", "الصور هنا", "الماركات هنا", "مخفي"))
    assert "<h1>متجر النور</h1>" in page       # nothing typed: the shop's own name


def test_products_of_a_section(noor):
    t, c = noor
    with tenant_context(t.id):
        top = ProductCategory.objects.create(name_ar="طعام")
        under = ProductCategory.objects.create(name_ar="جبن", parent=top)
    product(t, "جبنة بيضاء", category=under)
    product(t, "صابون")
    product(t, "تبغ", category=under, restricted="tobacco")
    open_shop(t, c)
    put(c, sections=[section("products", source="category", category=top.id)])
    publish(c)
    page = body(t)
    assert "جبنة بيضاء" in page and "صابون" not in page and "تبغ" not in page and f'href="/c/{top.id}"' in page


def test_a_full_home_page_costs_a_fixed_number_of_queries(noor, django_assert_max_num_queries):
    t, c = noor
    for i in range(20):
        product(t, f"صنف {i}")
    open_shop(t, c)
    put(c, sections=[{**section("products", count="12", source=s), "id": f"p{i}"} for i, s in enumerate(["new", "featured", "new", "new"])] + [section("categories"), section("brands")])
    publish(c)
    visitor(t)
    with django_assert_max_num_queries(25):
        body(t)


# ---------- themes ----------
def test_a_new_shop_begins_with_the_theme_of_its_kind(noor):
    t, c = noor
    with tenant_context(t.id):
        profile = TenantProfile.objects.get(tenant=t)
    for activity, theme in (("clothing", "atelier"), ("grocery", "fresh"), ("mobiles", "circuit"), ("flowers", "bloom"), ("distribution", "depot"), ("toys", "basic")):
        profile.activity = Activity.objects.get(code=activity)
        profile.save()
        assert draft(c)["theme"] == theme
    product(t)
    open_shop(t, c)
    assert "/_t/basic/" in body(t) and Design.unscoped.get(tenant=t).theme == "basic"       # opening published it


def test_opening_leaves_a_waiting_draft_alone(noor):
    t, c = noor
    put(c, theme="depot")
    open_shop(t, c)
    assert Design.unscoped.get(tenant=t).published_at is None and "/_t/basic/" in body(t)


def test_every_activity_has_one_theme():
    from apps.features.catalogue import ACTIVITIES
    named = [a for n in builtin.NAMES for a in builtin.load(n).about["activities"]]
    assert sorted(named) == sorted(a[1] for a in ACTIVITIES)


def test_every_theme_is_complete():
    for name in builtin.NAMES:
        about = builtin.load(name).about
        assert about["name"] == name and set(about["start"]) <= set(sections.SECTIONS)
        assert all(about[k] for k in ("name_ar", "name_en", "for_ar", "for_en"))
        for o in about["options"]:
            assert re.fullmatch("[a-z]+", o["key"]) and o["key"] not in ("font", "corners") and len(o["values"]) == len(o["names_ar"]) == len(o["names_en"])
            assert f"[data-{o['key']}=" in builtin.load(name).css, (name, o["key"])


def test_a_theme_no_longer_offered_is_shown_as_the_plain_one(noor):
    t, c = noor
    product(t)
    open_shop(t, c)
    put(c, theme="fresh")
    publish(c)
    Design.unscoped.filter(tenant=t).update(theme="gone")
    assert "/_t/basic/" in body(t) and draft(c)["theme"] == "basic"


def test_styles_and_fonts_are_served_from_the_shop(noor):
    t, c = noor
    open_shop(t, c)
    for name in builtin.NAMES:
        r = visitor(t, builtin.load(name).css_path)
        assert r.status_code == 200 and "immutable" in r["Cache-Control"] and "http" not in r.content.decode().replace("https", "http")
        for font in re.findall(r"url\(([^)]+)\)", r.content.decode()):
            assert visitor(t, font).status_code == 200, font
    assert visitor(t, "/_t/fonts/other.woff2").status_code == 404


# ---------- pictures ----------
def test_pictures(noor, monkeypatch):
    t, c = noor
    monkeypatch.setattr(Picture, "MOST", 2)
    a, b = upload(c).json(), upload(c).json()
    assert code(upload(c)) == "design_pictures"
    assert code(c.post(f"{URL}/pictures", {}, format="multipart")) == "image_invalid"
    assert Client().get(a["image_url"]).status_code == 200
    put(c, sections=[section("hero", picture=a["key"])])
    assert code(c.delete(f"{URL}/pictures/{a['id']}")) == "design_picture_used"
    publish(c)
    put(c, sections=[section("hero")])
    assert code(c.delete(f"{URL}/pictures/{a['id']}")) == "design_picture_used"      # visitors still see it
    assert c.delete(f"{URL}/pictures/{b['id']}").status_code == 204


# ---------- the preview ----------
def ask(c, origin="https://app.test"):
    r = c.post(f"{URL}/preview", {}, format="json", headers={"origin": origin})
    assert r.status_code == 200, r.content
    return r.json()["url"].removeprefix("https://")


def look_at(address, host=None):
    own, _, path = address.partition("/")
    with override_settings(**VISITORS):
        return Client().get(f"/{path}", headers={"host": host or own})


def test_a_draft_is_looked_at_before_the_shop_is_open(noor):
    t, c = noor
    p = product(t, "عسل")
    key = upload(c).json()["key"]
    put(c, theme="bloom", sections=[section("hero", title=words("قريبًا"), picture=key), section("products")])
    url = ask(c)
    r = look_at(url)
    page = unescape(r.content.decode())
    assert r.status_code == 200 and "قريبًا" in page and "عسل" in page and TEXTS["ar"]["preview"] in page and "noindex" in page
    assert r["Cache-Control"] == "no-store"
    csp = r["Content-Security-Policy"]
    assert "frame-ancestors https://app.test" in csp and "form-action 'self'" not in csp and "script-src" in csp
    root = "/" + url.partition("/")[2].rstrip("/")
    links = [x for x in re.findall(r'(?:href|src|action)="(/[^"]*)"', page) if not x.startswith("/_t/")]
    assert links and all(x.startswith(root) for x in links), links       # nobody walks out of the preview
    host = url.partition("/")[0]
    for x in {x for x in links}:
        assert look_at(host + x).status_code == 200, x
    assert look_at(f"{url}p/{p.id}").status_code == 200 and "Draft" in look_at(f"{url}en/").content.decode()
    assert visitor(t).status_code == 404 and visitor(t, f"/m/{key}.jpg").status_code == 404      # and the shop is still shut


def test_a_preview_follows_the_draft_and_orders_nothing(noor):
    t, c = noor
    p = product(t)
    open_shop(t, c, sells=True)
    url = ask(c)
    put(c, sections=[section("text", text=words("جديد تمامًا"))])
    assert "جديد تمامًا" in unescape(look_at(url).content.decode()) and "جديد تمامًا" not in body(t)
    page = unescape(look_at(f"{url}p/{p.id}").content.decode())
    assert f'action="/{url.partition("/")[2]}cart"' in page
    assert TEXTS["ar"]["preview_cart"] in unescape(look_at(f"{url}cart").content.decode())


def test_who_a_preview_opens_for(noor):
    t, c = noor
    other, oc = shop_company("owner@other.test", "Other")
    open_shop(other, oc)
    url = ask(c)
    path = url.partition("/")[2]
    assert look_at(url).status_code == 200
    assert look_at(url, host=f"{other.slug}.{DOMAIN}").status_code == 404 and look_at(url, host="app.test").status_code == 404
    assert look_at(url.replace(path, f"_p/{uuid.uuid4()}/")).status_code == 404
    Tenant.objects.filter(id=t.id).update(in_review=True)
    assert look_at(url).status_code == 404 and code(c.post(f"{URL}/preview", {}, format="json")) == "in_review"
    Tenant.objects.filter(id=t.id).update(in_review=False, status="suspended")
    assert look_at(url).status_code == 404
    Tenant.objects.filter(id=t.id).update(status="active")
    Preview.unscoped.filter(tenant=t).update(until=timezone.now() - timedelta(seconds=1))
    assert look_at(url).status_code == 404
    ask(c)
    assert Preview.unscoped.filter(tenant=t).count() == 1       # old ones are cleared away


@pytest.mark.parametrize("origin", ["null", "https://a.test; script-src *", "https://a.test https://b.test", "https://" + "a" * 300 + ".test", "javascript:x"])
def test_only_an_address_may_frame_a_preview(noor, origin):
    assert code(noor[1].post(f"{URL}/preview", {}, format="json", headers={"origin": origin})) == "design_invalid"


def test_no_preview_without_a_shops_domain(noor, settings):
    settings.SHOP_DOMAIN = ""
    assert code(noor[1].post(f"{URL}/preview", {}, format="json")) == "shop_no_address"
