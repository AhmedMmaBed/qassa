"""What a visitor sees: which shop an address belongs to, its products with today's price and stock, as plain values for a theme."""
import copy
import re
from decimal import Decimal
from urllib.parse import quote

from django.conf import settings
from django.core.cache import cache
from django.db.models import F, Q
from django.utils import timezone

from apps.core.money import qty_text
from apps.features.services import resolve
from apps.features.services.goods import kinds_of
from apps.inventory.models import BundleItem, Product, ProductCategory, StockLevel
from apps.inventory.services.pricing import Pricer
from apps.storefront.models import Photo, Picture, Preview, Shop
from apps.storefront.services.texts import TEXTS
from apps.tenancy.models import Branch, Tenant

PAGE, FEW = 24, 3
FEATURE = "ecommerce"


# ---------- the shop ----------
def address(tenant) -> str:
    return f"{tenant.slug}.{settings.SHOP_DOMAIN}" if settings.SHOP_DOMAIN else ""


def why_closed(shop: Shop) -> str:
    """Why this shop may not be open, whatever its owner chose; empty when it may."""
    if FEATURE not in resolve.anywhere(shop.tenant_id):
        return "feature_disabled"
    activity = resolve.resolve(shop.tenant_id, shop.branch_id).activity
    return "shop_regulated" if activity is not None and activity.regulated else ""      # nothing marks a medicine yet, so a pharmacy cannot leave them out


def _label(host: str) -> str:
    label, _, base = host.partition(".")
    return label if settings.SHOP_DOMAIN and base == settings.SHOP_DOMAIN else ""


def previewed(host: str, key) -> tuple[Shop | None, Preview | None]:
    """The shop whose draft this key opens, open to visitors or not. The address has to be the same company's."""
    # unscoped: this lookup is what decides the tenant
    pass_ = (Preview.unscoped.filter(key=key, until__gt=timezone.now(), tenant__slug=_label(host) or None, tenant__in_review=False)
             .exclude(tenant__status=Tenant.Status.SUSPENDED).first())
    shop = pass_ and Shop.unscoped.select_related("tenant", "branch").filter(tenant_id=pass_.tenant_id).first()
    if not shop:
        return None, None
    if shop.branch is None:       # designing may come before the shop's details
        shop.branch = Branch.unscoped.filter(tenant_id=shop.tenant_id, is_active=True, business_type="retail").order_by("id").first()
    return (shop, pass_) if shop.branch and not why_closed(shop) else (None, None)


def shop_at(host: str) -> Shop | None:
    label = _label(host)
    if not label:
        return None
    # unscoped: this lookup is what decides the tenant
    shop = (Shop.unscoped.select_related("tenant", "branch").filter(tenant__slug=label, tenant__in_review=False, is_open=True, branch__is_active=True)
            .exclude(tenant__status=Tenant.Status.SUSPENDED).first())
    if shop is None:
        return None
    key = f"shop-closed:{shop.tenant_id}:{shop.branch_id}"
    reason = cache.get(key)
    if reason is None:
        reason = why_closed(shop)
        cache.set(key, reason, 60)
    return None if reason else shop


def selling(shop: Shop) -> bool:
    """It takes orders now. A company whose subscription ended still shows its goods, but nothing new is written for it."""
    return shop.sells and shop.tenant.writable


def quoting(shop: Shop) -> bool:
    return shop.quotes and shop.tenant.writable


def points(shop: Shop) -> list[Branch]:
    """Where an order may be collected: the shop's own branch first."""
    more = Branch.objects.filter(id__in=shop.pickup_branches, is_active=True, business_type="retail").exclude(id=shop.branch_id).order_by("id")
    return [shop.branch, *(b for b in more if not why_closed(at(shop, b)))]


def at(shop: Shop, branch: Branch) -> Shop:
    """The same shop selling from another branch's shelf, at that branch's prices. Never saved."""
    other = copy.copy(shop)
    other.branch = branch
    return other


