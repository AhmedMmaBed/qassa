"""Settling the company's own payment methods. They share one clearing account; what each provider still owes comes from the payments."""
from decimal import Decimal

from django.db import transaction
from django.db.models import CharField, Exists, OuterRef, Q, Sum
from django.db.models.functions import Cast

from apps.accounting.models import JournalEntry
from apps.accounting.services import banks
from apps.accounting.services.finance import balance_of
from apps.accounting.services.posting import Line, post_entry, resolve_role, reverse_entry
from apps.audit.services.log import record as audit
from apps.core.dates import accounting_date
from apps.core.errors import DomainError
from apps.core.money import money
from apps.finance.models import MethodSettlement
from apps.finance.services.tax import reversed_ids
from apps.pos.models import Payment, PaymentMethod
from apps.tenancy.models import LegalEntity

ZERO = Decimal("0.000")
SOURCE = "finance.method_settlement"


def in_force(entity):
    return MethodSettlement.objects.filter(legal_entity=entity).exclude(id__in=reversed_ids(SOURCE))


def owed(entity) -> dict[int, dict]:
    """method id → {taken, settled, fees, open}"""
    out = {}
    for r in (Payment.objects.filter(invoice__legal_entity=entity, method="custom").order_by().values("custom_method_id")
              .annotate(i=Sum("amount", filter=Q(direction="in")), o=Sum("amount", filter=Q(direction="out")))):
        out[r["custom_method_id"]] = {"taken": (r["i"] or ZERO) - (r["o"] or ZERO), "settled": ZERO, "fees": ZERO}
    for r in in_force(entity).order_by().values("method_id").annotate(g=Sum("gross"), f=Sum("fees")):
        out.setdefault(r["method_id"], {"taken": ZERO}).update(settled=r["g"], fees=r["f"])
    for x in out.values():
        x["open"] = x["taken"] - x["settled"]
    return out


def _open_on(entity, method, day) -> Decimal:
    """What the provider owed for this method at the end of a day: its own payments by the date they were booked on, less its settlements."""
    booked = JournalEntry.objects.filter(source_type="pos.payment", source_id=Cast(OuterRef("pk"), CharField()), entry_date__lte=day)
    r = Payment.objects.filter(Exists(booked), invoice__legal_entity=entity, method="custom", custom_method=method).aggregate(
        i=Sum("amount", filter=Q(direction="in")), o=Sum("amount", filter=Q(direction="out")))
    done = in_force(entity).filter(method=method, settled_on__lte=day).aggregate(s=Sum("gross"))["s"]
    return (r["i"] or ZERO) - (r["o"] or ZERO) - (done or ZERO)


def settle(entity, *, method_id, settled_on, gross, fees, reference, user, bank_id=None) -> MethodSettlement:
    gross, fees = money(gross), money(fees or 0)
    if gross <= 0 or fees < 0 or fees >= gross or settled_on > accounting_date():
        raise DomainError(code="settlement_values_invalid")
    if not reference.strip():
        raise DomainError(code="payment_reference_required")
    with transaction.atomic():
        LegalEntity.objects.select_for_update().get(id=entity.id)      # one settlement of the shared account at a time
        method = PaymentMethod.objects.filter(id=method_id).first()
        if method is None:
            raise DomainError(code="payment_method_unknown")
        if in_force(entity).filter(method=method, reference=reference.strip()).exists():
            raise DomainError(code="settlement_exists")
        # what an accountant already cleared by hand has left the account, whatever the payments say
        clearing = resolve_role(entity.id, "OTHER_PAYMENTS_CLEARING")
        # and money cannot reach the bank before the sale it comes from, whichever other methods share the account
        left = min(owed(entity).get(method.id, {"open": ZERO})["open"], _open_on(entity, method, settled_on),
                   balance_of(entity.id, clearing), balance_of(entity.id, clearing, settled_on))
        if gross > left:
            raise DomainError(code="settlement_exceeds_clearing", details={"open": str(left)})
        s = MethodSettlement.objects.create(legal_entity=entity, method=method, settled_on=settled_on, gross=gross, fees=fees, reference=reference.strip(), created_by=user)
        lines = [Line(banks.account(entity.id, bank_id), debit=gross - fees, description=s.reference)] + ([Line("PAYMENT_FEES", debit=fees, description=method.name_ar)] if fees else [])
        post_entry(legal_entity_id=entity.id, entry_date=settled_on, user=user, kind="auto", source_type=SOURCE, source_id=str(s.id), event_type="settled",
                   memo=f"{method.name_ar} {s.reference}", lines=[*lines, Line("OTHER_PAYMENTS_CLEARING", credit=gross, description=method.name_ar)])
        audit("finance.method_settled", tenant_id=entity.tenant_id, actor=user, obj=s, data={"gross": str(gross), "fees": str(fees)})
    return s


def cancel(s, *, reason, user) -> None:
    if not reason.strip():
        raise DomainError(code="reason_required")
    je = JournalEntry.objects.get(source_type=SOURCE, source_id=str(s.id), event_type="settled")
    with transaction.atomic():
        reverse_entry(je, on=max(accounting_date(), s.settled_on), user=user, reason=reason.strip(), by_source=True)
        audit("finance.method_settlement_cancelled", tenant_id=s.tenant_id, actor=user, obj=s, reason=reason.strip())
