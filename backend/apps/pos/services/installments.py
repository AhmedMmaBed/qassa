"""Instalments: an invoice's unpaid balance split into dated parts, with WhatsApp reminders.

Deliberately simple: no interest, no fees, no separate ledger entries. The debt is already on the invoice (accounts
receivable); a plan only says when each part is expected. Any payment on the invoice (cash, KNET, own methods)
settles the parts oldest first, so the schedule always agrees with the invoice."""
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction

from apps.audit.services.log import record as audit
from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.core.money import money
from apps.pos.models import Installment, InstallmentPlan, Invoice

MAX_PARTS = 24
EVERY = {"month": None, "2weeks": 14, "week": 7}


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return date(y, m, min(d.day, monthrange(y, m)[1]))


def split(total: Decimal, parts: int) -> list[Decimal]:
    """Equal parts in fils; the remainder goes on the last part."""
    fils = int(money(total) * 1000)
    each = fils // parts
    out = [each] * parts
    out[-1] += fils - each * parts
    return [Decimal(x) / 1000 for x in out]


def dates(first: date, parts: int, every: str) -> list[date]:
    step = EVERY[every]
    return [add_months(first, i) if step is None else first + timedelta(days=step * i) for i in range(parts)]


def create_plan(inv: Invoice, *, user, parts: int, first_due: date, every: str = "month", amounts=None, note="") -> InstallmentPlan:
    from apps.pos.services.sales import invoice_state
    with transaction.atomic():
        inv = Invoice.objects.select_for_update(of=("self",)).select_related("customer").get(id=inv.id)
        if inv.customer_id is None:
            raise DomainError(code="installments_need_customer")
        if InstallmentPlan.objects.filter(invoice=inv).exists():
            raise DomainError(code="installments_exist")
        balance = invoice_state(inv)["balance"]
        if balance <= 0:
            raise DomainError(code="installments_nothing_owed")
        if every not in EVERY:
            raise DomainError(code="bad_action")
        if amounts:   # the cashier typed the parts: they must add up to what is owed
            amounts = [money(a) for a in amounts]
            if any(a <= 0 for a in amounts) or sum(amounts) != balance:
                raise DomainError(code="installments_must_add_up", details={"balance": str(balance)})
            parts = len(amounts)
        if not 2 <= parts <= MAX_PARTS:
            raise DomainError(code="installments_parts_range", details={"max": MAX_PARTS})
        if first_due < business_date():
            raise DomainError(code="installments_date_past")
        plan = InstallmentPlan.objects.create(invoice=inv, customer_id=inv.customer_id, created_by=user, note=note[:200])
        for i, (d, a) in enumerate(zip(dates(first_due, parts, every), amounts or split(balance, parts)), start=1):
            Installment.objects.create(plan=plan, seq=i, due_date=d, amount=a)
        audit("pos.installments_created", tenant_id=inv.tenant_id, actor=user, obj=plan,
              data={"invoice": inv.number, "parts": parts, "balance": str(balance), "first_due": first_due.isoformat()})
    return plan


def cancel_plan(inv: Invoice, *, user):
    """Drops the schedule (the debt stays on the invoice). For changing the plan: cancel, then create again."""
    plan = InstallmentPlan.objects.filter(invoice=inv).first()
    if plan is None:
        raise DomainError(code="installments_none")
    with transaction.atomic():
        audit("pos.installments_cancelled", tenant_id=inv.tenant_id, actor=user, obj=plan, data={"invoice": inv.number})
        plan.items.all().delete()
        plan.delete()


@dataclass
class Row:
    id: int
    seq: int
    due_date: date
    amount: Decimal
    paid: Decimal
    status: str   # paid · partial · due (today or later) · late · written_off
    written_off: Decimal = Decimal("0.000")

    @property
    def left(self) -> Decimal:
        return money(self.amount - self.paid - self.written_off)


def schedule(plan: InstallmentPlan, today: date | None = None) -> list[Row]:
    """What each part has received: what the invoice still owes is taken off the last parts first, and what was
    written off since the plan began off the very last. Only money and goods count as paid."""
    from apps.pos.models import BadDebt
    from apps.pos.services.bad_debts import left
    from apps.pos.services.sales import invoice_state
    today = today or business_date()
    items = list(plan.items.all())
    owed = max(invoice_state(plan.invoice)["balance"], Decimal("0"))
    lost = sum((left(d) for d in BadDebt.objects.filter(invoice_id=plan.invoice_id, created_at__gte=plan.created_at)), Decimal("0"))
    covered = max(sum((x.amount for x in items), Decimal("0")) - owed - lost, Decimal("0"))   # paid since the plan began
    out = []
    for x in items:
        p = min(x.amount, covered)
        covered -= p
        still = min(money(x.amount - p), owed)
        owed -= still
        gone = money(x.amount - p - still)
        if p >= x.amount:
            st = "paid"
        elif still <= 0:
            st = "written_off"
        elif x.due_date < today:
            st = "late"
        else:
            st = "partial" if p > 0 else "due"
        out.append(Row(x.id, x.seq, x.due_date, x.amount, money(p), st, gone))
    return out


def plan_out(plan: InstallmentPlan, today=None) -> dict:
    rows = schedule(plan, today)
    nxt = next((r for r in rows if r.left > 0), None)
    return {"id": plan.id, "invoice_id": plan.invoice_id, "invoice_number": plan.invoice.number, "customer_id": plan.customer_id,
            "customer_name": plan.customer.full_name, "customer_phone": plan.customer.phone, "note": plan.note,
            "created_at": plan.created_at.isoformat(), "count": len(rows),
            "left": str(money(sum((r.left for r in rows), Decimal("0")))),
            "written_off": str(money(sum((r.written_off for r in rows), Decimal("0")))),
            "late": str(money(sum((r.left for r in rows if r.status == "late"), Decimal("0")))),
            "next": {"seq": nxt.seq, "due_date": nxt.due_date.isoformat(), "left": str(nxt.left), "status": nxt.status} if nxt else None,
            "items": [{"id": r.id, "seq": r.seq, "due_date": r.due_date.isoformat(), "amount": str(r.amount), "paid": str(r.paid),
                       "left": str(r.left), "written_off": str(r.written_off), "status": r.status} for r in rows]}
