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


def _of(qs, entity, bill=""):
    """Supplier bills (or what points at one) of this entity: a bill belongs to its receipt's branch, a landed-cost bill to its own."""
    return qs.filter(Q(**{f"{bill}receipt__branch__legal_entity": entity}) | Q(**{f"{bill}branch__legal_entity": entity}))


def _documents(entity):
    """(name, documents that must have an entry, source type, event)"""
    from apps.inventory.models import GoodsReceipt, SupplierBill, SupplierPayment, SupplierRefund, SupplierReturn
    from apps.pos.models import BadDebt, BadDebtBack, CashSession, CreditNote, Invoice, LateCash, Payment
    from apps.staff.models import CommissionEntry, TipPayout
    from apps.tenancy.models import LegalEntity
    paid = CommissionEntry.objects.all() if LegalEntity.objects.count() == 1 else CommissionEntry.objects.none()   # kept per employee, not per legal entity
    return [
        ("invoice", Invoice.objects.filter(legal_entity=entity, total__gt=0), "pos.invoice", "invoice.issued"),
        ("invoice_tip", Invoice.objects.filter(legal_entity=entity, tip__gt=0), "pos.invoice", "invoice.tip"),
        ("credit_note", CreditNote.objects.filter(invoice__legal_entity=entity, total__gt=0), "pos.credit_note", "credit_note.issued"),
        ("payment", Payment.objects.filter(invoice__legal_entity=entity, direction="in"), "pos.payment", "payment.received"),
        ("refund", Payment.objects.filter(invoice__legal_entity=entity, direction="out"), "pos.payment", "refund.paid"),
        ("bad_debt", BadDebt.objects.filter(invoice__legal_entity=entity), "pos.bad_debt", "debt.written_off"),
        ("bad_debt_back", BadDebtBack.objects.filter(bad_debt__invoice__legal_entity=entity).exclude(kind="cancelled"), "pos.bad_debt_back", "debt.restored"),
        ("cash_variance", CashSession.objects.filter(branch__legal_entity=entity, variance_status="approved"), "pos.cash_session", "cash.variance"),
        ("cash_opening", CashSession.objects.filter(branch__legal_entity=entity, opening_status="approved", float_source="unexplained"),
         "pos.cash_session", "cash.opening_variance"),
        ("late_cash", LateCash.objects.filter(session__branch__legal_entity=entity).exclude(status="pending"), "pos.late_cash", "cash.late_sale"),
        ("cash_transfer", CashTransfer.objects.filter(legal_entity=entity, status__in=("in_transit", "done")), "cash_transfer", "moved"),
        ("goods_receipt", GoodsReceipt.objects.filter(branch__legal_entity=entity, total__gt=0), "inventory.grn", "goods.received"),
        ("supplier_bill", _of(SupplierBill.objects.all(), entity).filter(amount__gt=0), "inventory.bill", "bill.recorded"),
        ("supplier_payment", _of(SupplierPayment.objects.exclude(method="debit"), entity, "bill__"), "inventory.supplier_payment", "supplier.paid"),
        ("supplier_return", SupplierReturn.objects.filter(receipt__branch__legal_entity=entity, total__gt=0), "inventory.supplier_return", "goods.returned"),
        ("supplier_refund", SupplierRefund.objects.filter(supplier_return__receipt__branch__legal_entity=entity), "inventory.supplier_refund", "supplier.refunded"),
        ("expense", Expense.objects.filter(legal_entity=entity), "expense", "recorded"),
        ("asset", FixedAsset.objects.filter(legal_entity=entity), "asset", "acquired"),
        ("tip_payout", TipPayout.objects.filter(branch__legal_entity=entity), "staff.tip_payout", "tip.paid"),
        ("commission_accrual", Invoice.objects.filter(legal_entity=entity).filter(
            Exists(CommissionEntry.objects.filter(invoice_line__invoice=OuterRef("pk"), kind="accrual"))), "pos.invoice", "commission.accrued"),
        ("commission_payout", paid.filter(kind="payout"), "staff.commission_payout", "commission.paid"),
        ("commission_cancel", paid.filter(kind="cancel"), "staff.commission_cancel", "commission.cancelled"),
        ("commission_recovery", paid.filter(kind="recovery"), "staff.commission_recovery", "commission.recovered"),
    ]


