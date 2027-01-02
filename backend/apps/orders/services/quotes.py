"""Price requests: what a visitor wants to know the price of. The answer is an ordinary quotation, priced by a person, or a call."""
from django.db import transaction

from apps.audit.services.log import record as audit
from apps.core.errors import ConflictError, DomainError
from apps.core.money import money, qty_text
from apps.core.services.infra import lock_number
from apps.orders.models import QuoteRequest
from apps.orders.services import cart
from apps.orders.services.place import WAITING_PER_PHONE, WAITING_PER_SHOP
from apps.pos.services import quotations, sales
from apps.storefront.services import visit


def askable(rows) -> list:
    return [r for r in rows if r.product is not None and r.problem not in ("gone", "qty")]


@transaction.atomic
def ask(shop, *, wanted: dict, who: dict, attempt, customer=None) -> QuoteRequest:
    if not visit.quoting(shop):
        raise DomainError(code="order_shut")
    lock_number(shop.tenant_id, "quote-requests")
    if again := QuoteRequest.objects.filter(attempt=attempt).first():
        return again
    waiting = QuoteRequest.objects.filter(is_open=True)
    if waiting.filter(phone=who["phone"]).count() >= WAITING_PER_PHONE or waiting.count() >= WAITING_PER_SHOP:
        raise DomainError(code="order_too_many")
    rows = askable(cart.price(shop, wanted, customer))
    if not rows:
        raise DomainError(code="order_empty")
    q = QuoteRequest.objects.create(branch=shop.branch, attempt=attempt, name=who["name"], phone=who["phone"], note=who.get("note", ""), customer=customer, lines=[
        {"product": r.product_id, "name_ar": r.product.name_ar, "name_en": r.product.name_en, "options": " / ".join(str(v) for v in r.product.attributes.values()) if r.product.parent_id else "", "qty": qty_text(r.qty)}
        for r in rows])
    audit("quote.asked", tenant_id=q.tenant_id, obj=q)
    return q


def _take(q: QuoteRequest) -> QuoteRequest:
    q = QuoteRequest.objects.select_for_update().get(id=q.id)
    if not q.is_open:
        raise ConflictError(code="quote_answered")
    return q


@transaction.atomic
def answer(q: QuoteRequest, *, prices: dict, valid_days: int, user, membership) -> QuoteRequest:
    """prices: {position in the request: price of one}. A position left out is not offered."""
    q = _take(q)
    if not prices or set(prices) - set(range(len(q.lines))):
        raise DomainError(code="order_line_unknown")
    lines = [sales.LineIn(product_id=q.lines[i]["product"], qty=q.lines[i]["qty"], override_price=money(p), unit_price=money(p)) for i, p in sorted(prices.items())]
    q.quotation = quotations.create(sales.CheckoutIn(branch=q.branch, lines=lines, customer_id=q.customer_id, note=q.note), valid_days=valid_days, customer_name=f"{q.name} {q.phone}", user=user, membership=membership)
    return _close(q, "answered", user)


@transaction.atomic
def close(q: QuoteRequest, *, user) -> QuoteRequest:
    return _close(_take(q), "closed", user)


def _close(q, what, user):
    q.is_open = False
    q.save(update_fields=["is_open", "quotation"])
    audit(f"quote.{what}", tenant_id=q.tenant_id, actor=user, obj=q)
    return q
