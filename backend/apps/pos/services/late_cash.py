"""Cash of an offline sale that reached the server after its drawer was counted (docs/accounting/OFFLINE_RECONCILIATION.md).

The drawer was counted with that cash in it, or was not: either way the count stands and the sale must not add the same money
again. The sale posts as it happened (Dr drawer), and its cash is taken off the drawer once, against cash over/short:

* by itself, only when the receipt can belong to no other drawer or shift and that shift still has an overage covering all of it;
* otherwise when a second person approves. What no overage covers is then a shortage of that shift.

The shift, its count, its difference and the entry of that difference are never changed."""
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.accounting.services.posting import Line, find_open_period, post_entry
from apps.audit.services.log import record as audit
from apps.core.dates import accounting_date
from apps.core.errors import DomainError
from apps.core.money import money
from apps.pos.models import CashSession, LateCash, OfflineSale

ZERO = Decimal("0.000")
FLAG = "drawer_closed_before_sync"


def last_closed_before(branch_id, at, register_id=None) -> CashSession | None:
    """No drawer was open when the sale was made: its cash came after this count."""
    till = {"register_id": register_id} if register_id else {}
    return CashSession.objects.filter(branch_id=branch_id, status=CashSession.Status.CLOSED, closed_at__lte=at, **till).order_by("-closed_at", "-id").first()


def overage_left(session: CashSession, but: LateCash | None = None) -> Decimal:
    """What is still unexplained of the shift's overage (0 when it had none, or a shortage)."""
    others = LateCash.objects.filter(session=session).exclude(status=LateCash.Status.PENDING).exclude(id=but.id if but else None)
    return max(ZERO, money((session.variance or ZERO) - (others.aggregate(s=Sum("amount"))["s"] or ZERO)))


def _certain(sale, session, amount) -> bool:
    at = sale.created_at_client
    if not session.opened_at <= at < session.closed_at or not _time_fits(sale):
        return False
    if sale.device.register_id is None:   # the device names no counter: certain only if one drawer was open in the branch
        others = CashSession.objects.filter(branch_id=session.branch_id, opened_at__lte=at).exclude(id=session.id)
        if others.exclude(closed_at__lte=at).exists():
            return False
    return overage_left(session) >= amount and month_open(session, accounting_date(session.closed_at))


def _time_fits(sale) -> bool:
    """The time is the device's own clock: it must agree with the device's other receipts, which are numbered in order, and
    with the day the device was registered. Otherwise a person looks."""
    at, others = sale.created_at_client, OfflineSale.objects.filter(device_id=sale.device_id)
    return (sale.device.created_at <= at and not others.filter(seq__lt=sale.seq, created_at_client__gt=at).exists()
            and not others.filter(seq__gt=sale.seq, created_at_client__lt=at).exists())


def month_open(session, day) -> bool:
    try:
        find_open_period(session.branch.legal_entity_id, day)
    except DomainError:
        return False
    return True


def settle(sale: OfflineSale, user) -> LateCash | None:
    """Called in the transaction that posted the sale. None when its cash went to a drawer still open."""
    if sale.invoice_id is None:
        return None
    paid = sale.invoice.payments.filter(method="cash", direction="in", cash_session__status=CashSession.Status.CLOSED)
    amount = money(paid.aggregate(s=Sum("amount"))["s"] or ZERO)
    if amount <= 0:
        return None
    session = _locked_session(paid.values_list("cash_session_id", flat=True)[0])
    late = LateCash(sale=sale, session=session, amount=amount)
    if _certain(sale, session, amount):
        _post(late, session, accounting_date(session.closed_at), LateCash.Status.MATCHED, user)
    else:
        late.save()
    audit("cash.late_sale." + late.status, tenant_id=sale.tenant_id, actor=user, obj=late,
          data={"sale": sale.id, "session": session.id, "amount": str(amount), "variance": str(session.variance)})
    return late


def approve(sale: OfflineSale, *, user) -> LateCash:
    with transaction.atomic():
        late = LateCash.objects.select_for_update().filter(sale=sale).first()
        if late is None or late.status != LateCash.Status.PENDING:
            raise DomainError(code="late_cash_not_waiting")
        session = _locked_session(late.session_id)
        if user.id in {session.opened_by_id, session.closed_by_id, sale.cashier_id}:
            raise DomainError(code="variance_self_approval")
        # the day of the count, like the difference it belongs to; if that month is closed, today: a closed month is not reopened
        day = accounting_date(session.closed_at)
        late.approved_by = user
        _post(late, session, day if month_open(session, day) else accounting_date(), LateCash.Status.APPROVED, user)
        audit("cash.late_sale.approved", tenant_id=sale.tenant_id, actor=user, obj=late,
              data={"sale": sale.id, "session": session.id, "amount": str(late.amount), "posted_on": late.posted_on.isoformat()})
    return late


def _locked_session(pk) -> CashSession:
    """One at a time, so two receipts never use the same overage."""
    return CashSession.objects.select_for_update(no_key=True, of=("self",)).select_related("branch").get(id=pk)


def _post(late, session, day, status, user):
    late.status, late.posted_on, late.posted_at = status, day, timezone.now()
    late.save()
    ref = f"OFF-{late.sale.device_id}-{late.sale.seq}"
    post_entry(legal_entity_id=session.branch.legal_entity_id, entry_date=day, user=user, kind="auto", branch_id=session.branch_id,
               source_type="pos.late_cash", source_id=str(late.id), event_type="cash.late_sale", memo=f"Late offline sale {ref}, session {session.id}",
               lines=[Line("CASH_OVER_SHORT", debit=late.amount, branch_id=session.branch_id, description=ref),
                      Line("CASH_DRAWER", credit=late.amount, branch_id=session.branch_id, description=ref)])
