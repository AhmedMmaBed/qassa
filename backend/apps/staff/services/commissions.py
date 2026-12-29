"""Staff commissions: accrued when the invoice is issued, on the service line's net amount (after discount);
package sessions count at their fixed session value. Returns reverse in proportion. Paid out from the open drawer, by bank or with the salary, like tips."""
from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum

from apps.accounting.services import banks
from apps.accounting.services.posting import Line, post_entry
from apps.audit.services.log import record as audit
from apps.core.dates import accounting_date, business_date, day_bounds
from apps.core.errors import DomainError
from apps.core.money import money
from apps.staff.models import CommissionEntry, StaffMember
from apps.staff.services.tips import CREDIT


def _inv_date(inv):
    from apps.pos.services.ledger import inv_date
    return inv_date(inv)


def _base(line):
    return money(line.unit_price * line.qty) if line.redeemed_package_id else line.line_total - line.tax


def accrue(inv, lines, user):
    total = Decimal("0")
    for ln in lines:
        if ln.kind != "service" or not ln.staff_id:
            continue
        staff = StaffMember.objects.get(id=ln.staff_id)
        if staff.commission_percent <= 0:
            continue
        base = _base(ln)
        amount = money(base * staff.commission_percent / 100)
        if amount > 0:
            CommissionEntry.objects.create(staff=staff, kind="accrual", invoice_line=ln, base=base, rate=staff.commission_percent,
                                           amount=amount, reference=inv.number)
            total += amount
    if total > 0:
        post_entry(legal_entity_id=inv.legal_entity_id, entry_date=_inv_date(inv), user=user, kind="auto", branch_id=inv.branch_id,
                   source_type="pos.invoice", source_id=str(inv.id), event_type="commission.accrued", memo=f"Commissions {inv.number}",
                   lines=[Line("COMMISSION_EXPENSE", debit=money(total), branch_id=inv.branch_id),
                          Line("COMMISSIONS_PAYABLE", credit=money(total), branch_id=inv.branch_id)])


def reverse(cn, cn_lines, user):
    total = Decimal("0")
    inv = cn.invoice
    for c in cn_lines:
        ln = c.invoice_line
        acc = CommissionEntry.objects.filter(invoice_line=ln, kind="accrual").first()
        if acc is None or ln.line_total == 0:
            continue
        # the share of everything returned so far, less what was already taken back: many small returns add up exactly
        returned = ln.credit_lines.aggregate(s=Sum("amount"))["s"]
        taken = -(CommissionEntry.objects.filter(invoice_line=ln, kind="reversal").aggregate(s=Sum("amount"))["s"] or Decimal("0"))
        amount = money(acc.amount * returned / ln.line_total) - taken
        if amount > 0:
            CommissionEntry.objects.create(staff=acc.staff, kind="reversal", invoice_line=ln, base=c.amount, rate=acc.rate,
                                           amount=-amount, reference=cn.number)
            total += amount
    if total > 0:
        post_entry(legal_entity_id=inv.legal_entity_id, entry_date=accounting_date(cn.issued_at), user=user, kind="auto", branch_id=inv.branch_id,
                   source_type="pos.credit_note", source_id=str(cn.id), event_type="commission.reversed", memo=f"Commissions {cn.number}",
                   lines=[Line("COMMISSIONS_PAYABLE", debit=money(total), branch_id=inv.branch_id),
                          Line("COMMISSION_EXPENSE", credit=money(total), branch_id=inv.branch_id)])


def balance(staff) -> Decimal:
    return money(CommissionEntry.objects.filter(staff=staff).aggregate(s=Sum("amount"))["s"] or 0)


def month_earned(staff_ids, branch_ids=None) -> dict:
    """{staff id: commission of this month}: its invoices' commissions less what returns took back this month.
    branch_ids: only what was earned there. The unpaid balance is a different figure: it runs since the beginning."""
    start = business_date().replace(day=1)
    q = CommissionEntry.objects.filter(staff_id__in=staff_ids)
    if branch_ids is not None:
        q = q.filter(invoice_line__invoice__branch_id__in=branch_ids)
    out = defaultdict(lambda: Decimal("0"))
    for part in (q.filter(kind="accrual", invoice_line__invoice__business_date__gte=start),
                 q.filter(kind="reversal", created_at__gte=day_bounds(start)[0])):
        for staff_id, total in part.values_list("staff_id").annotate(s=Sum("amount")):
            out[staff_id] += total
    return out


def pay_out(*, staff, amount, reference, legal_entity_id, branch_id, user, method="bank", bank_id=None) -> CommissionEntry:
    from apps.pos.services.sales import expected_cash, open_session_for
    amount = money(amount)
    if method not in CREDIT:
        raise DomainError(code="tip_method_unknown")
    if method == "bank" and not reference.strip():
        raise DomainError(code="payment_reference_required")
    with transaction.atomic():
        StaffMember.objects.select_for_update().get(id=staff.id)
        if amount <= 0 or amount > balance(staff):
            raise DomainError(code="overpayment", details={"balance": str(balance(staff))})
        session = None
        if method == "cash":
            session = open_session_for(branch_id, lock=True)
            if session is None:
                raise DomainError(code="no_open_session")
            if amount > expected_cash(session):   # commissions are large: more than the drawer holds was paid from elsewhere
                raise DomainError(code="transfer_not_enough", details={"available": str(expected_cash(session))})
        entry = CommissionEntry.objects.create(staff=staff, kind="payout", amount=-amount, reference=reference.strip(), method=method,
                                               cash_session=session)
        post_entry(legal_entity_id=legal_entity_id, entry_date=accounting_date(), user=user, kind="auto", branch_id=branch_id,
                   source_type="staff.commission_payout", source_id=str(entry.id), event_type="commission.paid",
                   memo=f"Commission payout {staff.full_name_ar} {reference}",
                   lines=[Line("COMMISSIONS_PAYABLE", debit=amount, branch_id=branch_id), Line(banks.account(legal_entity_id, bank_id) if method == "bank" else CREDIT[method], credit=amount, branch_id=branch_id)])
        audit("staff.commission_paid", tenant_id=staff.tenant_id, actor=user, obj=entry, data={"amount": str(amount), "method": method})
    return entry