def where(shop: Shop, branch: Branch, lang: str) -> str:
    """A branch as a customer reads it. The shop's own branch is at the shop's address."""
    address = shop.address if branch.id == shop.branch_id else " ".join(branch.address.split())
    return " — ".join(x for x in ((lang == "en" and branch.name_en) or branch.name_ar, address) if x)


# ---------- products ----------
def sellable():
    """Products that may be listed at all. Tobacco and the like never are."""
    return Product.objects.filter(kind=Product.Kind.RETAIL, parent=None, is_active=True, restricted="")


def shown():
    return sellable().filter(listing__isnull=False).filter(Q(category=None) | Q(category__is_active=True)).select_related("category", "brand", "base_unit", "listing")


def pieces():
    """What can be put in an order: a listed product, or a size of a listed model."""
    return (Product.objects.filter(is_active=True, kind=Product.Kind.RETAIL).exclude(type=Product.Type.VARIABLE)
            .filter(Q(id__in=shown().values("id")) | Q(parent_id__in=shown().values("id"))).select_related("base_unit", "parent", "listing", "parent__listing"))


def orderable(ids) -> dict[int, Product]:
    """Which of these may be put in an order. Sold out or without a price is for the caller."""
    rows = pieces().filter(id__in=ids)
    barred = kinds_of(rows)
    return {p.id: p for p in rows if not barred[p.id]}


def listing(p: Product):
    """How the shop lists it: a size is listed by its model."""
    return getattr(p.parent if p.parent_id else p, "listing", None)


def table(text: str) -> list[list[str]]:
    """Lines of cells parted by | or a tab, every line as long as the longest."""
    rows = [[c.strip() for c in re.split(r"[|\t]", line)] for line in text.splitlines()[:40] if line.strip()]
    wide = min(max((len(x) for x in rows), default=0), 12)
    return [(x + [""] * wide)[:wide] for x in rows]


def specs(text: str) -> list[dict]:
    """"name: value" lines."""
    parts = (line.partition(":") for line in text.splitlines()[:40])
    return [{"name": n.strip(), "value": v.strip()} for n, _, v in parts if n.strip() and v.strip()]


def search(qs, text: str):
    for word in text[:60].split()[:5]:
        qs = qs.filter(Q(name_ar__icontains=word) | Q(name_en__icontains=word) | Q(brand__name_ar__icontains=word) | Q(brand__name_en__icontains=word))
    return qs


