"""Year-end estimates: before a year is closed, the company's accountant answers for each one that applies (policy_text.ESTIMATES),
with the entry that carries it or with a reason. The system works out no amount and posts nothing. Answers are only ever added."""
from django.db import transaction

from apps.accounting.models import Account, FiscalYear, JournalEntry
from apps.accounting.services.finance import active_closing, balance_of
from apps.audit.services.log import record as audit
from apps.core.dates import accounting_date
from apps.core.errors import DomainError
from apps.finance.models import EstimateReview
from apps.finance.policy_text import ASK, ESTIMATES
from apps.finance.services import chart, policies
from apps.finance.templates import ESTIMATE_ACCOUNTS

YEARS = 3      # shown on the screen


def _answers(fy) -> dict:
    """key → the last answer for that year."""
    rows = EstimateReview.objects.filter(fiscal_year=fy).select_related("fiscal_year", "entry__reversed_by", "created_by").prefetch_related("entry__lines__account").order_by("id")
    return {r.key: r for r in rows}


def _undone(answer) -> bool:
    """Reversed inside that year. An accrual turned back on the next year's first day was in force at the year's end."""
    return answer.entry_id is not None and hasattr(answer.entry, "reversed_by") and answer.entry.reversed_by.entry_date <= answer.fiscal_year.end_date


def _asked(fy) -> list[str]:
    return [k for k in ESTIMATES if policies.value(fy.legal_entity_id, k, fy.end_date) == ASK]


def waiting(fy) -> list[str]:
    """The estimates of that year without an answer, or whose entry was reversed since."""
    if not policies.in_use(fy.tenant_id):
        return []
    got = _answers(fy)
    return [k for k in _asked(fy) if k not in got or _undone(got[k])]


def _opens(fy):
    """From the first day of the year's last month: an answer given earlier could not know the year's end."""
    return fy.end_date.replace(day=1)


def answer(fy, *, key: str, number: str, note: str, user) -> EstimateReview:
    number, note = number.strip(), note.strip()
    if not number and len(note) < 3:
        raise DomainError(code="estimate_entry_or_note")
    with transaction.atomic():
        FiscalYear.objects.select_for_update().get(id=fy.id)        # as closing the year does: one after the other
        if active_closing(fy) is not None:
            raise DomainError(code="year_already_closed")
        if accounting_date() < _opens(fy):
            raise DomainError(code="estimate_too_early", details={"from": _opens(fy).isoformat()})
        if key not in _asked(fy):
            raise DomainError(code="estimate_not_asked")
        entry = None
        if number:          # one the accountant wrote, in that year and in force: not a sale, a closing entry or a reversal
            entry = JournalEntry.objects.filter(legal_entity_id=fy.legal_entity_id, number=number, status=JournalEntry.Status.POSTED, kind="manual", source_type="",
                                                entry_date__range=(fy.start_date, fy.end_date), reversal_of__isnull=True).exclude(reversed_by__entry_date__lte=fy.end_date).first()
            if entry is None:
                raise DomainError(code="estimate_entry_unknown")
        row = EstimateReview.objects.create(legal_entity_id=fy.legal_entity_id, fiscal_year=fy, key=key, entry=entry, note=note, created_by=user)
        audit("accounting.estimate_answered", tenant_id=fy.tenant_id, actor=user, obj=row, reason=note, data={"key": key, "year": fy.name, "entry": number})
    return row


def add_accounts(entity, *, key: str, user) -> list[Account]:
    return chart.add_rows(entity, ESTIMATE_ACCOUNTS[key], user)


def _held(entity, account, fy):
    """What the account holds on the year's last day, as a positive amount of allowance or provision."""
    return -balance_of(entity.id, account, fy.end_date)


def _lines(entry) -> list[dict]:
    """On which accounts, for the accountant to see at once that the number belongs to another entry."""
    return [{"code": x.account.code, "name_ar": x.account.name_ar, "name_en": x.account.name_en, "debit": str(x.debit), "credit": str(x.credit)}
            for x in sorted(entry.lines.all(), key=lambda x: x.line_no)] if entry else []


def years(entity) -> dict:
    """What the screen shows: the last years that have begun, each with its estimates; and the accounts an estimate still lacks."""
    today, out = accounting_date(), []
    by_name = {a.name_en: a for a in Account.objects.filter(legal_entity=entity)}
    held = {k: by_name.get(rows[0][2]) for k, rows in ESTIMATE_ACCOUNTS.items()}         # the account that carries the estimate
    for fy in FiscalYear.objects.filter(legal_entity=entity, start_date__lte=today).order_by("-start_date")[:YEARS]:
        got, asked, closed = _answers(fy), _asked(fy), active_closing(fy) is not None
        out.append({"id": fy.id, "name": fy.name, "opens": _opens(fy).isoformat(), "open": not closed and today >= _opens(fy), "closed": closed, "rows": [
            {"key": k, "asked": k in asked, "balance": str(_held(entity, held[k], fy)) if held[k] else None, "answer": (a := got.get(k)) and {"entry": a.entry.number if a.entry_id else "", "reversed": _undone(a), "note": a.note, "lines": _lines(a.entry),
                                                                            "by": policies.person(a.created_by), "created_at": a.created_at}} for k in ESTIMATES]})
    return {"years": out, "accounts": {k: rows[0][1:3] for k, rows in ESTIMATE_ACCOUNTS.items()}, "missing_accounts": {k: [[ar, en] for _, ar, en, *_ in rows if en not in by_name] for k, rows in ESTIMATE_ACCOUNTS.items()}}
