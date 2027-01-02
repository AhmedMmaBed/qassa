"""What people see of the audit log: the history of one record, in rows a screen can put into words.

The log holds more than the screens it comes from, so nothing leaves it unless it is named here: ACTIONS says which values of
each action may be shown, KINDS says which records have a history, who may open them and which other records belong to them.
An action that is not in ACTIONS is returned as "other": that something happened, by whom and when, and no more.
AuditLog is not a TenantScopedModel: every query on it filters by the company itself.
"""
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.db.models import Q

from apps.audit.models import AuditLog

MONEY, TEXT, CHOICE, FLAG, USER = "money", "text", "choice", "flag", "user"
LIMIT = 200          # the newest rows of one record; `more` says when there are older ones


@dataclass(frozen=True)
class Action:
    shown: dict[str, str] = field(default_factory=dict)     # key in `data` -> how to read it
    reason: bool = False                                    # the reason was typed for this record and is shown on it already


ACTIONS: dict[str, Action] = {
    "pos.invoice.issued": Action({"total": MONEY, "paid": MONEY, "tip": MONEY, "credit": FLAG}),
    "pos.invoice.collected": Action({"amount": MONEY}),
    "pos.age_checked": Action(),
    "pos.exchange": Action({"from": TEXT, "credit_note": TEXT, "rest": MONEY}, reason=True),
    "pos.card_approved": Action({"exchange": FLAG, "amount": MONEY, "cashier": USER}),
    "pos.credit_note.issued": Action({"total": MONEY, "refund": MONEY}, reason=True),
    "pos.credit_note.refunded": Action({"refund": MONEY, "method": CHOICE}),
    "pos.bad_debt.written_off": Action({"amount": MONEY}, reason=True),
    "pos.bad_debt.put_back": Action({"amount": MONEY}),
    "pos.bad_debt.cancelled": Action({"amount": MONEY}, reason=True),
    "pos.installments_created": Action({"parts": TEXT, "balance": MONEY, "first_due": TEXT}),
    "pos.installments_cancelled": Action(),
    "pos.offline_sale": Action({"ref": TEXT}),
    "pos.offline_sale_retried": Action(),
    "pos.offline_sale_reviewed": Action(),
    # the shift's difference is in the data too: it stays there, whoever counts the drawer may not know it (till_blind_count)
    "cash.late_sale.pending": Action({"amount": MONEY}),
    "cash.late_sale.matched": Action({"amount": MONEY}),
    "cash.late_sale.approved": Action({"amount": MONEY}),
    "payments.link_created": Action({"amount": MONEY}),
    "payments.paid": Action({"amount": MONEY}),
    "payments.needs_review": Action(),
    "payments.refund_requested": Action({"amount": MONEY}),
    "payments.refund_decided": Action({"action": CHOICE, "amount": MONEY}, reason=True),
    "payments.refunded": Action({"amount": MONEY}),
    "payments.refunded_twice": Action({"amount": MONEY}),
    "gift_card.sold": Action({"amount": MONEY}),
    "gift_card.code_read": Action(),          # never a digit of the card's number
    "gift_card.blocked": Action(),
    "gift_card.reopened": Action(),
    "gift_card.extended": Action({"to": TEXT}),
    "gift_card.replaced": Action(),
    # named, without any of their values until the page of each has its own history
    **{a: Action() for a in (
        "pos.held_cancelled", "pos.quotation.created", "pos.quotation.cancelled", "pos.approved", "pos.line_voided", "pos.cart_voided",
        "pos.card_refused", "payments.deposit_paid", "cash.session.opened", "cash.session.closed", "cash.opening.approved", "cash.variance.approved",
        "cash.transfer.recorded", "cash.transfer.approved", "cash.transfer.confirmed", "cash.transfer.cancelled", "booking.created",
        "booking.rescheduled", "booking.arrived", "booking.in_service", "booking.completed", "booking.invoiced", "booking.cancelled",
        "booking.no_show", "inventory.product_created", "inventory.product_changed", "inventory.variants_created", "inventory.barcode_added",
        "inventory.barcode_removed", "inventory.bulk_prices", "inventory.price_list_saved", "inventory.price_list_deleted", "catalog.price.set",
        "inventory.adjusted", "inventory.written_down", "inventory.written_back", "inventory.relocated", "inventory.transfer_requested",
        "inventory.transfer_approved", "inventory.transfer_sent", "inventory.transfer_received", "inventory.transfer_settled",
        "inventory.transfer_cancelled", "inventory.count_started", "inventory.count_submitted", "inventory.count_recount",
        "inventory.count_approved", "inventory.count_cancelled", "inventory.batch_assigned", "inventory.batch_status", "inventory.serials_assigned",
        "inventory.buy_back_cancelled", "inventory.warranty_opened", "inventory.warranty_updated", "inventory.task_added", "inventory.task_done",
        "inventory.task_cancelled", "inventory.warehouse_added", "inventory.warehouse_changed", "inventory.purchase_requested",
        "inventory.purchase_request_approved", "inventory.purchase_request_rejected", "inventory.purchase_request_cancelled",
        "inventory.rfq_created", "inventory.rfq_answered", "inventory.rfq_awarded", "inventory.rfq_cancelled", "inventory.order_created",
        "inventory.order_edited", "inventory.order_submitted", "inventory.order_approved", "inventory.order_sent_back", "inventory.order_closed",
        "inventory.order_cancelled", "inventory.goods_received", "inventory.purchase", "inventory.goods_sent_back", "inventory.debit_note_used",
        "inventory.supplier_refund", "inventory.landed_cost", "inventory.bill_difference", "inventory.invoice_created", "inventory.invoice_edited",
        "inventory.invoice_sent", "inventory.invoice_sent_back", "inventory.invoice_counted", "inventory.invoice_receipt_taken",
        "inventory.invoice_approved", "inventory.invoice_claim_dropped", "inventory.invoice_replacement", "inventory.invoice_paid",
        "inventory.invoice_cancelled", "inventory.supplier_changed", "customer.registered", "customer.login", "customer.updated_by_self",
        "customer.deleted_by_self", "customer.credit_terms", "customer.merged", "loyalty.points_adjusted", "loyalty.manual_earn",
        "loyalty.manual_redeem", "loyalty.manual_adjust", "promotion.saved", "promotion.deleted", "promotion.codes_made", "loyalty.earn_rules_saved",
        "social.post", "social.post_cancelled", "staff.pay_changed", "staff.login", "staff.commission_paid", "staff.commission_cancelled",
        "staff.commission_recovered", "staff.tips_paid", "users.invited", "users.invite_link", "users.joined", "users.changed", "roles.created",
        "roles.changed", "roles.deleted", "auth.login", "auth.pin_set", "auth.pin_failed", "pos.card_print", "pos.card_renew", "pos.card_stop",
        "pos.card_start", "journal.posted", "journal.reversed", "expense.recorded", "expense.cancelled", "asset.added", "asset.cancelled",
        "settlement.cancelled", "finance.method_settled", "finance.method_settlement_cancelled", "period.closed", "period.reopened",
        "fiscal_year.closed", "fiscal_year.reopened", "report.frozen", "accounting.account_added", "accounting.accounts_added",
        "accounting.account_changed", "accounting.accounts_renumbered", "accounting.role_changed", "accounting.estimate_answered",
        "accounting.policies_approved", "accounting.policy_chosen", "accounting.policy_withdrawn", "accounting.stock_method_chosen",
        "accounting.xbrl_mapping", "tax.registered", "tax.rate_added", "tax.rate_removed", "tax.filed", "tax.filing_cancelled", "tax.paid",
        "org.salon_settings", "org.till_settings", "branch.features", "inventory.buying_settings", "pos.register_added", "pos.register_changed",
        "pos.device_registered", "pos.display_added", "pos.display_removed", "pos.hardware_added", "pos.hardware_changed", "pos.hardware_removed",
        "pos.payment_method_added", "pos.payment_method_changed", "payments.provider_chosen", "payments.keys_entered", "payments.deposit_policy",
        "payments.kyc_uploaded", "payments.kyc_opened_by_officer", "payments.kyc_submitted", "whatsapp.auto_settings", "whatsapp.connect_requested",
        "whatsapp.disconnected", "social.connect", "social.connected", "social.disconnect", "social.started", "social.stopped", "social.resumed",
        "import.uploaded", "import.done", "import.customers", "import.services", "data.exported", "report.exported", "tenant.onboarded",
        "tenant.went_live", "tenant.activity", "tenant.feature", "tenant.feature_granted", "tenant.feature_grant_ended", "tenant.limits",
        "support.shot_sent", "support.shot_opened", "support.shot_deleted",)},
    # not in the log: read from the record itself
    "record.discount_approved": Action({"discount": MONEY}),
}


