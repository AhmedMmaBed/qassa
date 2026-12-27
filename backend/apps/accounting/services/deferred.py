"""Money customers have paid for what they have not received yet: packages and booking deposits. The report reads the
ledger; beside it, the same balance is worked out from the documents (packages sold, sessions used, deposits), and any
difference between the two is shown, never hidden."""
from datetime import date
from decimal import Decimal

from django.db.models import F, Q, Sum
from django.db.models.functions import Coalesce

from apps.accounting.models import JournalEntry, JournalLine
from apps.accounting.services.closing import _midnight_after
from apps.accounting.services.posting import resolve_role
from apps.core.money import money

ZERO = Decimal("0.000")
# what each event does to the balance; the sign says how it is shown (received +, everything else is a deduction)
PACKAGES = {"invoice.issued": "received", "package.redeemed": "earned", "credit_note.issued": "refunded"}
DEPOSITS = {"deposit.received": "received", "payment.received": "used", "deposit.refunded": "refunded", "deposit.forfeited": "kept"}


def _movement(entity_id, role, events, d_from, d_to) -> dict:
    acc = resolve_role(entity_id, role)
    lines = JournalLine.objects.filter(account=acc, entry__status=JournalEntry.Status.POSTED, entry__entry_date__lte=d_to)
    a = lines.filter(entry__entry_date__lt=d_from).aggregate(d=Sum("debit"), c=Sum("credit"))
    opening = (a["c"] or ZERO) - (a["d"] or ZERO)
    out = {"opening": opening, **{k: ZERO for k in events.values()}, "other": ZERO}
    closing = opening
    for r in (lines.filter(entry__entry_date__gte=d_from)
              .annotate(event=Coalesce("entry__reversal_of__event_type", "entry__event_type"))   # a reversal takes back what its entry did
              .values("event").annotate(d=Sum("debit"), c=Sum("credit"))):
        up, column = r["c"] - r["d"], events.get(r["event"], "other")
        out[column] += up if column in ("received", "other") else -up
        closing += up
    return {**out, "closing": closing}


def packages_owed(entity, as_of: date) -> list[dict]:
    """Each package still owed on that day, from the invoices: its price less the sessions given, at the value fixed at sale."""
    from apps.loyalty.models import CustomerPackage
    from apps.pos.models import CreditNoteLine
    before = _midnight_after(as_of)
    rows = (CustomerPackage.objects.select_related("customer", "plan", "sold_on_line__invoice")
            .annotate(sold_at=Coalesce("sold_on_line__invoice__offline_at", "sold_on_line__invoice__issued_at"))
            .filter(sold_on_line__invoice__legal_entity=entity, sold_at__lt=before)
            .exclude(sold_on_line__in=CreditNoteLine.objects.filter(credit_note__issued_at__lt=before).values("invoice_line")))
    given = Q(redemptions__invoice__offline_at__lt=before) | Q(redemptions__invoice__offline_at__isnull=True, redemptions__invoice__issued_at__lt=before)
    out = []
    for k in rows.annotate(used=Sum("redemptions__qty", filter=given), value=Sum(F("redemptions__unit_price") * F("redemptions__qty"), filter=given)).order_by("expires_on", "id"):
        left = k.sessions_total - int(k.used or 0)
        owed = money(k.sold_on_line.line_total - (k.value or ZERO))
        if left > 0 and owed:   # a finished package owes nothing, whatever its rounding
            out.append({"id": k.id, "customer": k.customer.full_name, "name_ar": k.plan.name_ar, "name_en": k.plan.name_en,
                        "invoice": k.sold_on_line.invoice.number, "sold": k.sold_on_line.line_total, "sessions": k.sessions_total,
                        "left": left, "owed": owed, "expires_on": k.expires_on.isoformat(), "expired": k.expires_on < as_of})
    return out


def deposits_owed(entity, as_of: date) -> list[dict]:
    """Each booking deposit still held on that day: what was paid less what went to the bill, back to the customer, or was kept."""
    from apps.payments.models import OnlinePayment, OnlineRefund
    from apps.pos.models import Payment
    before = _midnight_after(as_of)
    held = {p.id: p for p in OnlinePayment.objects.select_related("appointment__customer", "appointment__branch").filter(
        purpose="deposit", status="paid", settled_at__lt=before, appointment__branch__legal_entity=entity)}
    kept = {s.split(":")[0] for s in JournalEntry.objects.filter(legal_entity=entity, event_type="deposit.forfeited", entry_date__lte=as_of).values_list("source_id", flat=True)}
    used = dict(Payment.objects.filter(method="deposit", direction="in", received_at__lt=before, invoice__legal_entity=entity)
                .values_list("invoice__appointment").annotate(s=Sum("amount")))
    back = dict(OnlineRefund.objects.filter(online_payment__in=held, status="success", settled_at__lt=before)
                .values_list("online_payment").annotate(s=Sum("amount")))
    out = []
    for p in held.values():
        owed = ZERO if str(p.id) in kept else p.amount - used.get(p.appointment_id, ZERO) - back.get(p.id, ZERO)
        if owed:
            c = p.appointment.customer
            out.append({"id": p.id, "customer": c.full_name if c else "", "reference": p.reference, "paid": p.amount, "owed": owed,
                        "visit": p.appointment.starts_at.date().isoformat()})
    return out


def report(entity, d_from: date, d_to: date) -> dict:
    from apps.accounting.services.finance import _stringify
    packages = _movement(entity.id, "CONTRACT_LIABILITY_PACKAGES", PACKAGES, d_from, d_to)
    deposits = _movement(entity.id, "CUSTOMER_DEPOSITS", DEPOSITS, d_from, d_to)
    pk, dp = packages_owed(entity, d_to), deposits_owed(entity, d_to)
    for m, rows in ((packages, pk), (deposits, dp)):
        m["documents"] = sum((r["owed"] for r in rows), ZERO)
        m["difference"] = m["closing"] - m["documents"]
    # An expired package stays owed until the accountant approves how to treat it: nothing is released to revenue
    packages["expired"] = sum((r["owed"] for r in pk if r["expired"]), ZERO)
    return _stringify({"from": d_from.isoformat(), "to": d_to.isoformat(), "packages": packages, "deposits": deposits,
                       "open_packages": pk, "open_deposits": dp})
