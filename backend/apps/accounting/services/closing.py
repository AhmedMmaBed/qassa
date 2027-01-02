"""What must be looked at before a month or a year is closed (docs/accounting/FINANCIAL_CLOSING.md). Each finding is one of:
block  – the books would be wrong or incomplete: nobody can close over it;
reason – closing is possible, but someone has to write why (kept in the audit log and in the closing report);
info   – shown only.
"""
import datetime

from django.db.models import Q, Sum
from django.utils import timezone

from apps.accounting.models import CashTransfer, Expense, FiscalPeriod, FixedAsset, JournalEntry
from apps.core.dates import accounting_date
from apps.core.errors import DomainError

BLOCK, REASON, INFO = "block", "reason", "info"
BROKEN = ("unbalanced_entries", "entry_outside_period")   # check_books findings that are never acceptable; so is a document without an entry


def _midnight_after(day):
    return timezone.make_aware(datetime.datetime.combine(day + datetime.timedelta(days=1), datetime.time.min))


def _missing_depreciation(entity_id, end) -> list[str]:
    """Months up to this period in which an asset should have been depreciated and was not."""
    from apps.accounting.services.finance import cancelled, depreciation_for, live_events
    done, missing = live_events(entity_id, "asset"), set()
    for a in FixedAsset.objects.filter(legal_entity_id=entity_id, acquired_on__lte=end).exclude(id__in=cancelled("asset", "acquired")):
        month = a.acquired_on.replace(day=1)
        while month <= end:
            if depreciation_for(a, month) > 0 and f"dep:{month:%Y-%m}" not in done.get(str(a.id), ()):
                missing.add(f"{month:%Y-%m}")
            month = (month + datetime.timedelta(days=32)).replace(day=1)
    return sorted(missing)


def _goods_in(entity_id, end) -> list[tuple]:
    """Purchases of this period that are not finished: (code, level, [(date, amount)]). Invoices sent and not counted may be goods in the shop and in no
    books, and an approval that comes later changes stock only from its own day, so someone says why those wait."""
    from apps.inventory.services.invoices import problems, unchecked
    from apps.inventory.services.supplier_accounts import Papers
    from apps.tenancy.models import Branch
    p = Papers(set(Branch.objects.filter(legal_entity_id=entity_id).values_list("id", flat=True)))
    counting = [(day, i.total) for i, day in p.sent() if day <= end and not i.links.exists()]
    came = [(g, left) for g, left in p.unbilled() if g.received_on <= end]
    with_accountant = set(p.waiting.filter(paper__isnull=False).values_list("id", flat=True))      # whatever its status: sending it back does not finish it
    return [("invoices_to_count", REASON, counting),
            ("invoices_to_approve", REASON, [(g.received_on, left) for g, left in came if g.id in with_accountant]),
            ("invoices_cash_to_check", REASON, list(unchecked().filter(branch__legal_entity_id=entity_id, cash_on__lte=end).values_list("cash_on", "cash_paid"))),
            ("invoices_cash_problem", REASON, list(problems().filter(branch__legal_entity_id=entity_id, cash_on__lte=end).values_list("cash_on", "cash_paid"))),
            ("goods_not_invoiced", INFO, [(g.received_on, left) for g, left in came if g.id not in with_accountant])]


def policy_findings(entity, year=False) -> list[dict]:
    """The policy sheet is not approved as it stands. It never holds up a month; closing a year over it needs a reason."""
    from apps.finance.services import policies
    if not policies.in_use(entity.tenant_id):
        return []
    state = policies.state(entity)["state"]
    return [] if state in policies.APPROVED else [{"code": f"policies_{state}", "level": REASON if year else INFO, "count": None}]


def estimate_findings(fy, year=False) -> list[dict]:
    """Year-end estimates nobody answered for yet. The system works out no amount; closing the year without an answer needs a reason."""
    from apps.finance.services import estimates
    return [{"code": key, "level": REASON if year else INFO, "count": None} for key in estimates.waiting(fy)]


