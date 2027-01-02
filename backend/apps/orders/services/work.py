"""What the shop does with an order. Until the goods leave it only holds them; then the ordinary invoice is written by the till's own checkout.

Brought to the customer: the invoice is issued unpaid when the driver takes the goods, and paid when the driver hands the money in. Until then the
sum is owed (AR_CUSTOMERS), never in the drawer. Not accepted at the door: a credit note, and the goods are back on the shelf.
The accountant has not approved this treatment yet (docs/ecommerce/QUESTIONS.md)."""
import logging
from datetime import timedelta
from decimal import ROUND_DOWN, Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.core.dates import business_date
from apps.core.errors import ConflictError, DomainError
from apps.core.money import money, qty_text
from apps.core.services.infra import lock_number
from apps.customers.models import Customer
from apps.features.services import cash
from apps.inventory.models import Product
from apps.inventory.services import stock
from apps.orders.models import Order, OrderLine
from apps.orders.services import cart
from apps.pos.services import sales
from apps.storefront.models import Shop
from apps.storefront.services import visit
from apps.tenancy.context import tenant_context

log = logging.getLogger("qassa.orders")
S = Order.Status
OVER = Decimal("1.1")       # what is weighed may come out this much heavier than ordered; the customer was told so before confirming
SERVICES = {"delivery_price": ("ONLINE-DELIVERY", "خدمة التوصيل", "Delivery"), "wrap_price": ("ONLINE-WRAP", "تغليف هدية", "Gift wrapping"),
            "install_price": ("ONLINE-INSTALL", "التركيب", "Installation")}


def _take(o: Order, *states) -> Order:
    """The order, locked, in one of these states: two people pressing at once do one thing."""
    o = Order.objects.select_for_update().get(id=o.id)
    if o.status not in states:
        raise ConflictError(code="order_state", details={"status": o.status})
    return o


def _let_go(o: Order) -> None:
    stock.lock_levels([pid for pid, _ in o.held], (o.branch_id, None))
    for pid, qty in o.held:
        stock.reserve(branch_id=o.branch_id, product_id=pid, warehouse_id=None, qty=-Decimal(qty))
    o.held, o.hold_until = [], None


def _done(o: Order, what: str, user, **data) -> Order:
    o.save()
    audit(f"order.{what}", tenant_id=o.tenant_id, actor=user, obj=o, data={"number": o.number, **data})
    return o


@transaction.atomic
def accept(o: Order, *, user) -> Order:
    o = _take(o, S.NEW)
    o.status, o.hold_until = S.PREPARING, None
    return _done(o, "accepted", user)


@transaction.atomic
def ready(o: Order, *, user) -> Order:
    o = _take(o, S.PREPARING)
    hours = Shop.objects.values_list("hold_hours", flat=True).first() or 48
    o.status, o.hold_until = S.READY, timezone.now() + timedelta(hours=hours) if o.how == Order.How.PICKUP else None
    return _done(o, "ready", user)


def _as_ordered(ln: OrderLine) -> dict:
    return ln.ordered or {"product": ln.product_id, "name_ar": ln.name_ar, "name_en": ln.name_en, "qty": qty_text(ln.qty), "unit_price": str(ln.unit_price), "total": str(ln.total)}