class Goods:
    """Prices and stock for a page of products, loaded together."""

    def __init__(self, shop: Shop, lang: str, base: str, origin: str, files: str = ""):
        self.shop, self.lang, self.base, self.origin = shop, lang, base, origin      # base: "" or "/en"; origin: https://the-shop
        self.files = files                                                           # where pictures are: a preview has its own, since the shop may not be open yet
        self.pricer = Pricer(shop.branch)
        self.t = TEXTS[lang]

    def picture(self, key) -> str:
        return f"{self.files}/m/{key}.jpg" if key else ""

    def name(self, row):
        return (self.lang == "en" and row.name_en) or row.name_ar

    def _load(self, rows):
        models = [p.id for p in rows if p.type == Product.Type.VARIABLE]
        self.variants = {}
        for v in Product.objects.filter(parent_id__in=models, is_active=True).select_related("base_unit", "parent", "parent__listing").order_by("id") if models else ():
            self.variants.setdefault(v.parent_id, []).append(v)
        every = [*rows, *(v for vs in self.variants.values() for v in vs)]
        self.barred = {i for i, kinds in kinds_of(every).items() if kinds}
        self.parts = {}
        for b in BundleItem.objects.filter(bundle_id__in=[p.id for p in every if p.type == Product.Type.BUNDLE]).select_related("component"):
            self.parts.setdefault(b.bundle_id, []).append(b)
        # a product with no picture of its own is shown by the first of its further photos
        self.first = {p.id: p.image_key for p in rows if p.image_key}
        for i, k in Photo.objects.filter(product_id__in=[p.id for p in rows if not p.image_key]).order_by("id").values_list("product_id", "key"):
            self.first.setdefault(i, k)
        ids = {p.id for p in every} | {b.component_id for bs in self.parts.values() for b in bs}
        # the shelf only, as at the till: goods in a store room are not for sale yet
        self.shelf = {lv.product_id: lv.available for lv in StockLevel.objects.filter(branch=self.shop.branch, warehouse=None, product_id__in=ids)}

    def _left(self, p) -> Decimal | None:
        """How many can be promised; None when nobody counts them."""
        if p.type == Product.Type.BUNDLE:
            sets = [self.shelf.get(b.component_id, Decimal(0)) // b.qty for b in self.parts.get(p.id, []) if b.component.stocked]
            return min(sets) - self.shop.keep_back if sets else None
        return self.shelf.get(p.id, Decimal(0)) - self.shop.keep_back if p.stocked else None

    def _state(self, p) -> str:
        left = self._left(p)
        if left is None:
            return "in"
        return "out" if left <= 0 else "few" if left <= FEW and not (p.base_unit_id and p.base_unit.decimals) else "in"

    def _price(self, p) -> Decimal | None:
        """None: it is not told here. The cart refuses such a product by the same rules (apps/orders/services/cart.py)."""
        x = listing(p)
        return None if p.open_price or self.shop.hide_prices or (x and x.on_request) else self.pricer.price(p).amount

    def _take(self, price, state) -> str:
        """What a visitor can do with it: buy it, ask what it costs, or neither."""
        if price is not None:
            return "buy" if state != "out" and selling(self.shop) else ""
        return "quote" if quoting(self.shop) else ""

    def _least(self, p) -> Decimal | None:
        x = listing(p)
        return x.min_qty if x and x.min_qty else None

    def _card(self, p) -> dict:
        kinds = [v for v in self.variants.get(p.id, []) if v.id not in self.barred]
        options = [{"id": v.id, "name": " / ".join(str(x) for x in v.attributes.values()) or self.name(v), "price": self._price(v), "state": self._state(v), "image": self.picture(v.image_key), "values": [str(x) for x in v.attributes.values()]} for v in kinds]
        for o in options:
            o["take"] = self._take(o["price"], o["state"])
        if p.type == Product.Type.VARIABLE:
            prices = [o["price"] for o in options if o["price"] is not None]
            price, state = min(prices, default=None), next((s for s in ("in", "few") if any(o["state"] == s for o in options)), "out")
            several = len(set(prices)) > 1
        else:
            price, state, several = self._price(p), self._state(p), False
        return {"id": p.id, "url": f"{self.base}/p/{p.id}", "name": self.name(p), "image": self.picture(self.first.get(p.id)), "sku": p.sku, "brand": self.name(p.brand) if p.brand_id else "", "price": price, "from": several, "state": state,
                "unit": self.name(p.base_unit) if p.base_unit_id and p.base_unit.decimals else "", "options": options, "step": "0.25" if p.base_unit_id and p.base_unit.decimals > 1 else "1", "least": qty_text(self._least(p) or 1), "minimum": qty_text(self._least(p)) if self._least(p) else "",
                "take": next((o["take"] for o in options if o["take"]), "") if p.type == Product.Type.VARIABLE else self._take(price, state)}

    def cards(self, rows) -> list[dict]:
        rows = list(rows)
        self._load(rows)
        return [self._card(p) for p in rows if p.id not in self.barred]

    def full(self, p) -> dict | None:
        found = self.cards([p])
        if not found:
            return None
        card, en = found[0], self.lang == "en"
        shots = [{"id": "0", "url": self.picture(p.image_key), "option": ""}] if p.image_key else []
        shots += [{"id": str(x.id), "url": self.picture(x.key), "option": x.option} for x in Photo.objects.filter(product=p).order_by("id")]
        for o in card["options"]:       # a colour leads to its own photo; a size that has a picture of its own brings it along
            o["shot"] = next((x["id"] for x in shots if x["option"] and x["option"] in o["values"]), "")
            if o["image"] and not o["shot"]:
                o["shot"] = f"v{o['id']}"
                shots.append({"id": o["shot"], "url": o["image"], "option": o["name"]})
        text = f"{card['name']}\n{self.origin}{card['url']}"
        x = p.listing
        facts = specs((en and x.specs_en) or x.specs_ar)
        if p.warranty_months:
            facts.append({"name": self.t["warranty"], "value": self.t["months"].replace("#", str(p.warranty_months))})
        chart = x.size_chart
        return {**card, "text": (en and p.description_en) or p.description_ar, "images": [s["url"] for s in shots], "shots": shots, "specs": facts, "installs": x.installs,
                "chart": {"name": self.name(chart), "rows": table(chart.rows)} if chart else None, "tiers": self._tiers(p, card), "branches": self._places(p),
                "category": {"name": self.name(p.category), "url": f"{self.base}/c/{p.category_id}"} if p.category_id else None,
                "whatsapp": whatsapp(self.shop, text)}

    def _tiers(self, p, card) -> list[dict]:
        """Cheaper from so many on. Not for a model: each of its sizes has its own price."""
        return [{"from": qty_text(q), "price": amount} for q, amount in self.pricer.steps(p)] if card["price"] is not None and p.type != Product.Type.VARIABLE else []

    def _places(self, p) -> list[dict]:
        """Where it can be collected, when there is a choice."""
        every = points(self.shop) if self.shop.pickup and self.shop.pickup_branches else []
        out = []
        for b in every if len(every) > 1 else ():
            there = Goods(at(self.shop, b), self.lang, self.base, self.origin, self.files)
            out += [{"name": where(self.shop, b, self.lang), "state": c["state"]} for c in there.cards([p])]
        return out


def whatsapp(shop, text="") -> str:
    return f"https://wa.me/{shop.whatsapp}" + (f"?text={quote(text)}" if text else "") if shop.whatsapp else ""


# ---------- categories ----------
def categories(goods: Goods) -> list[dict]:
    """The top categories that lead to something, each with the picture of one of its products."""
    rows = {c.id: c for c in ProductCategory.objects.filter(is_active=True).order_by("sort", "id")}
    top = {}
    for cid, key in (shown().exclude(category=None).order_by("category_id", F("image_key").asc(nulls_last=True)).distinct("category_id")
                     .values_list("category_id", "image_key")):
        seen = set()
        while cid in rows and cid not in seen:
            seen.add(cid)
            if rows[cid].parent_id is None:
                top[cid] = top.get(cid) or key
            cid = rows[cid].parent_id
    return [{"id": i, "name": goods.name(c), "url": f"{goods.base}/c/{i}", "image": goods.picture(top[i])} for i, c in rows.items() if i in top]


def below(category_id: int) -> set[int]:
    """A category and everything under it."""
    children = {}
    for i, parent in ProductCategory.objects.filter(is_active=True).values_list("id", "parent_id"):
        children.setdefault(parent, []).append(i)
    out, todo = set(), [category_id]
    while todo:
        i = todo.pop()
        if i not in out:
            out.add(i)
            todo += children.get(i, [])
    return out


# ---------- pictures ----------
def picture(key):
    """(company, file) behind an unguessable key: a product's picture, one of its further photos, a shop's logo or a picture of its sections. The caller checks the company."""
    for model, name, file in ((Product, "image_key", "image"), (Photo, "key", "image"), (Shop, "logo_key", "logo"), (Picture, "key", "image")):
        row = model.unscoped.select_related("tenant").filter(**{name: key}).exclude(**{file: ""}).first()      # unscoped: asked for without a sign-in, by key alone
        if row:
            return row.tenant, getattr(row, file)
    return None, None
