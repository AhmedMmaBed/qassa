"""Read-only proof that the ledger agrees with the documents: every document has its entry, and every control account
equals the sum of the documents behind it. Shared by every business type. Finds problems; never corrects them."""
from decimal import Decimal

from django.db.models import CharField, Exists, F, OuterRef, Q, Sum
from django.db.models.functions import Cast

from apps.accounting.models import AccountRoleMapping, CashTransfer, Expense, FixedAsset, JournalEntry, JournalLine
from apps.accounting.services.deferred import deposits_owed, packages_owed
from apps.accounting.services.finance import cancelled
from apps.core.dates import accounting_date
from apps.core.money import money

ZERO = Decimal("0.000")


def _sum(qs, field="amount") -> Decimal:
    return qs.aggregate(s=Sum(field))["s"] or ZERO


def _documents(entity):
    """(name, documents that must have an entry, source type, event)"""
    from apps.inventory.models import GoodsReceipt, SupplierPayment
    from apps.pos.models import CashSession, CreditNote, Invoice, Payment
    from apps.staff.models import CommissionEntry, TipPayout
    return [
        ("invoice", Invoice.objects.filter(legal_entity=entity, total__gt=0), "pos.invoice", "invoice.issued"),
        ("invoice_tip", Invoice.objects.filter(legal_entity=entity, tip__gt=0), "pos.invoice", "invoice.tip"),
        ("credit_note", CreditNote.objects.filter(invoice__legal_entity=entity, total__gt=0), "pos.credit_note", "credit_note.issued"),
        ("payment", Payment.objects.filter(invoice__legal_entity=entity, direction="in"), "pos.payment", "payment.received"),
        ("refund", Payment.objects.filter(invoice__legal_entity=entity, direction="out"), "pos.payment", "refund.paid"),
        ("cash_variance", CashSession.objects.filter(branch__legal_entity=entity, variance_status="approved"), "pos.cash_session", "cash.variance"),
        ("cash_opening", CashSession.objects.filter(branch__legal_entity=entity, opening_status="approved", float_source="unexplained"),
         "pos.cash_session", "cash.opening_variance"),
        ("cash_transfer", CashTransfer.objects.filter(legal_entity=entity, status__in=("in_transit", "done")), "cash_transfer", "moved"),
        ("goods_receipt", GoodsReceipt.objects.filter(branch__legal_entity=entity, total__gt=0), "inventory.grn", "goods.received"),
        ("supplier_payment", SupplierPayment.objects.filter(bill__receipt__branch__legal_entity=entity), "inventory.supplier_payment", "supplier.paid"),
        ("expense", Expense.objects.filter(legal_entity=entity), "expense", "recorded"),
        ("asset", FixedAsset.objects.filter(legal_entity=entity), "asset", "acquired"),
        ("tip_payout", TipPayout.objects.filter(branch__legal_entity=entity), "staff.tip_payout", "tip.paid"),
        ("commission_accrual", Invoice.objects.filter(legal_entity=entity).filter(
            Exists(CommissionEntry.objects.filter(invoice_line__invoice=OuterRef("pk"), kind="accrual"))), "pos.invoice", "commission.accrued"),
    ]


