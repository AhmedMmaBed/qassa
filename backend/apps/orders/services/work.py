"""What the shop does with an order. Until the goods leave it only holds them; then the ordinary invoice is written by the till's own checkout.

Brought to the customer: the invoice is issued unpaid when the driver takes the goods, and paid when the driver hands the money in. Until then the
sum is owed (AR_CUSTOMERS), never in the drawer. Not accepted at the door: a credit note, and the goods are back on the shelf.
The accountant has not approved this treatment yet (docs/ecommerce/QUESTIONS.md)."""
import logging
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.core.dates import business_date
from apps.core.errors import ConflictError, DomainError
from apps.core.services.infra import lock_number
from apps.customers.models import Customer
from apps.inventory.models import Product
from apps.inventory.services import stock
from apps.orders.models import Order
from apps.pos.services import sales
from apps.storefront.models import Shop
from apps.tenancy.context import tenant_context

log = logging.getLogger("qassa.orders")
S = Order.Status
DELIVERY_SKU = "ONLINE-DELIVERY"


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
    """By the phone. A visitor typed it, so what the shop already knows of that number is left as it is."""
    c = Customer.objects.select_related("merged_into").filter(phone=o.phone).first()
    return c.current if c else Customer.objects.create(phone=o.phone, full_name=o.name, preferred_language=o.lang)


def _delivery() -> Product:
    """Delivery is sold as a product that nobody counts, so receipts, returns and tax treat it like any other line."""
    p, _ = Product.objects.get_or_create(sku=DELIVERY_SKU, defaults=dict(name_ar="خدمة التوصيل", name_en="Delivery", type=Product.Type.NONSTOCK, open_price=True))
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
    lines = [sales.LineIn(product_id=x.product_id, qty=x.qty, fixed_price=x.unit_price, unit_price=x.unit_price, serials=pieces.get(x.id, [])) for x in o.lines.order_by("id")]
    if o.delivery_price > 0:
        lines.append(sales.LineIn(product_id=_delivery().id, fixed_price=o.delivery_price, unit_price=o.delivery_price))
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
