"""Sales tax. Prices include it: the tax is taken out of the line, the customer's total never changes.

  sale            Cr revenue net · Cr output tax                return      Dr sales returns net · Dr output tax
  supplier bill   Dr input tax beside the goods                 filing      Dr output tax · Cr input tax · difference to tax due
Gift cards carry no tax when sold: the goods bought with them do. Prepaid packages cannot be sold with tax yet."""
from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import BigIntegerField, Sum
from django.db.models.functions import Cast

from apps.accounting.models import JournalEntry, JournalLine
from apps.accounting.services import banks
from apps.accounting.services.finance import balance_of
from apps.accounting.services.posting import Line, post_entry, resolve_role, reverse_entry
from apps.audit.services.log import record as audit
from apps.core.dates import accounting_date
from apps.core.errors import DomainError
from apps.core.money import money
from apps.finance.models import TaxFiling, TaxPayment, TaxRate, TaxSetup
from apps.finance.services.chart import add_rows
from apps.finance.templates import TAX

ZERO = Decimal("0.000")
FILING, PAYMENT = "finance.tax_filing", "finance.tax_payment"


# ---------- on a sale ----------
class Taxer:
    """The rates of one legal entity on one day."""
    def __init__(self, setup, on):
        self.number, self.default, self.rates = setup.number, setup.default_code, {}
        for r in TaxRate.objects.filter(legal_entity_id=setup.legal_entity_id, valid_from__lte=on).order_by("valid_from"):
            self.rates[r.code] = r
        if self.default not in self.rates:
            raise DomainError(code="tax_rate_missing", details={"code": self.default})

    def of(self, amount, category="") -> dict:
        r = self.rates.get(category) or self.rates[self.default]
        return {"tax_code": r.code, "tax_percent": r.percent, "tax": inside(amount, r.percent)}


def inside(amount, percent) -> Decimal:
    """The tax inside an amount that includes it."""
    return money(amount * percent / (100 + percent))


def taxer(entity_id, on) -> Taxer | None:
    s = TaxSetup.objects.filter(legal_entity_id=entity_id, starts_on__lte=on).first()
    return Taxer(s, on) if s and (s.ends_on is None or on <= s.ends_on) else None


def check_input(entity_id, on, amount, tax) -> None:
    """Tax on a supplier's bill can be claimed back only by a registered company."""
    if tax < 0 or tax > amount:
        raise DomainError(code="tax_amount_invalid")
    if tax and taxer(entity_id, on) is None:
        raise DomainError(code="tax_not_registered")


def of_return(line, before, amount) -> Decimal:
    """The tax in a return of `amount` after `before` came back already: the last return gives back exactly what is left."""
    if not line.tax:
        return ZERO
    return money(line.tax * (before + amount) / line.line_total) - money(line.tax * before / line.line_total)


# ---------- setting up ----------
def register(entity, *, number, starts_on, default, user, ends_on=None) -> TaxSetup:
    """default: {code, name_ar, name_en, kind, percent}, only for a new registration; or the code of a rate on file."""
    if not number.strip():
        raise DomainError(code="tax_number_required")
    with transaction.atomic():
        s = TaxSetup.objects.select_for_update().filter(legal_entity=entity).first()
        today = accounting_date()
        if s and s.starts_on != starts_on and (s.starts_on <= today or starts_on < today):
            raise DomainError(code="tax_already_started")
        if s is None and starts_on < today:        # invoices already issued would have no tax
            raise DomainError(code="tax_start_past")
        if ends_on is not None and (ends_on < starts_on or ends_on < today) and (s is None or s.ends_on != ends_on):
            raise DomainError(code="tax_end_invalid")
        if isinstance(default, dict):
            add_rate(entity, valid_from=starts_on, user=user, **default)
            default = default["code"]
        if not TaxRate.objects.filter(legal_entity=entity, code=default, valid_from__lte=starts_on).exists():
            raise DomainError(code="tax_rate_missing", details={"code": default})
        add_rows(entity, TAX, user)
        s, _ = TaxSetup.objects.update_or_create(legal_entity=entity, defaults=dict(number=number.strip(), starts_on=starts_on, ends_on=ends_on, default_code=default))
        audit("tax.registered", tenant_id=entity.tenant_id, actor=user, obj=s, data={"number": s.number, "from": str(starts_on), "to": str(ends_on or ""), "default": default})
    return s


