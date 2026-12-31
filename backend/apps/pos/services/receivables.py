"""What customers owe: limits, due dates, statements and payments on account. The numbers are the invoices', never a second balance."""
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import DecimalField, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce

from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.core.money import money
from apps.customers.models import Customer
from apps.features.services import resolve
from apps.pos.models import BadDebt, BadDebtBack, CreditNote, Invoice, Payment
from apps.pos.services import rounding

ZERO = Decimal("0.000")
MONEY = DecimalField(max_digits=18, decimal_places=3)


def _sum(qs, field="amount", to="invoice"):
    """A sum of the invoice's rows, as a subquery: joining two of them would multiply both."""
    return Coalesce(Subquery(qs.filter(**{to: OuterRef("pk")}).order_by().values(to).annotate(s=Sum(field)).values("s"), output_field=MONEY), Value(ZERO), output_field=MONEY)


def with_balance(qs):
    """Adds `due`: what is still owed on each invoice."""
    return qs.annotate(due=F("total") + F("tip") - _sum(CreditNote.objects.all(), "total") - _sum(Payment.objects.filter(direction="in"), rounding.SETTLED)
                       + _sum(Payment.objects.filter(direction="out"), rounding.SETTLED)
                       - _sum(BadDebt.objects.all()) + _sum(BadDebtBack.objects.all(), to="bad_debt__invoice"))


def open_invoices(customer, legal_entity_id=None):
    qs = Invoice.objects.filter(customer_id__in=customer.all_ids, is_credit=True)
    if legal_entity_id:
        qs = qs.filter(legal_entity_id=legal_entity_id)
    return with_balance(qs).filter(due__gt=0).order_by("business_date", "id")


def owed(customer, legal_entity_id=None) -> Decimal:
    return money(open_invoices(customer, legal_entity_id).aggregate(s=Sum("due"))["s"] or ZERO)


def written_off(customer) -> Decimal:
    """What is still written off for this customer, in the whole company."""
    lost = BadDebt.objects.filter(invoice__customer_id__in=customer.all_ids).aggregate(s=Sum("amount"))["s"] or ZERO
    return money(lost - (BadDebtBack.objects.filter(bad_debt__invoice__customer_id__in=customer.all_ids).aggregate(s=Sum("amount"))["s"] or ZERO))


def terms(customer) -> dict:
    """The customer's own limit and days, else the group's. None = no limit."""
    group = customer.group if customer.group_id and customer.group.is_active else None
    pick = lambda name: getattr(customer, name) if getattr(customer, name) is not None else getattr(group, name, None)   # noqa: E731
    return {"limit": pick("credit_limit"), "days": pick("payment_days") or 0}


def check_limit(customer, extra: Decimal, branch) -> None:
    """Before a credit sale commits. The limit covers the whole company; the customer row stays locked, so two tills cannot pass it together."""
    if not resolve.has(branch.tenant_id, "credit_limits", branch.id):
        return
    Customer.objects.select_for_update().get(id=customer.id)
    limit = terms(customer)["limit"]
    if limit is None:
        return
    now = owed(customer)
    if now + extra > limit:
        raise DomainError(code="credit_limit_exceeded", details={"limit": str(limit), "owed": str(now), "left": str(max(money(limit - now), ZERO))})


def aging(rows, days: int, today: date) -> dict:
    """What is owed by how late it is: not due yet, 1-30, 31-60, 61-90, more than 90 days."""
    out = {"current": ZERO, "d30": ZERO, "d60": ZERO, "d90": ZERO, "older": ZERO}
    for inv in rows:
        late = (today - inv.business_date).days - days
        out["current" if late <= 0 else "d30" if late <= 30 else "d60" if late <= 60 else "d90" if late <= 90 else "older"] += inv.due
    return {k: str(money(v)) for k, v in out.items()}


def summary(customer, branch_ids=None) -> dict:
    """The total and the limit are the company's; the invoices listed are those of the reader's branches (None: all)."""
    t, rows, today = terms(customer), list(open_invoices(customer)), business_date()
    total = money(sum((i.due for i in rows), ZERO))
    return {"owed": str(total), "limit": None if t["limit"] is None else str(t["limit"]), "days": t["days"], "written_off": str(written_off(customer)),
            "left": None if t["limit"] is None else str(max(money(t["limit"] - total), ZERO)), "aging": aging(rows, t["days"], today),
            "invoices": [{"id": i.id, "number": i.number, "branch": i.branch_id, "date": i.business_date.isoformat(), "total": str(i.total), "due": str(money(i.due)),
                          "due_on": (i.business_date + timedelta(days=t["days"])).isoformat()} for i in rows if branch_ids is None or i.branch_id in branch_ids]}