@dataclass(frozen=True)
class Kind:
    permissions: tuple[str, ...]                 # all of them, as the record's own screen asks
    get: Callable                                # (request, pk) -> the record, or 404/403 exactly like its own screen
    related: Callable                            # record -> {object_type: ids} whose rows belong to its history
    missing: Callable                            # (record, actions already found per object) -> rows the log does not have


# ---------- the kinds of record ----------
def _invoice(request, pk):
    from django.shortcuts import get_object_or_404

    from apps.pos.models import Invoice
    from apps.tenancy.api.base import branch_for
    inv = get_object_or_404(Invoice.objects.select_related("issued_by", "discount_approved_by"), pk=pk)
    branch_for(request, inv.branch_id)
    return inv


def _invoice_related(inv) -> dict[str, list]:
    from apps.payments.models import OnlinePayment, OnlineRefund
    from apps.pos.models import (
        BadDebt,
        CreditNote,
        GiftCard,
        InstallmentPlan,
        LateCash,
        OfflineSale,
    )
    def ids(q):
        return list(q.values_list("id", flat=True))
    return {
        "Invoice": [inv.id],
        "CreditNote": ids(CreditNote.objects.filter(invoice=inv)),
        "BadDebt": ids(BadDebt.objects.filter(invoice=inv)),
        "InstallmentPlan": ids(InstallmentPlan.objects.filter(invoice=inv)),
        "OfflineSale": ids(OfflineSale.objects.filter(invoice=inv)),
        "LateCash": ids(LateCash.objects.filter(sale__invoice=inv)),
        "OnlinePayment": ids(OnlinePayment.objects.filter(invoice=inv)),
        "OnlineRefund": ids(OnlineRefund.objects.filter(online_payment__invoice=inv)),
        "GiftCard": ids(GiftCard.objects.filter(sold_on_line__invoice=inv)),
    }


