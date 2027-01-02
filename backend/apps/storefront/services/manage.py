"""What the company does with its shop: fill it in, open it, choose its products and add pictures."""
import uuid

from django.conf import settings
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.db import transaction

from apps.audit.services.log import record as audit
from apps.catalog.services.images import to_jpeg
from apps.core.errors import DomainError
from apps.inventory.models import Product
from apps.storefront.models import Listing, Photo, Shop
from apps.features.services import resolve
from apps.storefront.services import design, visit
from apps.tenancy.services.review import InReview
from apps.themes.services import builtin


def missing(shop: Shop) -> list[str]:
    return [f for f in Shop.NEEDED if not getattr(shop, f)]


# what usually matters to each kind of shop, by the theme made for it. A suggestion on the company's screen: every shop may use all of them
SUITS = {"atelier": ["charts", "photos"], "fresh": ["slots", "substitutes"], "circuit": ["specs", "installs"], "bloom": ["gift_wrap", "slots", "quotes"],
         "depot": ["hide_prices", "quotes", "min_qty"], "basic": ["pickup_branches", "installs", "specs", "slots"]}


def suits(shop: Shop) -> list[str]:
    activity = resolve.resolve(shop.tenant_id, shop.branch_id).activity if shop.branch_id else None
    return SUITS[builtin.suited(activity.code)] if activity else []


def values_of(product: Product) -> list[str]:
    """The colours and sizes its variants have."""
    rows = product.variants.filter(is_active=True).order_by("id").values_list("attributes", flat=True)
    return list(dict.fromkeys(str(v) for a in rows for v in a.values()))


@transaction.atomic
def save(tenant, values: dict, actor) -> Shop:
    Shop.objects.get_or_create(tenant=tenant)
    shop = Shop.objects.select_for_update().get(tenant=tenant)
    was = shop.is_open
    for k, v in values.items():
        setattr(shop, k, v)
    if shop.is_open:        # an open shop cannot lose what the law asks for either
        if gone := missing(shop):
            raise DomainError(code="shop_incomplete", details={"missing": gone})
        if not was:
            if tenant.in_review:      # opened on the site by somebody our team has not looked at yet: shown to nobody
                raise InReview()
            if not settings.SHOP_DOMAIN:
                raise DomainError(code="shop_no_address")
            if reason := visit.why_closed(shop):
                raise DomainError(code=reason)
    if shop.sells and not (shop.pickup or shop.delivers):
        raise DomainError(code="shop_no_way")
    shop.save()
    if shop.is_open and not was:
        design.publish_first(shop, actor)
    cache.delete(f"shop-closed:{shop.tenant_id}:{shop.branch_id}")
    if was != shop.is_open:
        audit("shop.opened" if shop.is_open else "shop.closed", tenant_id=tenant.id, actor=actor, obj=shop, data={"licence_number": shop.licence_number})
    return shop


@transaction.atomic
def list_products(products, *, listed: bool | None, featured: bool | None, actor) -> int:
    """Puts these products in the shop or takes them out. Returns how many changed; what may not be sold online is never among them."""
    ids = list(products.values_list("id", flat=True))
    n = 0
    if listed is False:
        n = Listing.objects.filter(product_id__in=ids).delete()[0]
    else:
        have = set(Listing.objects.filter(product_id__in=ids).values_list("product_id", flat=True))
        if listed:
            new = [Listing(tenant_id=p.tenant_id, product=p) for p in visit.sellable().filter(id__in=set(ids) - have)]
            Listing.objects.bulk_create(new, ignore_conflicts=True)
            n = len(new)
        if featured is not None:
            n = max(n, Listing.objects.filter(product_id__in=ids).update(featured=featured))
    if n and listed is not None:
        audit("shop.products_listed" if listed else "shop.products_unlisted", tenant_id=products.first().tenant_id, actor=actor, data={"count": n, "ids": ids[:50]})
    return n


def add_photo(product: Product, f) -> Photo:
    data, key = to_jpeg(f), uuid.uuid4()
    with transaction.atomic():
        Product.objects.select_for_update().get(id=product.id)      # two uploads at once cannot both be the last allowed
        if Photo.objects.filter(product=product).count() >= Photo.MOST:
            raise DomainError(code="shop_photos_limit", details={"max": Photo.MOST})
        photo = Photo(product=product, key=key)
        photo.image.save(f"{product.tenant_id}-{key.hex}.jpg", ContentFile(data), save=False)
        photo.save()
    return photo


def remove_photo(photo: Photo):
    f = photo.image
    photo.delete()
    transaction.on_commit(lambda: f.delete(save=False))


def set_logo(shop: Shop, f):
    old, shop.logo_key = (shop.logo.name, shop.logo.storage), uuid.uuid4() if f else None
    if f:
        shop.logo.save(f"{shop.tenant_id}-{shop.logo_key.hex}.jpg", ContentFile(to_jpeg(f, side=400)), save=False)
    else:
        shop.logo = ""
    shop.save(update_fields=["logo", "logo_key", "updated_at"])
    if old[0]:
        old[1].delete(old[0])