def _prepared(o: Order, ln: OrderLine, qty: Decimal, product_id: int | None) -> tuple:
    """Puts on the line what will really be sent. Returns what that takes from the shelf."""
    was = _as_ordered(ln)
    pid, most, agreed = product_id or was["product"], Decimal(was["qty"]), Decimal(was["total"])
    if pid != was["product"]:
        if o.missing != Order.Missing.SIMILAR:
            raise DomainError(code="order_no_substitute")
        if pid not in visit.orderable([pid]):
            raise DomainError(code="product_unknown")
    else:
        weighed = ln.product if ln.product_id == pid else Product.objects.select_related("base_unit").get(id=pid)
        if qty > (most * OVER if weighed.base_unit_id and weighed.base_unit.decimals else most):
            raise DomainError(code="order_more_than_ordered", details={"ordered": qty_text(most)})
    if qty == 0:
        ln.qty, ln.total, ln.ordered = qty, qty, was
        return ()
    x = cart.plan(o.branch, pid, qty, o.customer)
    if pid == was["product"]:
        ln.name_ar, ln.name_en, price = was["name_ar"], was["name_en"], Decimal(was["unit_price"])
    else:       # never dearer than what was agreed to, whatever it costs by itself
        p = Product.objects.get(id=pid)
        ln.name_ar, ln.name_en, price = p.name_ar, p.name_en, min(x["price"], (agreed / qty).quantize(Decimal("0.001"), ROUND_DOWN))
    if price <= 0:
        raise DomainError(code="price_required")
    ln.product_id, ln.qty, ln.unit_price, ln.total = pid, qty, price, money(price * qty)
    ln.ordered = None if pid == was["product"] and qty == most else was
    return x["needs"]


@transaction.atomic
def change(o: Order, *, lines: list[dict], user) -> Order:
    """While preparing: the real weight, fewer than ordered, or a similar product if the customer agreed to one. lines: [{line, qty, product}]. Lines not named stay.
    The promised delivery price stays too, even if the goods are now worth less than the zone's minimum."""
    o = _take(o, S.PREPARING, S.READY)
    asked, every, needs = {x["line"]: x for x in lines}, list(o.lines.select_related("product__base_unit").order_by("id")), []
    if set(asked) - {ln.id for ln in every}:
        raise DomainError(code="order_line_unknown")
    for ln in every:
        if x := asked.get(ln.id):
            needs += _prepared(o, ln, x["qty"], x.get("product"))
        elif ln.qty > 0:
            needs += cart.plan(o.branch, ln.product_id, ln.qty)["needs"]
    if not any(ln.qty > 0 for ln in every):
        raise DomainError(code="order_nothing_left")
    held = {}
    for p, n in needs:
        held[p.id] = held.get(p.id, Decimal("0")) + n
    until = o.hold_until
    stock.lock_levels([*held, *(pid for pid, _ in o.held)], (o.branch_id, None))
    _let_go(o)
    for pid in sorted(held):
        stock.reserve(branch_id=o.branch_id, product_id=pid, warehouse_id=None, qty=held[pid])
    before, o.held, o.hold_until = o.total, [[pid, str(held[pid])] for pid in sorted(held)], until
    o.goods_total = money(sum((ln.total for ln in every), Decimal("0")))
    o.total = money(o.goods_total + o.delivery_price + o.wrap_price + o.install_price)
    if o.how == Order.How.DELIVERY and o.total > before and cash.broken(cash.rules(o.branch), o.total, o.total):
        raise DomainError(code="order_cash")
    OrderLine.objects.bulk_update([ln for ln in every if ln.id in asked], ["product", "name_ar", "name_en", "qty", "unit_price", "total", "ordered"])
    return _done(o, "changed", user, before=str(before), total=str(o.total))


@transaction.atomic
def cancel(o: Order, *, by: str, reason="", user=None) -> Order:
    """The customer may until the shop accepts; the shop until the goods leave."""
    o = _take(o, *((S.NEW,) if by == "customer" else Order.HOLDING))
    if by == "shop" and not reason.strip():
        raise DomainError(code="reason_required")
    _let_go(o)
    o.status, o.ended_by, o.reason = S.CANCELLED, by, reason.strip()
    return _done(o, "cancelled", user, by=by)


def _customer(o: Order) -> Customer:
    """Who came by a trade link, or by the phone. A visitor typed it, so what the shop already knows of that number is left as it is."""
    if o.customer_id:
        return o.customer.current
    c = Customer.objects.select_related("merged_into").filter(phone=o.phone).first()
    return c.current if c else Customer.objects.create(phone=o.phone, full_name=o.name, preferred_language=o.lang)


def _service(price_field: str) -> Product:
    """Delivery, wrapping and installing are sold as products that nobody counts, so receipts, returns and tax treat them like any other line."""
    sku, ar, en = SERVICES[price_field]
    p, _ = Product.objects.get_or_create(sku=sku, defaults=dict(name_ar=ar, name_en=en, type=Product.Type.NONSTOCK, open_price=True))
    if not p.is_active:
        Product.objects.filter(id=p.id).update(is_active=True)
    return p