def add_rate(entity, *, code, name_ar, percent, valid_from, user, name_en="", kind="standard") -> TaxRate:
    setup = TaxSetup.objects.filter(legal_entity=entity).first()
    if setup and setup.starts_on <= accounting_date() and valid_from < accounting_date():
        raise DomainError(code="tax_rate_past")
    percent = Decimal(percent)
    if (kind == "standard") != (percent > 0) or percent > 100 or kind not in TaxRate.Kind.values:
        raise DomainError(code="tax_percent_invalid")
    try:
        with transaction.atomic():
            r = TaxRate.objects.create(legal_entity=entity, code=code.strip().upper(), name_ar=name_ar.strip(), name_en=name_en.strip(), kind=kind, percent=percent, valid_from=valid_from)
    except IntegrityError:
        raise DomainError(code="tax_rate_exists")
    audit("tax.rate_added", tenant_id=entity.tenant_id, actor=user, obj=r, data={"code": r.code, "percent": str(percent), "from": str(valid_from)})
    return r


def drop_rate(rate, user) -> None:
    """Only a rate that has not begun: later it is part of issued invoices."""
    setup = TaxSetup.objects.filter(legal_entity_id=rate.legal_entity_id).first()
    if rate.valid_from <= accounting_date() or (setup and setup.default_code == rate.code
                                                and not TaxRate.objects.filter(legal_entity_id=rate.legal_entity_id, code=rate.code, valid_from__lte=setup.starts_on).exclude(id=rate.id).exists()):
        raise DomainError(code="tax_rate_used")
    audit("tax.rate_removed", tenant_id=rate.tenant_id, actor=user, obj=rate, data={"code": rate.code, "from": str(rate.valid_from)})
    rate.delete()


# ---------- the return ----------
def _posted(entity, d_from, d_to, source, event):
    """Ids of the documents whose entry falls in these days: the same dates as the ledger."""
    return (JournalEntry.objects.filter(legal_entity=entity, source_type=source, event_type=event, status="posted", entry_date__gte=d_from, entry_date__lte=d_to)
            .annotate(doc=Cast("source_id", BigIntegerField())).values("doc"))


def tax_return(entity, d_from, d_to) -> dict:
    from apps.inventory.models import SupplierBill, SupplierReturn
    from apps.pos.models import CreditNoteLine, InvoiceLine
    rows = {}

    def add(qs, code, percent, gross, sign):
        for r in qs.order_by().values(code, percent).annotate(g=Sum(gross), t=Sum("tax")):
            x = rows.setdefault((r[code], r[percent]), {"sales": ZERO, "returns": ZERO, "tax": ZERO})
            x["sales" if sign > 0 else "returns"] += r["g"] - r["t"]
            x["tax"] += sign * r["t"]
    add(InvoiceLine.objects.filter(invoice_id__in=_posted(entity, d_from, d_to, "pos.invoice", "invoice.issued")).exclude(tax_code=""), "tax_code", "tax_percent", "line_total", 1)
    add(CreditNoteLine.objects.filter(credit_note_id__in=_posted(entity, d_from, d_to, "pos.credit_note", "credit_note.issued")).exclude(invoice_line__tax_code=""),
        "invoice_line__tax_code", "invoice_line__tax_percent", "amount", -1)
    names = {r.code: r for r in TaxRate.objects.filter(legal_entity=entity).order_by("valid_from")}
    bills = SupplierBill.objects.filter(id__in=_posted(entity, d_from, d_to, "inventory.bill", "bill.recorded"), tax__gt=0).aggregate(a=Sum("amount"), t=Sum("tax"))
    back = SupplierReturn.objects.filter(id__in=_posted(entity, d_from, d_to, "inventory.supplier_return", "goods.returned"), tax__gt=0).aggregate(a=Sum("total"), t=Sum("tax"))
    out, inp = sum((x["tax"] for x in rows.values()), ZERO), (bills["t"] or ZERO) - (back["t"] or ZERO)

    def moved(role, sign):          # filings empty the accounts; they are not part of the period's tax
        a = (JournalLine.objects.filter(account=resolve_role(entity.id, role), entry__status="posted", entry__entry_date__gte=d_from, entry__entry_date__lte=d_to)
             .exclude(entry__source_type=FILING).exclude(entry__reversal_of__source_type=FILING).aggregate(d=Sum("debit"), c=Sum("credit")))
        net = (a["d"] or ZERO) - (a["c"] or ZERO)
        return net if sign > 0 or not net else -net
    ledger_out, ledger_in = moved("TAX_OUTPUT", -1), moved("TAX_INPUT", 1)
    return {"from": d_from.isoformat(), "to": d_to.isoformat(),
            "sales": [{"code": c, "percent": str(p), "name_ar": names[c].name_ar if c in names else c, "name_en": names[c].name_en if c in names else c,
                       "kind": names[c].kind if c in names else "", "sales": str(x["sales"]), "returns": str(x["returns"]), "net": str(x["sales"] - x["returns"]), "tax": str(x["tax"])}
                      for (c, p), x in sorted(rows.items())],
            "purchases": {"net": str((bills["a"] or ZERO) - (bills["t"] or ZERO) - (back["a"] or ZERO) + (back["t"] or ZERO)), "tax": str(inp)},
            "manual_input": str(ledger_in - inp), "manual_output": str(ledger_out - out),      # posted by journal entry
            "output": str(ledger_out), "input": str(ledger_in), "due": str(ledger_out - ledger_in)}