def checklist(period: FiscalPeriod, books=None, year=False) -> list[dict]:
    """The findings for this period, most serious first. `books`: a check_books() result already at hand (closing a year)."""
    from apps.accounting.services.finance import balance_of, cancelled
    from apps.accounting.services.integrity import check_books
    from apps.accounting.services.posting import resolve_role
    from apps.payments.models import OnlinePayment
    from apps.pos.models import CashSession, LateCash, OfflineSale
    entity_id, end, out = period.legal_entity_id, period.end_date, []

    def add(level, code, count=None, **more):
        if count is None or count:
            out.append({"code": code, "level": level, "count": count, **more})

    after = _midnight_after(end)
    add(BLOCK, "draft_entries", JournalEntry.objects.filter(period=period, status=JournalEntry.Status.DRAFT).count())
    add(BLOCK, "open_drawers", CashSession.objects.filter(branch__legal_entity_id=entity_id, opened_at__lt=after + datetime.timedelta(hours=4))
        .filter(Q(status="open") | Q(variance_status="pending") | Q(opening_status="pending")).count())
    add(BLOCK, "transfers_waiting", CashTransfer.objects.filter(legal_entity_id=entity_id, status="pending", moved_on__lte=end).count())
    offline = OfflineSale.objects.filter(device__branch__legal_entity_id=entity_id, created_at_client__lt=after)
    add(BLOCK, "offline_not_posted", offline.filter(status=OfflineSale.Status.CONFLICT).count())
    add(BLOCK, "late_cash_waiting", LateCash.objects.filter(session__branch__legal_entity_id=entity_id, status="pending",
                                                            sale__created_at_client__lt=after).count())
    for f in check_books(period.legal_entity) if books is None else books:
        if f["check"] in BROKEN or f["check"].endswith("_without_entry"):
            add(BLOCK, f["check"], len(f["documents"]), items=[str(x) for x in f["documents"]])
        elif "documents" in f:   # cannot be undone (an old return above its line): someone explains it
            add(REASON, f["check"], len(f["documents"]), items=[str(x) for x in f["documents"]])
        else:
            add(REASON, "account_differs", role=f["check"], expected=f["expected"], actual=f["actual"], difference=f["difference"])
    if accounting_date() <= end:
        add(REASON, "period_not_ended")
    months = _missing_depreciation(entity_id, end)
    add(REASON, "depreciation_missing", len(months), items=months)
    add(REASON, "offline_not_reviewed", offline.filter(status=OfflineSale.Status.REVIEW, reviewed_at__isnull=True).count())
    add(REASON, "online_payments_to_review", OnlinePayment.objects.filter(status=OnlinePayment.Status.NEEDS_REVIEW, created_at__lt=after)
        .filter(Q(invoice__legal_entity_id=entity_id) | Q(appointment__branch__legal_entity_id=entity_id)).count())
    for role in ("KNET_CLEARING", "GATEWAY_CLEARING", "CASH_IN_TRANSIT"):
        balance = balance_of(entity_id, resolve_role(entity_id, role), end)
        if balance:
            add(INFO, "not_settled", role=role, amount=str(balance))
    owed = Expense.objects.filter(legal_entity_id=entity_id, paid_from="accrued", expense_date__lte=end).filter(
        Q(paid_on__isnull=True) | Q(paid_on__gt=end)).exclude(id__in=cancelled("expense", "recorded"))
    add(INFO, "expenses_unpaid", owed.count(), amount=str(owed.aggregate(s=Sum("amount"))["s"] or 0))
    add(INFO, "earlier_periods_open", FiscalPeriod.objects.filter(legal_entity_id=entity_id, end_date__lt=period.start_date, status="open").count())
    for code, level, found in _goods_in(entity_id, end):
        add(level, code, len(found), amount=str(sum(v for _, v in found)), oldest=min((d for d, _ in found), default=end).isoformat())
    out += policy_findings(period.legal_entity, year)
    if end == period.fiscal_year.end_date:       # the month in which the year's estimates are entered
        out += estimate_findings(period.fiscal_year, year)
    return sorted(out, key=lambda f: (BLOCK, REASON, INFO).index(f["level"]))


def require_closable(findings: list[dict], reason: str) -> None:
    blocked = [f for f in findings if f["level"] == BLOCK]
    if blocked:
        raise DomainError(code="period_close_blocked", details={"checks": blocked})
    if any(f["level"] == REASON for f in findings) and len(reason.strip()) < 3:
        raise DomainError(code="period_close_needs_reason", details={"checks": [f for f in findings if f["level"] == REASON]})


def closing_report(period: FiscalPeriod, findings: list[dict], reason: str, user):
    """The month's figures as they were when it was closed, frozen (the database refuses to change or delete them)."""
    from apps.accounting.services.finance import _stringify, freeze
    from apps.accounting.services.ledger import trial_balance
    tb = trial_balance(period.legal_entity_id, period.start_date, period.end_date)
    freeze(entity=period.legal_entity, kind="period_close", params={"from": period.start_date.isoformat(), "to": period.end_date.isoformat()},
           data=_stringify({"trial_balance": tb, "checks": findings, "reason": reason.strip()}), note=reason.strip()[:200], user=user)
