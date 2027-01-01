"""What a visitor sees: which shop an address belongs to, its products with today's price and stock, as plain values for a theme."""
from decimal import Decimal
from urllib.parse import quote

from django.conf import settings
from django.core.cache import cache
from django.db.models import Q

from apps.features.services import resolve
from apps.features.services.goods import kinds_of
from apps.inventory.models import BundleItem, Product, ProductCategory, StockLevel
from apps.inventory.services.pricing import Pricer
from apps.storefront.models import Photo, Shop
from apps.tenancy.models import Tenant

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


def shop_at(host: str) -> Shop | None:
    label, _, base = host.partition(".")
    if not settings.SHOP_DOMAIN or base != settings.SHOP_DOMAIN:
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


# ---------- products ----------
def sellable():
    """Products that may be listed at all. Tobacco and the like never are."""
    return Product.objects.filter(kind=Product.Kind.RETAIL, parent=None, is_active=True, restricted="")


def shown():
    return sellable().filter(listing__isnull=False).filter(Q(category=None) | Q(category__is_active=True)).select_related("category", "brand", "base_unit")


def orderable(ids) -> dict[int, Product]:
    """Which of these may be put in an order: a listed product, or a size of a listed model. Sold out or without a price is for the caller."""
    rows = (Product.objects.filter(id__in=ids, is_active=True, kind=Product.Kind.RETAIL).exclude(type=Product.Type.VARIABLE)
            .filter(Q(id__in=shown().values("id")) | Q(parent_id__in=shown().values("id"))).select_related("base_unit", "parent"))
    barred = kinds_of(rows)
    return {p.id: p for p in rows if not barred[p.id]}


def search(qs, text: str):
    for word in text[:60].split()[:5]:
        qs = qs.filter(Q(name_ar__icontains=word) | Q(name_en__icontains=word) | Q(brand__name_ar__icontains=word) | Q(brand__name_en__icontains=word))
    return qs


class Goods:
    """Prices and stock for a page of products, loaded together."""

    def __init__(self, shop: Shop, lang: str, base: str, origin: str):
        self.shop, self.lang, self.base, self.origin = shop, lang, base, origin      # base: "" or "/en"; origin: https://the-shop
        self.pricer = Pricer(shop.branch)

    def name(self, row):
        return (self.lang == "en" and row.name_en) or row.name_ar

    def _load(self, rows):
        models = [p.id for p in rows if p.type == Product.Type.VARIABLE]
        self.variants = {}
        for v in Product.objects.filter(parent_id__in=models, is_active=True).select_related("base_unit", "parent").order_by("id") if models else ():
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
        return None if p.open_price else self.pricer.price(p).amount

    def _card(self, p) -> dict:
        kinds = [v for v in self.variants.get(p.id, []) if v.id not in self.barred]
        options = [{"id": v.id, "name": " / ".join(str(x) for x in v.attributes.values()) or self.name(v), "price": self._price(v), "state": self._state(v)} for v in kinds]
        if p.type == Product.Type.VARIABLE:
            prices = [o["price"] for o in options if o["price"] is not None]
            price, state = min(prices, default=None), next((s for s in ("in", "few") if any(o["state"] == s for o in options)), "out")
            several = len(set(prices)) > 1
        else:
            price, state, several = self._price(p), self._state(p), False
        return {"id": p.id, "url": f"{self.base}/p/{p.id}", "name": self.name(p), "image": f"/m/{self.first[p.id]}.jpg" if p.id in self.first else "", "price": price, "from": several, "state": state,
                "unit": self.name(p.base_unit) if p.base_unit_id and p.base_unit.decimals else "", "options": options, "step": "0.25" if p.base_unit_id and p.base_unit.decimals > 1 else "1"}

    def cards(self, rows) -> list[dict]:
        rows = list(rows)
        self._load(rows)
        return [self._card(p) for p in rows if p.id not in self.barred]

    def full(self, p) -> dict | None:
        found = self.cards([p])
        if not found:
            return None
        pictures = [f"/m/{p.image_key}.jpg"] if p.image_key else []
        text = f"{found[0]['name']}\n{self.origin}{found[0]['url']}"
        return {**found[0], "text": (self.lang == "en" and p.description_en) or p.description_ar, "brand": self.name(p.brand) if p.brand_id else "", "sku": p.sku,
                "images": pictures + [f"/m/{k}.jpg" for k in Photo.objects.filter(product=p).order_by("id").values_list("key", flat=True)],
                "category": {"name": self.name(p.category), "url": f"{self.base}/c/{p.category_id}"} if p.category_id else None,
                "whatsapp": whatsapp(self.shop, text)}


def whatsapp(shop, text="") -> str:
    return f"https://wa.me/{shop.whatsapp}" + (f"?text={quote(text)}" if text else "") if shop.whatsapp else ""


# ---------- categories ----------
def categories(goods: Goods) -> list[dict]:
    """The top categories that lead to something."""
    rows = {c.id: c for c in ProductCategory.objects.filter(is_active=True).order_by("sort", "id")}
    top = set()
    for cid in shown().exclude(category=None).order_by().values_list("category_id", flat=True).distinct():
        seen = set()
        while cid in rows and cid not in seen:
            seen.add(cid)
            if rows[cid].parent_id is None:
                top.add(cid)
            cid = rows[cid].parent_id
    return [{"id": i, "name": goods.name(c), "url": f"{goods.base}/c/{i}"} for i, c in rows.items() if i in top]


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
    """(company, file) behind an unguessable key: a product's picture, one of its further photos or a shop's logo. The caller checks the company."""
    for model, name, file in ((Product, "image_key", "image"), (Photo, "key", "image"), (Shop, "logo_key", "logo")):
        row = model.unscoped.select_related("tenant").filter(**{name: key}).exclude(**{file: ""}).first()      # unscoped: asked for without a sign-in, by key alone
        if row:
            return row.tenant, getattr(row, file)
    return None, None