def reversed_ids(source) -> list[int]:
    return [int(i) for i in JournalEntry.objects.filter(reversal_of__source_type=source, status="posted").values_list("reversal_of__source_id", flat=True)]


def filings(entity):
    """Those in force."""
    return TaxFiling.objects.filter(legal_entity=entity).exclude(id__in=reversed_ids(FILING))


def next_period(entity):
    last = filings(entity).first()
    setup = TaxSetup.objects.filter(legal_entity=entity).first()
    if setup is None:
        raise DomainError(code="tax_not_registered")
    return last.date_to + timedelta(days=1) if last else setup.starts_on


def file_return(entity, *, date_to, reference, user) -> TaxFiling:
    """Takes everything in the tax accounts up to the day, so an entry dated back into a filed period goes into the next return."""
    with transaction.atomic():
        TaxSetup.objects.select_for_update().filter(legal_entity=entity).first() or _raise("tax_not_registered")
        d_from = next_period(entity)
        if date_to < d_from or date_to >= accounting_date():
            raise DomainError(code="tax_period_invalid", details={"from": str(d_from)})
        out, inp = -balance_of(entity.id, resolve_role(entity.id, "TAX_OUTPUT"), date_to), balance_of(entity.id, resolve_role(entity.id, "TAX_INPUT"), date_to)
        f = TaxFiling.objects.create(legal_entity=entity, date_from=d_from, date_to=date_to, output=out, input=inp, reference=reference.strip(),
                                     figures=tax_return(entity, d_from, date_to), created_by=user)
        lines = [_line("TAX_OUTPUT", out), _line("TAX_INPUT", -inp), _line("TAX_PAYABLE", inp - out)]
        if any(lines):
            post_entry(legal_entity_id=entity.id, entry_date=date_to, lines=[x for x in lines if x], user=user, kind="auto", source_type=FILING, source_id=str(f.id),
                       event_type="filed", memo=f"Tax return {d_from} – {date_to}")
        audit("tax.filed", tenant_id=entity.tenant_id, actor=user, obj=f, data={"output": str(out), "input": str(inp)})
    return f


def _raise(code):
    raise DomainError(code=code)


def _line(role, v):
    """A debit of v; a credit when it is negative; nothing when zero."""
    return Line(role, **({"debit": v} if v > 0 else {"credit": -v})) if v else None


def pay_filing(filing, *, paid_on, reference, user, bank_id=None) -> TaxPayment:
    if not reference.strip():
        raise DomainError(code="payment_reference_required")
    with transaction.atomic():
        f = TaxFiling.objects.select_for_update().get(id=filing.id)
        due = f.output - f.input
        if f.id in reversed_ids(FILING) or not due or TaxPayment.objects.filter(filing=f).exists():
            raise DomainError(code="tax_nothing_due")
        if paid_on > accounting_date():
            raise DomainError(code="bad_dates")
        if paid_on < f.date_to:
            raise DomainError(code="tax_period_invalid", details={"from": str(f.date_to)})
        p = TaxPayment.objects.create(filing=f, paid_on=paid_on, reference=reference.strip(), created_by=user)
        post_entry(legal_entity_id=f.legal_entity_id, entry_date=paid_on, lines=[_line("TAX_PAYABLE", due), _line(banks.account(f.legal_entity_id, bank_id), -due)], user=user, kind="auto", source_type=PAYMENT,
                   source_id=str(p.id), event_type="paid", memo=f"Tax {f.date_from} – {f.date_to} {reference.strip()}")
        audit("tax.paid", tenant_id=f.tenant_id, actor=user, obj=p, data={"amount": str(due)})
    return p


def cancel_filing(filing, *, reason, user) -> None:
    """The last unpaid return, taken back with a reversing entry on the same day."""
    if not reason.strip():
        raise DomainError(code="reason_required")
    with transaction.atomic():
        TaxSetup.objects.select_for_update().filter(legal_entity_id=filing.legal_entity_id).first()       # as file_return does: one at a time
        f = TaxFiling.objects.select_for_update().get(id=filing.id)
        last = filings(f.legal_entity).first()
        if last is None or last.id != f.id or TaxPayment.objects.filter(filing=f).exists():
            raise DomainError(code="tax_filing_final")
        je = JournalEntry.objects.filter(source_type=FILING, source_id=str(f.id), event_type="filed").first()
        if je is None:
            raise DomainError(code="tax_filing_final")
        reverse_entry(je, on=f.date_to, user=user, reason=reason.strip(), by_source=True)
        audit("tax.filing_cancelled", tenant_id=f.tenant_id, actor=user, obj=f, reason=reason.strip())