def _invoice_missing(inv, found) -> list[dict]:
    """What the invoice and its returns say themselves, for the steps the log has no row of."""
    out = []
    if ("Invoice", str(inv.id), "pos.invoice.issued") not in found:
        out.append(_from_record("pos.invoice.issued", inv.issued_at, inv.issued_by, {"total": inv.total, "credit": inv.is_credit}))
    if inv.discount_approved_by_id and inv.discount_approved_by_id != inv.issued_by_id:
        out.append(_from_record("record.discount_approved", inv.issued_at, inv.discount_approved_by, {"discount": inv.discount_total}))
    for cn in inv.credit_notes.select_related("issued_by"):
        if ("CreditNote", str(cn.id), "pos.credit_note.issued") not in found:
            out.append(_from_record("pos.credit_note.issued", cn.issued_at, cn.issued_by, {"total": cn.total}, cn.reason))
    return out


KINDS: dict[str, Kind] = {
    "invoice": Kind(("pos.invoices.view",), _invoice, _invoice_related, _invoice_missing),
}


# ---------- rows ----------
def name_of(user) -> str:
    return user.full_name or user.email.split("@")[0]


def _who(user, as_support=False) -> dict:
    """Someone of the platform is named as the platform, never as one of the company's people."""
    if user is None:
        return {"kind": "auto", "name": ""}
    if as_support:
        return {"kind": "support", "name": ""}
    return {"kind": "person", "name": name_of(user)}