@transaction.atomic
def leave(o: Order, *, user, membership, payments=(), serials=None, driver="") -> Order:
    """The goods go out: with the driver, unpaid, or into the hands of the customer, who pays now."""
    o, today = _take(o, *Order.HOLDING), business_date()
    away = o.how == Order.How.DELIVERY
    if away and payments:
        raise DomainError(code="order_paid_at_door")
    if away and not driver.strip():
        raise DomainError(code="order_driver")
    # the same order of locks as the till: the invoice's number, then the shelf
    lock_number(o.tenant_id, f"invoice:{o.branch.legal_entity_id}:{today.year}")
    _let_go(o)
    pieces = serials or {}
    lines = [sales.LineIn(product_id=x.product_id, qty=x.qty, fixed_price=x.unit_price, unit_price=x.unit_price, serials=pieces.get(x.id, [])) for x in o.lines.filter(qty__gt=0).order_by("id")]
    lines += [sales.LineIn(product_id=_service(k).id, fixed_price=getattr(o, k), unit_price=getattr(o, k)) for k in SERVICES if getattr(o, k) > 0]
    o.invoice = sales.checkout(sales.CheckoutIn(branch=o.branch, lines=lines, payments=list(payments), customer_id=_customer(o).id, expected_total=o.total, note=o.number,
                                                with_driver=away), user=user, membership=membership)
    o.status, o.driver = (S.OUT, driver.strip()) if away else (S.DONE, "")
    return _done(o, "left", user, invoice=o.invoice.number, total=str(o.total))


@transaction.atomic
def paid(o: Order, *, user, payments) -> Order:
    """The driver is back with the money. What was already collected or returned on the invoice itself counts too."""
    o = _take(o, S.OUT)
    if sales.invoice_state(o.invoice)["balance"] > 0:
        sales.collect(o.invoice, list(payments), user=user)
    elif payments:
        raise DomainError(code="overpayment", details={"balance": "0.000"})
    if sales.invoice_state(o.invoice)["balance"] != 0:
        raise DomainError(code="order_not_paid")
    o.status = S.DONE
    return _done(o, "paid", user)


@transaction.atomic
def refused(o: Order, *, reason: str, user) -> Order:
    """Not accepted at the door. All of it comes back; a part of it is an ordinary return on the invoice."""
    o = _take(o, S.OUT)
    if sales.invoice_state(o.invoice)["paid"] != 0:
        raise DomainError(code="order_partly_paid")
    back = []
    for ln in o.invoice.lines.select_related("product").order_by("id"):
        gone = ln.credit_lines.aggregate(a=Sum("amount"), q=Sum("restock_qty"))
        left = ln.line_total - (gone["a"] or 0)
        if left > 0:
            back.append((ln.id, left, ln.qty - (gone["q"] or 0) if ln.product.stocked or ln.components else 0))
    if back:
        sales.credit_note(o.invoice, lines=back, reason=reason, refund=None, user=user)
    o.status, o.reason, o.ended_by = S.REFUSED, reason.strip(), "customer"
    return _done(o, "refused", user)


def expire(now=None) -> int:
    """Lets go what nobody accepted or collected in time."""
    n = 0
    # unscoped: a task for every company; each order is then handled inside its own
    for tenant_id, pk in list(Order.unscoped.filter(status__in=[S.NEW, S.READY], hold_until__lt=now or timezone.now()).order_by("id").values_list("tenant_id", "id")[:500]):
        try:
            with tenant_context(tenant_id), transaction.atomic():
                o = Order.objects.select_for_update(skip_locked=True).filter(id=pk, status__in=[S.NEW, S.READY], hold_until__lt=now or timezone.now()).first()
                if o is not None:
                    cancel(o, by="time")
                    n += 1
        except Exception:  # noqa: BLE001 — one order's trouble must not keep the others' goods
            log.exception("order %s of company %s", pk, tenant_id)
    return n
