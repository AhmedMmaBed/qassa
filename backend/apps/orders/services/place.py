"""A visitor's cart becomes an order: priced again here, and its goods kept on the shelf."""
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.core.money import money
from apps.core.services.infra import again_after_deadlock, lock_number, next_number
from apps.features.services import cash
from apps.inventory.services import stock
from apps.orders.models import DeliveryZone, Order, OrderLine
from apps.orders.services import cart
from apps.storefront.services import visit

ZERO = Decimal("0")
WAITING_PER_PHONE, WAITING_PER_SHOP = 3, 200       # anyone can order without paying: goods must not all be held by one of them


def zones():
    return DeliveryZone.objects.filter(is_active=True).order_by("name_ar", "id")


def ways(shop) -> list[str]:
    return [w for w, on in (("delivery", shop.delivers and zones().exists()), ("pickup", shop.pickup)) if on]


@dataclass
class Offer:
    rows: list
    goods: Decimal
    delivery: Decimal
    zone: DeliveryZone | None

    @property
    def total(self):
        return money(self.goods + self.delivery)


def offer(shop, wanted, how: str, zone_id=None) -> Offer:
    """What this cart costs, brought or collected; refused when it cannot be had that way."""
    if how not in ways(shop):
        raise DomainError(code="order_way")
    rows = cart.price(shop, wanted)
    if not rows:
        raise DomainError(code="order_empty")
    if any(r.problem for r in rows):
        raise DomainError(code="order_changed")
    goods, delivery, zone = cart.total(rows), ZERO, None
    if how == Order.How.DELIVERY:
        zone = zones().filter(id=zone_id).first() if zone_id else None
        if zone is None:
            raise DomainError(code="order_zone")
        if goods < zone.minimum:
            raise DomainError(code="order_minimum", details={"minimum": str(zone.minimum)})
        delivery = ZERO if zone.free_from is not None and goods >= zone.free_from else zone.price
    out = Offer(rows, goods, delivery, zone)
    if how == Order.How.DELIVERY:       # paid to the driver: the shop's own limit, then the law's for its kind of goods
        if shop.cod_max is not None and out.total > shop.cod_max or cash.broken(cash.rules(shop.branch), out.total, out.total):
            raise DomainError(code="order_cash")
    return out


def place(shop, *, wanted: dict, who: dict, attempt, seen_total: Decimal, lang: str) -> Order:
    """seen_total: what the visitor agreed to. A different sum is never charged: they are asked again."""
    return again_after_deadlock(lambda: _place(shop, wanted, who, attempt, seen_total, lang))


@transaction.atomic
def _place(shop, wanted, who, attempt, seen_total, lang):
    if not visit.selling(shop):
        raise DomainError(code="order_shut")
    year = business_date().year
    lock_number(shop.tenant_id, f"order:{year}")       # one order at a time in a shop: the counts below and a second press are then certain
    if again := Order.objects.filter(attempt=attempt).first():
        return again
    waiting = Order.objects.filter(status=Order.Status.NEW)
    if waiting.filter(phone=who["phone"]).count() >= WAITING_PER_PHONE or waiting.count() >= WAITING_PER_SHOP:
        raise DomainError(code="order_too_many")
    first = cart.price(shop, wanted)
    stock.lock_levels({p.id for r in first for p, _ in r.needs}, (shop.branch_id, None))
    got = offer(shop, wanted, who["how"], who.get("zone"))
    if got.total != seen_total:
        raise DomainError(code="order_price")
    held = {}
    for r in got.rows:
        for p, n in r.needs:
            held[p.id] = held.get(p.id, ZERO) + n
    for pid in sorted(held):
        stock.reserve(branch_id=shop.branch_id, product_id=pid, warehouse_id=None, qty=held[pid])
    there = {k: who.get(k, "") for k in ("area", "block", "street", "building")} if got.zone else {}
    o = Order.objects.create(
        branch=shop.branch, number=f"WEB-{year}-{next_number(shop.tenant_id, f'order:{year}'):06d}", attempt=attempt, how=who["how"], lang=lang, name=who["name"],
        phone=who["phone"], note=who.get("note", ""), zone_name=got.zone.name_ar if got.zone else "", goods_total=got.goods, delivery_price=got.delivery, total=got.total,
        held=[[pid, str(held[pid])] for pid in sorted(held)], hold_until=timezone.now() + timedelta(hours=shop.hold_hours), **there)
    OrderLine.objects.bulk_create([OrderLine(tenant_id=o.tenant_id, order=o, product=r.product, name_ar=r.product.name_ar, name_en=r.product.name_en, qty=r.qty, unit_price=r.price, total=r.total)
                                   for r in got.rows])
    audit("order.placed", tenant_id=o.tenant_id, obj=o, data={"number": o.number, "total": str(o.total)})
    return o
