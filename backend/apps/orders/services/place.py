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
from apps.orders.services import cart, slots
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
    wrap: Decimal = ZERO
    install: Decimal = ZERO
    gift: bool = False
    installs: bool = False
    time: slots.Choice | None = None

    @property
    def total(self):
        return money(self.goods + self.delivery + self.wrap + self.install)


def installable(rows) -> bool:
    """Something in the cart can be installed by the shop."""
    return any(x is not None and x.installs for x in (visit.listing(r.product) for r in rows if r.product))


def chosen(shop, who: dict):
    """The shop at the branch the visitor collects from."""
    if who["how"] != Order.How.PICKUP or not who.get("branch") or who["branch"] == shop.branch_id:
        return shop
    branch = next((b for b in visit.points(shop) if b.id == who["branch"]), None)
    if branch is None:
        raise DomainError(code="order_branch")
    return visit.at(shop, branch)


def offer(shop, wanted, who: dict, customer=None) -> Offer:
    """What this cart costs, brought or collected, with what was asked besides it; refused when it cannot be had that way. `shop` is already at the chosen branch."""
    how, zone_id = who["how"], who.get("zone")
    if how not in ways(shop):
        raise DomainError(code="order_way")
    rows = cart.price(shop, wanted, customer)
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
    gift, install = shop.gift_wrap and bool(who.get("gift")), zone is not None and bool(who.get("install")) and installable(rows)
    out = Offer(rows, goods, delivery, zone, wrap=shop.wrap_price if gift else ZERO, install=shop.install_price if install else ZERO, gift=gift, installs=install,
                time=slots.pick(shop, who.get("slot") or "") if zone else None)
    if how == Order.How.DELIVERY:       # paid to the driver: the shop's own limit, then the law's for its kind of goods
        if shop.cod_max is not None and out.total > shop.cod_max or cash.broken(cash.rules(shop.branch), out.total, out.total):
            raise DomainError(code="order_cash")
    return out


def place(shop, *, wanted: dict, who: dict, attempt, seen_total: Decimal, lang: str, customer=None) -> Order:
    """seen_total: what the visitor agreed to. A different sum is never charged: they are asked again."""
    return again_after_deadlock(lambda: _place(shop, wanted, who, attempt, seen_total, lang, customer))


@transaction.atomic
def _place(shop, wanted, who, attempt, seen_total, lang, customer):
    if not visit.selling(shop):
        raise DomainError(code="order_shut")
    year = business_date().year
    lock_number(shop.tenant_id, f"order:{year}")       # one order at a time in a shop: the counts below and a second press are then certain
    if again := Order.objects.filter(attempt=attempt).first():
        return again
    waiting = Order.objects.filter(status=Order.Status.NEW)
    if waiting.filter(phone=who["phone"]).count() >= WAITING_PER_PHONE or waiting.count() >= WAITING_PER_SHOP:
        raise DomainError(code="order_too_many")
    shop = chosen(shop, who)
    first = cart.price(shop, wanted, customer)
    stock.lock_levels({p.id for r in first for p, _ in r.needs}, (shop.branch_id, None))
    got = offer(shop, wanted, who, customer)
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
        customer=customer, gift=got.gift, gift_message=who.get("gift_message", "") if got.gift else "", wrap_price=got.wrap, install=got.installs, install_price=got.install,
        missing=who.get("missing", "") if shop.substitutes else "", day=got.time and got.time.day, slot_start=got.time and got.time.slot.start, slot_end=got.time and got.time.slot.end,
        held=[[pid, str(held[pid])] for pid in sorted(held)], hold_until=timezone.now() + timedelta(hours=shop.hold_hours), **there)
    OrderLine.objects.bulk_create([OrderLine(tenant_id=o.tenant_id, order=o, product=r.product, name_ar=r.product.name_ar, name_en=r.product.name_en, qty=r.qty, unit_price=r.price, total=r.total)
                                   for r in got.rows])
    audit("order.placed", tenant_id=o.tenant_id, obj=o, data={"number": o.number, "total": str(o.total)})
    return o