def _is_zero(value) -> bool:
    try:
        return Decimal(str(value)) == 0
    except InvalidOperation:
        return True          # not an amount: nothing to show as one


def _details(action, data, names) -> list[dict]:
    out = []
    for key, kind in ACTIONS[action].shown.items():
        value = data.get(key)
        if value in (None, "", False) or (kind == MONEY and _is_zero(value)):
            continue
        if kind == USER:
            value = names.get(value)
            if not value:
                continue
        out.append({"field": key, "type": kind, "value": "true" if kind == FLAG else str(value)})
    return out


def _from_record(action, at, user, data, reason="") -> dict:
    """`who` is still the user here: of_record puts the name, or the platform, in its place."""
    return {"id": None, "at": at, "action": action, "who": user, "details": _details(action, data, {}), "reason": reason, "from_record": True}


def _names(tenant_id, rows) -> dict[int, str]:
    """Names of the people mentioned inside `data`; only members of this company."""
    from apps.identity.models import User
    ids = {r.data.get(k) for r in rows if r.action in ACTIONS for k, kind in ACTIONS[r.action].shown.items() if kind == USER} - {None}
    return {u.id: name_of(u) for u in User.objects.filter(id__in=ids, memberships__tenant_id=tenant_id)} if ids else {}


def _platform_people(tenant_id, users) -> set[int]:
    """Platform staff who acted without being members here: neither a platform screen nor the record itself marks them."""
    from apps.identity.models import User
    ids = {u.id for u in users if u is not None and (u.is_platform_staff or u.is_platform_accountant)}
    return ids - set(User.objects.filter(id__in=ids, memberships__tenant_id=tenant_id).values_list("id", flat=True)) if ids else set()


def say(tenant_id, rows) -> list[dict]:
    """Rows of the log as they may be shown."""
    names, platform = _names(tenant_id, rows), _platform_people(tenant_id, [r.actor for r in rows])
    out = []
    for r in rows:
        known = r.action in ACTIONS
        out.append({"id": r.id, "at": r.created_at, "action": r.action if known else "other",
                    "who": _who(r.actor, r.acting_as_support or r.actor_id in platform),
                    "details": _details(r.action, r.data, names) if known else [],
                    "reason": r.reason if known and ACTIONS[r.action].reason else "", "from_record": False})
    return out


def of_record(tenant_id, kind: str, record) -> dict:
    """Newest first. The caller has already checked that this person may open the record."""
    k = KINDS[kind]
    belongs = Q()
    for object_type, ids in k.related(record).items():
        if ids:
            belongs |= Q(object_type=object_type, object_id__in=[str(i) for i in ids])
    rows = list(AuditLog.objects.filter(belongs, tenant_id=tenant_id).exclude(action__startswith="platform.")
                .select_related("actor").order_by("-id")[:LIMIT + 1])
    more, rows = len(rows) > LIMIT, rows[:LIMIT]
    out = say(tenant_id, rows)
    if not more:       # with older rows left out, a step that is not here may still be in the log
        own = k.missing(record, {(r.object_type, r.object_id, r.action) for r in rows})
        platform = _platform_people(tenant_id, [x["who"] for x in own])
        out += [{**x, "who": _who(x["who"], x["who"].id in platform)} for x in own]
    out.sort(key=lambda x: (x["at"], x["id"] or 0), reverse=True)
    return {"rows": out, "more": more}
