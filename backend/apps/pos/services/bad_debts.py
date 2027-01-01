"""Debts a customer will not pay. A write-off is a document on one invoice: the debt leaves what the customer owes and becomes an expense;
the sale, its cost and its tax stay as they were. What comes back later first makes that part owed again, then is an ordinary payment
or return. This is not an allowance for expected losses (docs/retail/ACCOUNTING_RULES.md)."""
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum

from apps.audit.services.log import record as audit
from apps.core.dates import accounting_date, business_date
from apps.core.errors import DomainError
from apps.core.money import money
from apps.core.services.infra import next_number
from apps.features.services import resolve
from apps.pos.models import BadDebt, BadDebtBack, Invoice

ZERO = Decimal("0.000")
Kind = BadDebtBack.Kind


def left(doc: BadDebt) -> Decimal:
    """What is still written off on this document."""
    return money(doc.amount - (doc.backs.aggregate(s=Sum("amount"))["s"] or ZERO))


def written_off(inv: Invoice) -> Decimal:
    out = BadDebt.objects.filter(invoice=inv).aggregate(s=Sum("amount"))["s"] or ZERO
    return money(out - (BadDebtBack.objects.filter(bad_debt__invoice=inv).aggregate(s=Sum("amount"))["s"] or ZERO)) if out else ZERO


def write_off(inv: Invoice, *, amount, reason: str, user) -> BadDebt:
    from apps.pos.services import ledger
    from apps.pos.services.sales import invoice_state
    amount, reason = money(amount), reason.strip()
    if not reason:
        raise DomainError(code="reason_required")
    if amount <= 0:
        raise DomainError(code="payment_empty")
    with transaction.atomic():
        inv = Invoice.objects.select_for_update().get(id=inv.id)      # a payment of the same balance waits here
        resolve.require(inv.tenant_id, "bad_debts", branch_id=inv.branch_id)
        if inv.customer_id is None:
            raise DomainError(code="bad_debt_no_customer")
        owed = invoice_state(inv)["balance"]
        if amount > owed:
            raise DomainError(code="bad_debt_more_than_owed", details={"balance": str(max(owed, ZERO))})
        today = business_date()
        doc = BadDebt.objects.create(invoice=inv, number=f"BD-{today.year}-{next_number(inv.tenant_id, f'bad_debt:{today.year}'):06d}", amount=amount,
                                     reason=reason, business_date=today, created_by=user)
        ledger.post_bad_debt(doc, inv, user)
        audit("pos.bad_debt.written_off", tenant_id=inv.tenant_id, actor=user, obj=doc, reason=reason, data={"invoice": inv.number, "amount": str(amount)})
    return doc


def put_back(inv: Invoice, amount: Decimal, kind: str, *, user, payment=None, credit_note=None) -> None:
    """Make part of what was written off owed again, the oldest write-off first. The caller holds the invoice's lock."""
    from apps.pos.services import ledger
    amount = money(amount)
    for doc in BadDebt.objects.filter(invoice=inv).order_by("id"):
        part = min(amount, left(doc))
        if part <= 0:
            continue
        back = BadDebtBack.objects.create(bad_debt=doc, kind=kind, amount=part, payment=payment, credit_note=credit_note, business_date=business_date(), created_by=user)
        ledger.post_bad_debt_back(back, inv, user)
        audit("pos.bad_debt.put_back", tenant_id=inv.tenant_id, actor=user, obj=doc, data={"invoice": inv.number, "kind": kind, "amount": str(part)})
        amount = money(amount - part)
    if amount > 0:
        raise DomainError(code="overpayment", details={"balance": "0.000"})


def recovered(inv: Invoice, payments, owed: Decimal, *, user) -> None:
    """These payments were just taken while `owed` was open: what they hold beyond it pays the written-off part."""
    for p in payments:
        over = money(p.settled - max(owed, ZERO))
        owed = money(max(owed, ZERO) - min(p.settled, max(owed, ZERO)))
        if over > 0:
            put_back(inv, over, Kind.RECOVERED, user=user, payment=p)


def cancel(doc: BadDebt, *, reason: str, user) -> BadDebtBack:
    """A write-off made by mistake. Once anything came back on it, it happened and stays."""
    from apps.accounting.models import JournalEntry
    from apps.accounting.services.posting import reverse_entry
    if not reason.strip():
        raise DomainError(code="reason_required")
    with transaction.atomic():
        inv = Invoice.objects.select_for_update().get(id=doc.invoice_id)
        if doc.backs.filter(kind=Kind.CANCELLED).exists():
            raise DomainError(code="bad_debt_cancelled")
        if doc.backs.exists():
            raise DomainError(code="bad_debt_has_recovery")
        back = BadDebtBack.objects.create(bad_debt=doc, kind=Kind.CANCELLED, amount=doc.amount, reason=reason.strip(), business_date=business_date(), created_by=user)
        entry = JournalEntry.objects.get(source_type="pos.bad_debt", source_id=str(doc.id), event_type="debt.written_off")
        reverse_entry(entry, on=accounting_date(), user=user, reason=reason.strip()[:200], by_source=True)
        audit("pos.bad_debt.cancelled", tenant_id=inv.tenant_id, actor=user, obj=doc, reason=reason.strip(), data={"invoice": inv.number, "amount": str(doc.amount)})
    return back
