"""The books check of apps.accounting plus the documents kept here. Finds problems; never corrects them."""
from decimal import Decimal

from django.db.models import CharField, Exists, OuterRef, Sum
from django.db.models.functions import Cast

from apps.accounting.models import AccountRoleMapping, JournalEntry
from apps.accounting.services.finance import balance_of
from apps.accounting.services.integrity import check_books
from apps.accounting.services.posting import resolve_role
from apps.finance.models import MethodSettlement, TaxFiling, TaxPayment
from apps.finance.services.settlements import SOURCE
from apps.finance.services.tax import FILING, PAYMENT, filings

ZERO = Decimal("0.000")


def _sum(qs, f):
    return qs.aggregate(s=Sum(f))["s"] or ZERO


def check(entity) -> list[dict]:
    out = check_books(entity)
    for name, docs, source, event in (("tax_payment", TaxPayment.objects.filter(filing__legal_entity=entity), PAYMENT, "paid"),
                                      ("method_settlement", MethodSettlement.objects.filter(legal_entity=entity), SOURCE, "settled"),
                                      ("tax_filing", TaxFiling.objects.filter(legal_entity=entity).exclude(output=0, input=0), FILING, "filed")):
        entries = JournalEntry.objects.filter(legal_entity=entity, status="posted", source_type=source, event_type=event, source_id=OuterRef("key"))
        missing = list(docs.annotate(key=Cast("pk", CharField())).filter(~Exists(entries)).values_list("pk", flat=True)[:20])
        if missing:
            out.append({"check": f"{name}_without_entry", "documents": missing})
    if AccountRoleMapping.objects.filter(legal_entity=entity, role="TAX_OUTPUT").exists():
        from apps.pos.models import CreditNoteLine, Invoice
        expected = -(_sum(Invoice.objects.filter(legal_entity=entity), "tax_total") - _sum(CreditNoteLine.objects.filter(credit_note__invoice__legal_entity=entity), "tax")
                     - _sum(filings(entity), "output"))
        actual = balance_of(entity.id, resolve_role(entity.id, "TAX_OUTPUT"))
        if actual != expected:
            out.append({"check": "TAX_OUTPUT", "expected": str(expected), "actual": str(actual), "difference": str(actual - expected)})
    return out