def statement(customer, d_from: date, d_to: date, branch_ids=None) -> dict:
    """Every invoice, return, payment and write-off of the customer between two days, with the balance after each. branch_ids: of these branches' invoices only."""
    inv = Invoice.objects.filter(customer_id__in=customer.all_ids)
    if branch_ids is not None:
        inv = inv.filter(branch_id__in=branch_ids)
    cn, pay = CreditNote.objects.filter(invoice__in=inv), Payment.objects.filter(invoice__in=inv)
    lost, back = BadDebt.objects.filter(invoice__in=inv), BadDebtBack.objects.filter(bad_debt__invoice__in=inv)

    def total(qs, field, before):
        return qs.filter(business_date__lt=before).aggregate(s=Sum(field))["s"] or ZERO
    opening = (inv.filter(business_date__lt=d_from).aggregate(s=Sum(F("total") + F("tip")))["s"] or ZERO) - total(cn, "total", d_from) \
        - total(pay.filter(direction="in"), rounding.SETTLED, d_from) + total(pay.filter(direction="out"), rounding.SETTLED, d_from) \
        - total(lost, "amount", d_from) + total(back, "amount", d_from)
    span = Q(business_date__gte=d_from, business_date__lte=d_to)
    rows = [(i.business_date, i.issued_at, 0, "invoice", i.number, i.id, i.total + i.tip) for i in inv.filter(span)]
    rows += [(c.business_date, c.issued_at, 1, "credit_note", c.number, c.invoice_id, -c.total) for c in cn.filter(span)]
    rows += [(p.business_date, p.received_at, 2, "payment" if p.direction == "in" else "refund", p.invoice.number, p.invoice_id, -p.settled if p.direction == "in" else p.settled)
             for p in pay.filter(span).select_related("invoice")]
    rows += [(b.business_date, b.created_at, 3, "bad_debt", b.number, b.invoice_id, -b.amount) for b in lost.filter(span)]
    rows += [(b.business_date, b.created_at, 1, f"bad_debt_{b.kind}", b.bad_debt.number, b.bad_debt.invoice_id, b.amount) for b in back.filter(span).select_related("bad_debt")]
    balance, out = money(opening), []
    for day, _, _, kind, number, invoice_id, amount in sorted(rows, key=lambda r: r[:3]):
        balance = money(balance + amount)
        out.append({"date": day.isoformat(), "kind": kind, "number": number, "invoice_id": invoice_id, "debit": str(amount if amount > 0 else ZERO),
                    "credit": str(-amount if amount < 0 else ZERO), "balance": str(balance)})
    return {"from": d_from.isoformat(), "to": d_to.isoformat(), "opening": str(money(opening)), "rows": out, "closing": str(balance)}


def pay_account(customer, branch, payment, *, user) -> list[dict]:
    """One amount against what the customer owes this company, oldest invoice first. Each invoice gets its own receipt."""
    from apps.pos.services import sales
    left, out = payment.settled, []
    if left <= 0:
        raise DomainError(code="payment_empty")
    with transaction.atomic():
        rows = list(open_invoices(customer, branch.legal_entity_id))
        if left > (total := money(sum((i.due for i in rows), ZERO))):
            raise DomainError(code="overpayment", details={"balance": str(total)})
        rounding.check([payment], closes=left == total)
        # rounded once, on the whole amount; the largest invoice carries it
        carries = max(rows, key=lambda i: i.due).id if money(payment.rounding) else None
        for inv in rows:
            extra = money(payment.rounding) if inv.id == carries else ZERO
            part = min(left, money(inv.due))
            if part <= 0:
                break
            sales.collect(Invoice.objects.get(id=inv.id), [sales.PaymentIn(payment.method, money(part + extra), payment.reference, payment.method_id, rounding=extra)],
                          user=user, branch_id=branch.id, rounding_checked=True)
            out.append({"invoice": inv.number, "amount": str(part), "left": str(money(inv.due - part))})
            left = money(left - part)
    return out
