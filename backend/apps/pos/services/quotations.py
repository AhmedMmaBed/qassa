"""Quotations: priced once by the same engine as a sale, then honoured until their date."""
from datetime import timedelta
from decimal import Decimal

from django.db import transaction

from apps.audit.services.log import record as audit
from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.core.money import money, qty_text
from apps.core.services.infra import next_number
from apps.customers.models import Customer
from apps.pos.models import Quotation


def create(data, *, valid_days: int, customer_name: str, user, membership) -> Quotation:
    from apps.pos.services import sales
    if not data.lines:
        raise DomainError(code="invoice_empty")
    if any(not ln.product_id for ln in data.lines):
        raise DomainError(code="quotation_products_only")
    today = business_date()
    customer = None
    if data.customer_id:
        customer = Customer.objects.filter(id=data.customer_id).first() or sales._raise("customer_unknown")
    with transaction.atomic():
        planned = sales._plan_lines(data, data.branch, today, customer, need_stock=False)
        by = data.approver or (membership if membership.has_perm("pos.discount.override") else None)
        over = [c for c, hit in (("price_override_forbidden", any(p["changed"] for p in planned)),
                                 ("discount_over_limit", any(p["disc"] * 100 > membership.discount_limit_percent * p["gross"] for p in planned)),
                                 ("price_below_minimum", any(sales._too_cheap(p) for p in planned))) if hit]
        if over and by is None:
            raise DomainError(code=over[0])
        lines = [{"product_id": p["product"].id, "unit_id": p["unit"].id if p["unit"] else None, "name_ar": p["name_ar"], "name_en": p["name_en"],
                  "unit_name": p["unit_name"], "qty": qty_text(p["ln"].qty), "unit_price": str(p["price"]),
                  "discount": str(money(p["disc"] + p.get("promo", Decimal("0")))), "total": str(money(sales._net(p)))} for p in planned]
        subtotal, total = (money(sum((v for v in vals), Decimal("0"))) for vals in ([p["gross"] for p in planned], [sales._net(p) for p in planned]))
        q = Quotation.objects.create(
            branch=data.branch, number=f"QT-{today.year}-{next_number(data.branch.tenant_id, f'quotation:{today.year}'):06d}", customer=customer,
            customer_name=customer_name.strip(), note=data.note.strip(), valid_until=today + timedelta(days=valid_days), lines=lines, subtotal=subtotal,
            discount_total=money(subtotal - total), total=total, approved_by=by.user if over else None, created_by=user)
        audit("pos.quotation.created", tenant_id=q.tenant_id, actor=user, obj=q, data={"number": q.number, "total": str(total)})
    return q


def apply(data, today) -> Quotation:
    """Lock the quotation and put its lines, at its prices, in place of the cart."""
    from apps.pos.services.sales import LineIn
    q = Quotation.objects.select_for_update().filter(id=data.quotation_id, branch=data.branch).first()
    if q is None:
        raise DomainError(code="quotation_unknown")
    if q.status != Quotation.Status.OPEN:
        raise DomainError(code="quotation_not_open")
    if q.valid_until < today:
        raise DomainError(code="quotation_expired")
    pieces = {ln.product_id: ln.serials for ln in data.lines if ln.serials}       # which pieces are handed over is known only now
    data.lines = [LineIn(product_id=x["product_id"], unit_id=x["unit_id"], qty=x["qty"], discount=Decimal(x["discount"]), fixed_price=Decimal(x["unit_price"]),
                         unit_price=Decimal(x["unit_price"]), serials=pieces.get(x["product_id"], [])) for x in q.lines]
    return q


def sold(q: Quotation, inv) -> None:
    Quotation.objects.filter(id=q.id).update(status=Quotation.Status.SOLD, invoice=inv)


def cancel(q: Quotation, user) -> Quotation:
    if not Quotation.objects.filter(id=q.id, status=Quotation.Status.OPEN).update(status=Quotation.Status.CANCELLED):
        raise DomainError(code="quotation_not_open")
    audit("pos.quotation.cancelled", tenant_id=q.tenant_id, actor=user, obj=q, data={"number": q.number})
    q.refresh_from_db()
    return q
