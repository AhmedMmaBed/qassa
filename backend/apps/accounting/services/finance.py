"""Phase 5: expenses and accruals, fixed assets and depreciation, clearing settlements, statements,
year-end closing and frozen report versions. Every posting is a proposal under the accountant's policies (D-011)."""
import hashlib
import json
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import F, Q, Sum

from apps.accounting.models import (Account, AccountRoleMapping, ClearingSettlement, Expense, FiscalPeriod, FiscalYear, FixedAsset, JournalEntry, JournalLine,
                                    ReportVersion)
from apps.accounting.services import banks
from apps.accounting.services.posting import Line, post_entry, resolve_role, reverse_entry
from apps.accounting.services.tree import accounts_of
from apps.accounting.services.tree import roles as tree_roles
from apps.audit.services.log import record as audit
from apps.core.dates import accounting_date
from apps.core.errors import DomainError
from apps.core.money import money

ZERO = Decimal("0.000")
CLOSING = "fiscal_year"   # source_type of year-end closing entries (excluded from period activity)
PAY_ROLE = {"bank": "BANK", "cash": "CASH_DRAWER", "accrued": "ACCRUED_EXPENSES", "petty": "PETTY_CASH"}


def _q3(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


# ---------- expenses ----------
def record_expense(*, entity, branch, expense_date: date, account: Account, amount, paid_from: str, description: str,
                   reference: str, user, bank_id=None) -> Expense:
    amount = money(amount)
    if amount <= 0:
        raise DomainError(code="amount_invalid")
    if account.legal_entity_id != entity.id or account.type != "expense" or not account.is_postable or account.is_control:
        raise DomainError(code="expense_account_invalid")
    if paid_from in ("cash", "petty") and branch is None:
        raise DomainError(code="branch_required")
    with transaction.atomic():
        if paid_from == "petty":
            from apps.accounting.services import treasury
            treasury.lock_entity(entity.id)
            held = treasury.balance(entity.id, "petty", branch.id)
            if amount > held:
                raise DomainError(code="transfer_not_enough", details={"available": str(held)})
        session = None
        if paid_from == "cash":   # money taken from the drawer that is open now lowers what must be in it at the count
            from apps.pos.services.sales import open_session_for
            session = open_session_for(branch.id, lock=True)
            if session and expense_date < accounting_date(session.opened_at):   # paid before this drawer was opened
                session = None
        e = Expense.objects.create(legal_entity=entity, branch=branch, expense_date=expense_date, account=account, amount=amount,
                                   paid_from=paid_from, description=description, reference=reference, created_by=user,
                                   paid_on=expense_date if paid_from != "accrued" else None, cash_session=session)
        post_entry(legal_entity_id=entity.id, entry_date=expense_date, branch_id=branch.id if branch else None, kind="auto",
                   source_type="expense", source_id=str(e.id), event_type="recorded", user=user, memo=description,
                   lines=[Line(account, debit=amount, description=description), Line(banks.account(entity.id, bank_id) if paid_from == "bank" else PAY_ROLE[paid_from], credit=amount)])
        audit("expense.recorded", tenant_id=e.tenant_id, actor=user, obj=e, data={"amount": str(amount), "paid_from": paid_from})
    return e


def cancelled(source_type: str, event_type: str | None = None) -> list[int]:
    """Documents taken back: the entry that recorded them was reversed. The document itself is kept.
    The reversed entry is of the same company, and saying so lets uniq_je_source_event find it: without it the whole journal is read."""
    which = {"reversal_of__event_type": event_type} if event_type else {}
    return [int(i) for i in JournalEntry.objects.filter(status=JournalEntry.Status.POSTED, reversal_of__tenant_id=F("tenant_id"), reversal_of__source_type=source_type,
                                                        **which).values_list("reversal_of__source_id", flat=True)]


def live_events(entity_id, source_type: str) -> dict[str, set[str]]:
    """{document id: its events that are posted and not reversed}; a repeated event (dep:2026-05#2) counts as the event."""
    out = {}
    for sid, ev in JournalEntry.objects.filter(legal_entity_id=entity_id, source_type=source_type, status=JournalEntry.Status.POSTED,
                                               reversed_by__isnull=True).values_list("source_id", "event_type"):
        out.setdefault(sid, set()).add(ev.split("#")[0])
    return out


def _take_back(source_type: str, doc, reason: str, user) -> None:
    """Reverse every entry of a document that is still in force, today, under the document's own row lock."""
    if len(reason.strip()) < 3:
        raise DomainError(code="reason_required")
    entries = list(JournalEntry.objects.filter(source_type=source_type, source_id=str(doc.pk), status=JournalEntry.Status.POSTED,
                                               reversed_by__isnull=True).order_by("-id"))
    if not entries:
        raise DomainError(code="already_cancelled")
    for je in entries:
        reverse_entry(je, on=max(accounting_date(), je.entry_date), user=user, reason=reason.strip(), by_source=True)


def cancel_expense(expense: Expense, *, reason: str, user) -> Expense:
    """Take back an expense entered by mistake (and its payment, if it was accrued and paid)."""
    from apps.pos.models import CashSession
    with transaction.atomic():
        e = Expense.objects.select_for_update().get(id=expense.id)
        # the drawer's count already took this expense into account: putting the cash back would invent money
        if e.cash_session_id and CashSession.objects.select_for_update().get(id=e.cash_session_id).status != CashSession.Status.OPEN:
            raise DomainError(code="expense_drawer_closed")
        _take_back("expense", e, reason, user)
        audit("expense.cancelled", tenant_id=e.tenant_id, actor=user, obj=e, reason=reason)
    return e


def drawer_expenses(session) -> Decimal:
    """Expenses paid out of this drawer, without the cancelled ones."""
    return session.expenses.exclude(id__in=cancelled("expense", "recorded")).aggregate(s=Sum("amount"))["s"] or ZERO


def pay_accrued(expense: Expense, *, paid_on: date, reference: str, user, bank_id=None) -> Expense:
    if not reference.strip():
        raise DomainError(code="payment_reference_required")
    with transaction.atomic():
        e = Expense.objects.select_for_update().get(id=expense.id)
        if e.paid_from != Expense.PaidFrom.ACCRUED or e.paid_on:
            raise DomainError(code="expense_not_accrued")
        if e.id in cancelled("expense", "recorded"):   # nothing is owed any more
            raise DomainError(code="expense_reversed")
        e.paid_on, e.paid_reference = paid_on, reference.strip()
        e.save(update_fields=["paid_on", "paid_reference"])
        post_entry(legal_entity_id=e.legal_entity_id, entry_date=paid_on, branch_id=e.branch_id, kind="auto",
                   source_type="expense", source_id=str(e.id), event_type="paid", user=user, memo=f"{e.description} — {reference}",
                   lines=[Line("ACCRUED_EXPENSES", debit=e.amount), Line(banks.account(e.legal_entity_id, bank_id), credit=e.amount)])
    return e


# ---------- fixed assets (example 12) ----------
def add_asset(*, entity, branch, name: str, acquired_on: date, cost, residual_value, life_months: int, paid_from: str,
              reference: str, user, in_service_on: date | None = None, bank_id=None) -> FixedAsset:
    cost, residual = money(cost), money(residual_value or 0)
    if cost <= 0 or residual < 0 or residual >= cost or life_months <= 0:
        raise DomainError(code="asset_values_invalid")
    in_service_on = in_service_on or acquired_on
    if in_service_on < acquired_on:
        raise DomainError(code="asset_in_service_before_purchase")
    with transaction.atomic():
        a = FixedAsset.objects.create(legal_entity=entity, branch=branch, name=name, acquired_on=acquired_on, in_service_on=in_service_on, cost=cost,
                                      residual_value=residual, life_months=life_months, paid_from=paid_from, reference=reference,
                                      created_by=user)
        post_entry(legal_entity_id=entity.id, entry_date=acquired_on, branch_id=branch.id if branch else None, kind="auto",
                   source_type="asset", source_id=str(a.id), event_type="acquired", user=user, memo=name,
                   lines=[Line("FIXED_ASSETS", debit=cost, description=name),
                          Line(banks.account(entity.id, bank_id) if paid_from == "bank" else "AP_SUPPLIERS", credit=cost)])
        audit("asset.added", tenant_id=a.tenant_id, actor=user, obj=a, data={"cost": str(cost)})
    return a


def cancel_asset(asset: FixedAsset, *, reason: str, user) -> FixedAsset:
    """Take back an asset entered by mistake, with the depreciation posted for it. Not for one sold or scrapped."""
    with transaction.atomic():
        a = FixedAsset.objects.select_for_update().get(id=asset.id)
        _take_back("asset", a, reason, user)
        audit("asset.cancelled", tenant_id=a.tenant_id, actor=user, obj=a, reason=reason)
    return a


def _months_between(a: date, b: date) -> int:
    return (b.year - a.year) * 12 + b.month - a.month


def depreciation_for(asset: FixedAsset, month: date) -> Decimal:
    """Straight line, monthly, starting with the month the asset is ready for use (in_service_on; older assets without
    it: the month after acquisition, as before). The last month absorbs rounding."""
    start = asset.in_service_on
    n = (_months_between(start, month) + 1) if start else _months_between(asset.acquired_on, month)   # 1 = first month depreciated
    if n < 1 or n > asset.life_months or (asset.disposed_on and asset.disposed_on < month):
        return ZERO
    base = asset.cost - asset.residual_value
    monthly = _q3(base / asset.life_months)
    return base - monthly * (asset.life_months - 1) if n == asset.life_months else monthly


def accumulated(asset: FixedAsset, upto: date) -> Decimal:
    mine = Q(entry__source_type="asset", entry__source_id=str(asset.id), entry__event_type__startswith="dep:")
    undone = Q(entry__reversal_of__source_type="asset", entry__reversal_of__source_id=str(asset.id), entry__reversal_of__event_type__startswith="dep:")
    s = (JournalLine.objects.filter(mine | undone, entry__entry_date__lte=upto, entry__status=JournalEntry.Status.POSTED,
                                    account=resolve_role(asset.legal_entity_id, "ACCUMULATED_DEPRECIATION")).aggregate(d=Sum("debit"), c=Sum("credit")))
    return (s["c"] or ZERO) - (s["d"] or ZERO)


def run_depreciation(entity, month: date, user) -> dict:
    """Post the month's depreciation for every asset (idempotent: one entry in force per asset and month)."""
    month = month.replace(day=1)
    end = (month.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    posted, skipped, total = 0, 0, ZERO
    event = f"dep:{month:%Y-%m}"
    for a in FixedAsset.objects.filter(legal_entity=entity, acquired_on__lte=end).exclude(id__in=cancelled("asset", "acquired")):
        amount = depreciation_for(a, month)   # decides the first and last month
        if amount <= 0:
            continue
        with transaction.atomic():
            FixedAsset.objects.select_for_update().get(id=a.id)   # two runs at once: the second sees the first one's entry
            before = JournalEntry.objects.filter(Q(event_type=event) | Q(event_type__startswith=event + "#"), source_type="asset", source_id=str(a.id))
            if before.filter(reversed_by__isnull=True).exists():
                skipped += 1
                continue
            n = before.count()   # reversed earlier: posted again under its own number
            post_entry(legal_entity_id=entity.id, entry_date=end, branch_id=a.branch_id, kind="auto", source_type="asset",
                       source_id=str(a.id), event_type=event if n == 0 else f"{event}#{n + 1}", user=user, memo=f"{a.name} — {month:%Y-%m}",
                       lines=[Line("DEPRECIATION_EXPENSE", debit=amount), Line("ACCUMULATED_DEPRECIATION", credit=amount)])
            posted += 1
            total += amount
    return {"month": f"{month:%Y-%m}", "posted": posted, "already_posted": skipped, "total": str(total)}


# ---------- clearing settlement (example 11) ----------
def balance_of(entity_id, account: Account, upto: date | None = None) -> Decimal:
    q = JournalLine.objects.filter(account=account, entry__status=JournalEntry.Status.POSTED, entry__legal_entity_id=entity_id)
    if upto:
        q = q.filter(entry__entry_date__lte=upto)
    s = q.aggregate(d=Sum("debit"), c=Sum("credit"))
    return (s["d"] or ZERO) - (s["c"] or ZERO)


def settle_clearing(*, entity, channel: str, settled_on: date, gross, fees, reference: str, user, refunds=0, bank_id=None) -> ClearingSettlement:
    """Provider settlement: gross sales cleared, less fees, less refunds it deducted for refunds made after an earlier
    settlement (those sit in PSP_PAYABLE). Bank receives gross - fees - refunds."""
    gross, fees, refunds = money(gross), money(fees or 0), money(refunds or 0)
    if gross <= 0 or fees < 0 or refunds < 0 or fees + refunds >= gross:
        raise DomainError(code="settlement_values_invalid")
    if refunds > 0:
        owed = -balance_of(entity.id, resolve_role(entity.id, "PSP_PAYABLE"), settled_on)
        if refunds > owed:
            raise DomainError(code="settlement_refunds_exceed", details={"owed": str(owed)})
    role = "KNET_CLEARING" if channel == "knet" else "GATEWAY_CLEARING"
    acc = resolve_role(entity.id, role)
    with transaction.atomic():
        open_balance = balance_of(entity.id, acc, settled_on)
        if gross > open_balance:
            raise DomainError(code="settlement_exceeds_clearing", details={"open": str(open_balance)})
        s = ClearingSettlement.objects.create(legal_entity=entity, channel=channel, settled_on=settled_on, gross=gross,
                                              fees=fees, reference=reference, created_by=user)
        lines = [Line(banks.account(entity.id, bank_id), debit=gross - fees - refunds, description=reference)]
        if fees:
            lines.append(Line("PAYMENT_FEES", debit=fees))
        if refunds:
            lines.append(Line("PSP_PAYABLE", debit=refunds, description="refunds deducted by the provider"))
        lines.append(Line(role, credit=gross))
        post_entry(legal_entity_id=entity.id, entry_date=settled_on, kind="auto", source_type="settlement", source_id=str(s.id),
                   event_type="settled", user=user, memo=f"{channel} settlement {reference}", lines=lines)
    return s


def cancel_settlement(settlement: ClearingSettlement, *, reason: str, user) -> ClearingSettlement:
    with transaction.atomic():
        s = ClearingSettlement.objects.select_for_update().get(id=settlement.id)
        _take_back("settlement", s, reason, user)
        audit("settlement.cancelled", tenant_id=s.tenant_id, actor=user, obj=s, reason=reason)
    return s


def clearing_status(entity) -> list[dict]:
    """What is still in each clearing account: collected but not yet settled (or unexplained differences)."""
    out = []
    for channel, role in (("knet", "KNET_CLEARING"), ("gateway", "GATEWAY_CLEARING")):
        acc = resolve_role(entity.id, role)
        out.append({"channel": channel, "account": acc.code, "open_balance": str(balance_of(entity.id, acc)),
                    "last_settlement": ClearingSettlement.objects.filter(legal_entity=entity, channel=channel).exclude(id__in=cancelled("settlement", "settled"))
                    .values_list("settled_on", flat=True).first()})
    return out


# ---------- statements ----------
def _activity(entity_id, d_from, d_to, branch_id=None, exclude_closing=True):
    q = JournalLine.objects.filter(entry__legal_entity_id=entity_id, entry__status=JournalEntry.Status.POSTED,
                                   entry__entry_date__gte=d_from, entry__entry_date__lte=d_to)
    if exclude_closing:   # closing entries and their reversals (a reopened year) are not the year's activity
        q = q.exclude(entry__source_type=CLOSING).exclude(entry__reversal_of__source_type=CLOSING)
    if branch_id:
        q = q.filter(branch_id=branch_id)
    return {r["account_id"]: (r["d"] or ZERO) - (r["c"] or ZERO) for r in q.values("account_id").annotate(d=Sum("debit"), c=Sum("credit"))}


def _balances(entity_id, as_of):
    q = JournalLine.objects.filter(entry__legal_entity_id=entity_id, entry__status=JournalEntry.Status.POSTED,
                                   entry__entry_date__lte=as_of)
    return {r["account_id"]: (r["d"] or ZERO) - (r["c"] or ZERO) for r in q.values("account_id").annotate(d=Sum("debit"), c=Sum("credit"))}


def _rows(accounts, values, sign):
    rows = [{"account_id": a.id, "code": a.code, "name_ar": a.name_ar, "name_en": a.name_en, "amount": sign * values.get(a.id, ZERO)}
            for a in accounts if values.get(a.id)]
    return rows, sum((r["amount"] for r in rows), ZERO)


def income_statement(entity, d_from: date, d_to: date, branch_id=None) -> dict:
    act = _activity(entity.id, d_from, d_to, branch_id)
    accs = list(Account.objects.filter(legal_entity=entity, is_postable=True).order_by("code"))
    revenue, rev_total = _rows([a for a in accs if a.type == "revenue"], act, -1)
    expenses, exp_total = _rows([a for a in accs if a.type == "expense"], act, 1)
    in_direct = direct_accounts(entity.id, d_to)
    direct = sum((r["amount"] for r in expenses if r["account_id"] in in_direct), ZERO)
    out = {"from": d_from.isoformat(), "to": d_to.isoformat(), "branch_id": branch_id,
           "revenue": revenue, "total_revenue": rev_total, "expenses": expenses, "total_expenses": exp_total,
           "gross_profit": rev_total - direct, "net_profit": rev_total - exp_total}
    return _stringify(out)


# count differences are part of the cost of sales whether or not the company has given them an account of their own
DIRECT_COSTS = ("COGS_PRODUCTS", "COST_OF_SERVICES_SUPPLIES", "COUNT_DIFFERENCES")
STOCK_LOSSES = ("INVENTORY_LOSSES", "EXPIRY_LOSSES", "TRANSIT_LOSSES")


def direct_accounts(entity_id, on: date) -> set[int]:
    """The accounts of cost of sales in a statement that ends on this day: other stock losses belong there if the company chose so."""
    from apps.finance.services import policies
    losses = STOCK_LOSSES if policies.value(entity_id, "inventory_losses", on) == "all" else ()
    return set(accounts_of(entity_id, *DIRECT_COSTS, *losses))


MONEY_IN, MONEY_OUT = ("payment.received", "deposit.received"), ("refund.paid", "deposit.refunded")


def profit_summary(d_from: date, d_to: date, branch_ids: list[int] | None = None) -> dict:
    """The income statement in a few lines, over every legal entity (and the given branches): same entries, same dates, so
    the reports screen and the income statement cannot disagree. Beside it, what is not profit: the money collected and
    refunded, and what customers have paid for but not received yet (packages and deposits)."""
    posted = JournalLine.objects.filter(entry__status=JournalEntry.Status.POSTED, entry__entry_date__lte=d_to)
    if branch_ids is not None:
        posted = posted.filter(branch_id__in=branch_ids)
    period = posted.filter(entry__entry_date__gte=d_from)
    roles, in_direct = {}, set()
    for entity_id in AccountRoleMapping.objects.order_by().values_list("legal_entity_id", flat=True).distinct():
        in_direct |= direct_accounts(entity_id, d_to)
        for acc, names in tree_roles(entity_id).items():
            for role in names:
                roles.setdefault(role, []).append(acc)

    def total(q):   # debit - credit
        a = q.aggregate(d=Sum("debit"), c=Sum("credit"))
        return (a["d"] or ZERO) - (a["c"] or ZERO)

    def of(q, *names):
        return q.filter(account_id__in=[a for n in names for a in roles.get(n, [])])

    def event(q, *names):   # a reversal takes back what its entry did
        return q.filter(Q(entry__event_type__in=names) | Q(entry__reversal_of__event_type__in=names))

    act = period.exclude(entry__source_type=CLOSING).exclude(entry__reversal_of__source_type=CLOSING)
    revenue, costs = -total(act.filter(account__type="revenue")), total(act.filter(account__type="expense"))
    direct, commissions = total(act.filter(account_id__in=in_direct)), total(of(act, "COMMISSION_EXPENSE"))
    packages, deposits = of(period, "CONTRACT_LIABILITY_PACKAGES"), of(posted, "CUSTOMER_DEPOSITS")
    received = total(event(period, *MONEY_IN).filter(account__type="asset").exclude(account_id__in=roles.get("AR_CUSTOMERS", [])))
    refunded = total(event(period, *MONEY_OUT).filter(account_id__in=roles.get("AR_CUSTOMERS", []) + roles.get("CUSTOMER_DEPOSITS", [])))
    return _stringify({
        "profit": {"revenue": revenue, "cogs": direct, "gross": revenue - direct, "commissions": commissions,
                   "expenses": costs - direct - commissions, "costs": costs, "net": revenue - costs},
        "money": {"received": received, "refunded": refunded, "net": received - refunded},
        "deferred": {"packages_sold": -total(event(packages, "invoice.issued")), "packages_refunded": total(event(packages, "credit_note.issued")),
                     "packages_earned": total(event(packages, "package.redeemed")),
                     "packages_balance": -total(of(posted, "CONTRACT_LIABILITY_PACKAGES")), "deposits_balance": -total(deposits)}})


def balance_sheet(entity, as_of: date) -> dict:
    bal = _balances(entity.id, as_of)
    accs = list(Account.objects.filter(legal_entity=entity, is_postable=True).order_by("code"))
    assets, ta = _rows([a for a in accs if a.type == "asset"], bal, 1)
    liabilities, tl = _rows([a for a in accs if a.type == "liability"], bal, -1)
    equity, te = _rows([a for a in accs if a.type == "equity"], bal, -1)
    unclosed = -sum((bal.get(a.id, ZERO) for a in accs if a.type in ("revenue", "expense")), ZERO)
    out = {"as_of": as_of.isoformat(), "assets": assets, "total_assets": ta, "liabilities": liabilities, "total_liabilities": tl,
           "equity": equity, "unclosed_profit": unclosed, "total_equity": te + unclosed,
           "balanced": ta == tl + te + unclosed}
    return _stringify(out)


def _stringify(v):
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, dict):
        return {k: _stringify(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_stringify(x) for x in v]
    return v


# ---------- year-end closing ----------
def active_closing(fy: FiscalYear):
    """The year's closing entry that is in force (not reversed), if any."""
    return (JournalEntry.objects.filter(legal_entity_id=fy.legal_entity_id, source_type=CLOSING, status=JournalEntry.Status.POSTED,
                                        entry_date=fy.end_date, reversal_of__isnull=True)
            .exclude(reversed_by__isnull=False).filter(source_id__startswith=str(fy.id)).order_by("-id").first())


def _closing_lines(fy):
    act = _activity(fy.legal_entity_id, fy.start_date, fy.end_date)
    accs = Account.objects.filter(legal_entity_id=fy.legal_entity_id, is_postable=True, type__in=["revenue", "expense"]).order_by("code")
    lines, net, preview = [], ZERO, []
    for a in accs:
        v = act.get(a.id, ZERO)
        if v > 0:
            lines.append(Line(a, credit=v))
        elif v < 0:
            lines.append(Line(a, debit=-v))
        if v:
            preview.append({"code": a.code, "name_ar": a.name_ar, "name_en": a.name_en, "debit": str(-v if v < 0 else ZERO), "credit": str(v if v > 0 else ZERO)})
        net += v
    if net > 0:      # debit balance overall = loss
        lines.append(Line("RETAINED_EARNINGS", debit=net, description="loss for the year"))
    elif net < 0:
        lines.append(Line("RETAINED_EARNINGS", credit=-net, description="profit for the year"))
    return lines, net, preview


def closing_preview(fy: FiscalYear) -> dict:
    """What closing would post, without posting: each P&L account, and the profit (or loss) going to retained earnings."""
    from apps.accounting.services.closing import checklist
    lines, net, preview = _closing_lines(fy)
    return {"year": fy.name, "checks": checklist(fy.periods.order_by("-number").first(), year=True), "date": fy.end_date.isoformat(), "lines": preview, "result": str(-net),
            "outcome": "profit" if net < 0 else "loss" if net > 0 else "nil", "closed": active_closing(fy) is not None, "ended": accounting_date() > fy.end_date,
            "open_periods": fy.periods.filter(status="open").count()}


def close_year(fy: FiscalYear, user, *, reason="") -> JournalEntry:
    """Move the year's revenue and expense balances to retained earnings on the last day, then close every period of
    the year in the same transaction — so nothing can be posted into a closed year afterwards. Reopening the year
    reverses the closing entry (reopen_year)."""
    from apps.accounting.services.integrity import check_books
    from apps.accounting.services.closing import estimate_findings, policy_findings, require_closable
    from apps.accounting.services.ledger import close_period
    if accounting_date() <= fy.end_date:   # closed early, every sale left in the year would be refused
        raise DomainError(code="year_not_ended", details={"end": fy.end_date.isoformat()})
    with transaction.atomic():
        FiscalYear.objects.select_for_update().get(id=fy.id)
        if active_closing(fy) is not None:
            raise DomainError(code="year_already_closed")
        unapproved = policy_findings(fy.legal_entity, year=True) + estimate_findings(fy, year=True)
        require_closable(unapproved, reason)       # also when every month was closed before
        lines, net, _ = _closing_lines(fy)
        if not lines:
            raise DomainError(code="nothing_to_close")
        attempt = JournalEntry.objects.filter(legal_entity_id=fy.legal_entity_id, source_type=CLOSING, source_id__startswith=str(fy.id)).count()
        je = post_entry(legal_entity_id=fy.legal_entity_id, entry_date=fy.end_date, kind="auto", source_type=CLOSING,
                        source_id=str(fy.id) if attempt == 0 else f"{fy.id}:{attempt + 1}", event_type="closing", user=user,
                        memo=f"Year-end closing {fy.name}", lines=lines)
        books = check_books(fy.legal_entity)
        for p in fy.periods.filter(status="open").order_by("number"):
            close_period(p, user, reason=reason, books=books)   # a blocked period undoes the whole close
    audit("fiscal_year.closed", tenant_id=fy.tenant_id, actor=user, obj=fy, reason=reason.strip(),
          data={"entry": je.number, "result": str(-net)} | ({"accepted": [f["code"] for f in unapproved]} if unapproved else {}))
    return je


def reopen_year(fy: FiscalYear, user, reason: str) -> JournalEntry:
    """Undo a year-end close: reopen the last period and reverse the closing entry (kept, with its reversal). Late
    entries can then be posted and the year closed again from fresh balances."""
    if not reason.strip():
        raise DomainError(code="reason_required")
    with transaction.atomic():
        FiscalYear.objects.select_for_update().get(id=fy.id)
        je = active_closing(fy)
        if je is None:
            raise DomainError(code="year_not_closed")
        last = fy.periods.order_by("-number").first()
        FiscalPeriod.objects.filter(id=last.id).update(status=FiscalPeriod.Status.OPEN, closed_at=None, closed_by=None)
        rev = reverse_entry(je, on=fy.end_date, user=user, reason=reason, by_source=True)
    audit("fiscal_year.reopened", tenant_id=fy.tenant_id, actor=user, obj=fy, reason=reason, data={"reversed": je.number})
    return rev


# ---------- frozen versions ----------
def freeze(*, entity, kind: str, params: dict, data: dict, note: str, user) -> ReportVersion:
    blob = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    rv = ReportVersion.objects.create(legal_entity=entity, kind=kind, params=params, data=data,
                                      sha256=hashlib.sha256(blob.encode()).hexdigest(), note=note, created_by=user)
    audit("report.frozen", tenant_id=rv.tenant_id, actor=user, obj=rv, data={"kind": kind, "sha256": rv.sha256})
    return rv


def verify(rv: ReportVersion) -> bool:
    blob = json.dumps(rv.data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest() == rv.sha256