def _control_accounts(entity, single_entity):
    """(role, what the documents say its balance is) — debit balances positive."""
    from apps.inventory.models import GoodsReceipt, StockLevel, SupplierBill, SupplierPayment, SupplierRefund, SupplierReturn
    from apps.pos.models import BadDebt, BadDebtBack, CreditNote, GiftCardEntry, Invoice, Payment, StoreCreditEntry
    from apps.pos.services.rounding import SETTLED
    from apps.staff.models import CommissionEntry, TipPayout
    inv, pay = Invoice.objects.filter(legal_entity=entity), Payment.objects.filter(invoice__legal_entity=entity)
    yield "AR_CUSTOMERS", (_sum(inv, "total") + _sum(inv, "tip") - _sum(CreditNote.objects.filter(invoice__legal_entity=entity), "total")
                           - _sum(pay.filter(direction="in"), SETTLED) + _sum(pay.filter(direction="out"), SETTLED)
                           - _sum(BadDebt.objects.filter(invoice__legal_entity=entity)) + _sum(BadDebtBack.objects.filter(bad_debt__invoice__legal_entity=entity)))
    for kind, role in (("retail", "INVENTORY_RETAIL"), ("supply", "INVENTORY_SUPPLIES")):
        yield role, _sum(StockLevel.objects.filter(branch__legal_entity=entity, product__kind=kind), "value")
    back = SupplierReturn.objects.filter(receipt__branch__legal_entity=entity)
    yield "AP_SUPPLIERS", -(_sum(_of(SupplierBill.objects.all(), entity)) - _sum(_of(SupplierPayment.objects.exclude(method="debit"), entity, "bill__"))
                            - _sum(back.filter(before_bill=False), "total") + _sum(SupplierRefund.objects.filter(supplier_return__in=back))
                            + _sum(FixedAsset.objects.filter(legal_entity=entity, paid_from="payable").exclude(id__in=cancelled("asset", "acquired")), "cost"))
    yield "GRNI", -(_sum(GoodsReceipt.objects.filter(branch__legal_entity=entity, bill__isnull=True), "total")
                    - _sum(back.filter(before_bill=True, receipt__bill__isnull=True), "total"))
    yield "CONTRACT_LIABILITY_PACKAGES", -sum((p["owed"] for p in packages_owed(entity, accounting_date())), ZERO)
    yield "CUSTOMER_DEPOSITS", -sum((d["owed"] for d in deposits_owed(entity, accounting_date())), ZERO)
    yield "GIFT_CARDS", -_sum(GiftCardEntry.objects.filter(card__legal_entity=entity))
    yield "CUSTOMER_WALLET", -_sum(StoreCreditEntry.objects.filter(legal_entity=entity))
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
    from apps.inventory.models import Product
    from apps.inventory.services import layers
    if layers.used(entity) or Product.objects.filter(actual_cost=True).exists():
        out += [{"check": name, "documents": ids} for name, ids in layers.wrong(entity).items() if ids]
    # rounding is an expense account, emptied at the year's end: only what the payments posted is compared. Read by the kind of account, not
    # through the role: the role may move to another expense account while old entries stay, and rounding is the only expense a payment posts
    from apps.pos.models import Payment
    pay = Payment.objects.filter(invoice__legal_entity=entity)
    expected = _sum(pay.filter(direction="out"), "rounding") - _sum(pay.filter(direction="in"), "rounding")
    r = JournalLine.objects.filter(entry__in=posted.filter(source_type="pos.payment"), account__type="expense").aggregate(d=Sum("debit"), c=Sum("credit"))
    actual = (r["d"] or ZERO) - (r["c"] or ZERO)
    if actual != expected:
        out.append({"check": "CASH_ROUNDING", "expected": str(expected), "actual": str(actual), "difference": str(actual - expected)})
    return out