def _control_accounts(entity, single_entity):
    """(role, what the documents say its balance is) — debit balances positive."""
    from apps.inventory.models import GoodsReceipt, StockLevel, SupplierBill, SupplierPayment
    from apps.pos.models import CreditNote, Invoice, Payment
    from apps.staff.models import CommissionEntry, TipPayout
    inv, pay = Invoice.objects.filter(legal_entity=entity), Payment.objects.filter(invoice__legal_entity=entity)
    yield "AR_CUSTOMERS", (_sum(inv, "total") + _sum(inv, "tip") - _sum(CreditNote.objects.filter(invoice__legal_entity=entity), "total")
                           - _sum(pay.filter(direction="in")) + _sum(pay.filter(direction="out")))
    for kind, role in (("retail", "INVENTORY_RETAIL"), ("supply", "INVENTORY_SUPPLIES")):
        yield role, _sum(StockLevel.objects.filter(branch__legal_entity=entity, product__kind=kind), "value")
    yield "AP_SUPPLIERS", -(_sum(SupplierBill.objects.filter(receipt__branch__legal_entity=entity))
                            - _sum(SupplierPayment.objects.filter(bill__receipt__branch__legal_entity=entity))
                            + _sum(FixedAsset.objects.filter(legal_entity=entity, paid_from="payable").exclude(id__in=cancelled("asset", "acquired")), "cost"))
    yield "GRNI", -_sum(GoodsReceipt.objects.filter(branch__legal_entity=entity, bill__isnull=True), "total")
    yield "CONTRACT_LIABILITY_PACKAGES", -sum((p["owed"] for p in packages_owed(entity, accounting_date())), ZERO)
    yield "CUSTOMER_DEPOSITS", -sum((d["owed"] for d in deposits_owed(entity, accounting_date())), ZERO)
    from apps.accounting.services.treasury import drawer_in_books
    yield "CASH_DRAWER", sum((drawer_in_books(b) for b in entity.branches.values_list("id", flat=True)), ZERO)
    yield "CASH_IN_TRANSIT", _sum(CashTransfer.objects.filter(legal_entity=entity, status="in_transit"))
    if single_entity:   # kept per employee, not per legal entity
        yield "TIPS_PAYABLE", -(_sum(Invoice.objects.filter(tip_staff__isnull=False), "tip") - _sum(TipPayout.objects.all()))
        yield "COMMISSIONS_PAYABLE", -_sum(CommissionEntry.objects.all())


def check_books(entity) -> list[dict]:
    """Differences found, as {check, expected, actual, difference | documents}. An empty list means the books agree."""
    from apps.pos.models import CreditNote, InvoiceLine
    from apps.tenancy.models import LegalEntity
    out = []
    posted = JournalEntry.objects.filter(legal_entity=entity, status=JournalEntry.Status.POSTED)
    uneven = list(posted.annotate(d=Sum("lines__debit"), c=Sum("lines__credit")).filter(Q(d__isnull=True) | ~Q(d=F("c"))).values_list("number", flat=True)[:20])
    if uneven:
        out.append({"check": "unbalanced_entries", "documents": uneven})
    misplaced = list(posted.filter(Q(entry_date__lt=F("period__start_date")) | Q(entry_date__gt=F("period__end_date"))).values_list("number", flat=True)[:20])
    if misplaced:
        out.append({"check": "entry_outside_period", "documents": misplaced})
    for name, docs, source, event in _documents(entity):
        entries = posted.filter(source_type=source, event_type=event, source_id=OuterRef("key"))
        missing = list(docs.annotate(key=Cast("pk", CharField())).filter(~Exists(entries)).values_list("pk", flat=True)[:20])
        if missing:
            out.append({"check": f"{name}_without_entry", "documents": missing})
    over = list(CreditNote.objects.filter(invoice__legal_entity=entity, lines__invoice_line__in=InvoiceLine.objects.annotate(
        back=Sum("credit_lines__amount")).filter(back__gt=F("line_total")).values("pk")).distinct().order_by("pk").values_list("number", flat=True)[:20])
    if over:
        out.append({"check": "returned_more_than_sold", "documents": over})
    accounts = dict(AccountRoleMapping.objects.filter(legal_entity=entity).values_list("role", "account_id"))
    balances = {r["account_id"]: r["d"] - r["c"] for r in JournalLine.objects.filter(entry__in=posted).values("account_id").annotate(d=Sum("debit"), c=Sum("credit"))}
    for role, expected in _control_accounts(entity, LegalEntity.objects.count() == 1):
        actual = balances.get(accounts.get(role), ZERO)
        if actual != expected:
            out.append({"check": role, "expected": str(expected), "actual": str(actual), "difference": str(actual - expected)})
    return out
