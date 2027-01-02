"""The company's whole log, newest first, for the "Activity" page.

Each action belongs to an area, with the permission of the screen it is done on: whoever may not open that screen does not see
the row. What a row says is decided in history.ACTIONS, as for one record. AuditLog knows no branch: it comes from the record
(RECORDS), and a row whose branch is unknown is not shown to someone limited to some branches.
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from django.apps import apps
from django.db.models import Q
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.audit.services import history

SIZE = 50
CHUNK, CHUNKS = 200, 10      # rows read at once, and how many times for one page: with a filter on the branch few of them may fit


@dataclass(frozen=True)
class Group:
    permissions: tuple[str, ...]       # any one of them, as the screen itself asks
    actions: tuple[str, ...]


AREAS: dict[str, tuple[Group, ...]] = {
    "sales": (
        Group(("pos.invoices.view",), (
            "pos.invoice.issued", "pos.invoice.collected", "pos.age_checked", "pos.exchange", "pos.card_approved", "pos.credit_note.issued",
            "pos.credit_note.refunded", "pos.bad_debt.written_off", "pos.bad_debt.put_back", "pos.bad_debt.cancelled", "pos.installments_created",
            "pos.installments_cancelled", "pos.offline_sale", "pos.offline_sale_retried", "pos.offline_sale_reviewed", "cash.late_sale.pending",
            "cash.late_sale.matched", "cash.late_sale.approved", "payments.link_created", "payments.paid", "payments.needs_review",
            "payments.refund_requested", "payments.refund_decided", "payments.refunded", "payments.refunded_twice", "gift_card.sold",
            "gift_card.code_read", "gift_card.blocked", "gift_card.reopened", "gift_card.extended", "gift_card.replaced", "pos.held_cancelled",
            "pos.quotation.created", "pos.quotation.cancelled", "pos.approved", "pos.line_voided", "pos.cart_voided", "pos.card_refused",
            "payments.deposit_paid",)),
    ),
    "cash": (
        Group(("cash.session.open", "cash.variance.approve", "accounting.journal.post"), (
            "cash.session.opened", "cash.session.closed", "cash.opening.approved", "cash.variance.approved",)),
        Group(("cash.session.open", "cash.variance.approve", "accounting.journal.post", "accounting.view"), (
            "cash.transfer.recorded", "cash.transfer.approved", "cash.transfer.confirmed", "cash.transfer.cancelled",)),
    ),
    "bookings": (
        Group(("booking.view",), (
            "booking.created", "booking.rescheduled", "booking.arrived", "booking.in_service", "booking.completed", "booking.invoiced",
            "booking.cancelled", "booking.no_show",)),
    ),
    "products": (
        Group(("inventory.view",), (
            "inventory.product_created", "inventory.product_changed", "inventory.variants_created", "inventory.barcode_added",
            "inventory.barcode_removed", "inventory.bulk_prices", "inventory.price_list_saved", "inventory.price_list_deleted",)),
        Group(("catalog.view",), (
            "catalog.price.set",)),
    ),
    "stock": (
        Group(("inventory.view",), (
            "inventory.adjusted", "inventory.written_down", "inventory.written_back", "inventory.relocated", "inventory.transfer_requested",
            "inventory.transfer_approved", "inventory.transfer_sent", "inventory.transfer_received", "inventory.transfer_settled",
            "inventory.transfer_cancelled", "inventory.batch_assigned", "inventory.batch_status", "inventory.serials_assigned",
            "inventory.buy_back_cancelled", "inventory.warranty_opened", "inventory.warranty_updated", "inventory.task_added", "inventory.task_done",
            "inventory.task_cancelled", "inventory.warehouse_added", "inventory.warehouse_changed",)),
        Group(("inventory.count",), (
            "inventory.count_started", "inventory.count_submitted", "inventory.count_recount", "inventory.count_approved",
            "inventory.count_cancelled",)),
    ),
    "buying": (
        Group(("inventory.view",), (
            "inventory.purchase_requested", "inventory.purchase_request_approved", "inventory.purchase_request_rejected",
            "inventory.purchase_request_cancelled", "inventory.supplier_changed",)),
        Group(("inventory.order", "inventory.order.approve", "inventory.purchase", "report.view.cost_profit"), (
            "inventory.rfq_created", "inventory.rfq_answered", "inventory.rfq_awarded", "inventory.rfq_cancelled", "inventory.order_created",
            "inventory.order_edited", "inventory.order_submitted", "inventory.order_approved", "inventory.order_sent_back", "inventory.order_closed",
            "inventory.order_cancelled", "inventory.goods_received", "inventory.purchase", "inventory.goods_sent_back", "inventory.debit_note_used",
            "inventory.supplier_refund", "inventory.landed_cost", "inventory.bill_difference",)),
        Group(("inventory.purchase", "inventory.bill.approve", "report.view.cost_profit"), (
            "inventory.invoice_created", "inventory.invoice_edited", "inventory.invoice_sent", "inventory.invoice_sent_back",
            "inventory.invoice_counted", "inventory.invoice_receipt_taken", "inventory.invoice_approved", "inventory.invoice_claim_dropped",
            "inventory.invoice_replacement", "inventory.invoice_paid", "inventory.invoice_cancelled",)),
    ),
    "customers": (
        Group(("customers.view",), (
            "customer.registered", "customer.login", "customer.updated_by_self", "customer.deleted_by_self", "customer.credit_terms",
            "customer.merged", "loyalty.points_adjusted",)),
        Group(("loyalty.view",), (
            "loyalty.manual_earn", "loyalty.manual_redeem", "loyalty.manual_adjust",)),
    ),
    "offers": (
        Group(("catalog.view",), (
            "promotion.saved", "promotion.deleted", "promotion.codes_made", "loyalty.earn_rules_saved",)),
        Group(("marketing.manage",), (
            "social.post", "social.post_cancelled",)),
    ),
    "staff": (
        Group(("staff.manage", "accounting.view"), (
            "staff.pay_changed",)),
        Group(("users.manage",), (
            "staff.login",)),
        Group(("commission.view.all",), (
            "staff.commission_paid", "staff.commission_cancelled", "staff.commission_recovered", "staff.tips_paid",)),
    ),
    "users": (
        Group(("users.manage",), (
            "users.invited", "users.invite_link", "users.joined", "users.changed", "roles.created", "roles.changed", "roles.deleted", "auth.login",
            "auth.pin_set", "auth.pin_failed",)),
        Group(("org.manage",), (
            "pos.card_print", "pos.card_renew", "pos.card_stop", "pos.card_start",)),
    ),
    "books": (
        Group(("accounting.view",), (
            "journal.posted", "journal.reversed", "expense.recorded", "expense.cancelled", "asset.added", "asset.cancelled", "settlement.cancelled",
            "finance.method_settled", "finance.method_settlement_cancelled", "period.closed", "period.reopened", "fiscal_year.closed",
            "fiscal_year.reopened", "report.frozen", "accounting.account_added", "accounting.accounts_added", "accounting.account_changed",
            "accounting.accounts_renumbered", "accounting.role_changed", "accounting.estimate_answered", "accounting.policies_approved",
            "accounting.policy_chosen", "accounting.policy_withdrawn", "accounting.stock_method_chosen", "accounting.xbrl_mapping", "tax.registered",
            "tax.rate_added", "tax.rate_removed", "tax.filed", "tax.filing_cancelled", "tax.paid",)),
    ),
    "settings": (
        Group(("org.manage",), (
            "org.salon_settings", "org.till_settings", "branch.features", "inventory.buying_settings", "pos.register_added", "pos.register_changed",
            "pos.device_registered", "pos.display_added", "pos.display_removed", "pos.hardware_added", "pos.hardware_changed",
            "pos.hardware_removed", "pos.payment_method_added", "pos.payment_method_changed", "payments.provider_chosen", "payments.keys_entered",
            "payments.deposit_policy", "payments.kyc_uploaded", "payments.kyc_opened_by_officer", "payments.kyc_submitted", "whatsapp.auto_settings",
            "whatsapp.connect_requested", "whatsapp.disconnected", "social.connect", "social.connected", "social.disconnect", "social.started",
            "social.stopped", "social.resumed", "import.uploaded", "import.done", "import.customers", "import.services", "data.exported",
            "report.exported", "tenant.onboarded", "tenant.went_live", "tenant.activity", "tenant.feature", "tenant.feature_granted",
            "tenant.feature_grant_ended", "tenant.limits", "support.shot_sent", "support.shot_opened", "support.shot_deleted",)),
    ),
}
OTHER = "other"        # what no area names yet, in general words: for whoever runs the company


@dataclass(frozen=True)
class Record:
    model: str
    branches: tuple[str, ...] = ()     # where its branch is; of two branches, either one is enough, as on the transfers' screens
    label: str = ""                    # how people call it: a number or a name, never a customer's


RECORDS: dict[str, Record] = {
    "Invoice": Record("pos.Invoice", ("branch_id",), "number"),
    "CreditNote": Record("pos.CreditNote", ("invoice__branch_id",), "number"),
    "BadDebt": Record("pos.BadDebt", ("invoice__branch_id",), "invoice__number"),
    "InstallmentPlan": Record("pos.InstallmentPlan", ("invoice__branch_id",), "invoice__number"),
    "OfflineSale": Record("pos.OfflineSale", ("device__branch_id",), "invoice__number"),
    "LateCash": Record("pos.LateCash", ("session__branch_id",), "sale__invoice__number"),
    "GiftCard": Record("pos.GiftCard", ("sold_on_line__invoice__branch_id",), "sold_on_line__invoice__number"),
    "HeldSale": Record("pos.HeldSale", ("branch_id",)),
    "Quotation": Record("pos.Quotation", ("branch_id",), "number"),
    "OnlinePayment": Record("payments.OnlinePayment", ("invoice__branch_id", "appointment__branch_id"), "invoice__number"),
    "OnlineRefund": Record("payments.OnlineRefund", ("online_payment__invoice__branch_id", "online_payment__appointment__branch_id"), "online_payment__invoice__number"),
    "CashSession": Record("pos.CashSession", ("branch_id",)),
    "CashTransfer": Record("accounting.CashTransfer", ("from_branch_id", "to_branch_id")),
    "Appointment": Record("booking.Appointment", ("branch_id",)),
    "Product": Record("inventory.Product", label="name_ar"),
    "PriceList": Record("inventory.PriceList", ("branch_id",), "name"),
    "ServicePrice": Record("catalog.ServicePrice", ("branch_id",), "service__name_ar"),
    "StockMove": Record("inventory.StockMove", ("branch_id",), "product__name_ar"),
    "StockLevel": Record("inventory.StockLevel", ("branch_id",), "product__name_ar"),
    "StockTransfer": Record("inventory.StockTransfer", ("from_branch_id", "to_branch_id"), "number"),
    "StockCount": Record("inventory.StockCount", ("branch_id",), "number"),
    "StockTask": Record("inventory.StockTask", ("branch_id",), "title"),
    "Batch": Record("inventory.Batch", label="number"),
    "WarrantyClaim": Record("inventory.WarrantyClaim", ("branch_id",), "number"),
    "Warehouse": Record("inventory.Warehouse", ("branch_id",), "name"),
    "PurchaseRequest": Record("inventory.PurchaseRequest", ("branch_id",), "number"),
    "Rfq": Record("inventory.Rfq", ("branch_id",), "number"),
    "PurchaseOrder": Record("inventory.PurchaseOrder", ("branch_id",), "number"),
    "GoodsReceipt": Record("inventory.GoodsReceipt", ("branch_id",), "number"),
    "PurchaseInvoice": Record("inventory.PurchaseInvoice", ("branch_id",), "number"),
    "SupplierBill": Record("inventory.SupplierBill", ("branch_id",), "supplier_ref"),
    "SupplierReturn": Record("inventory.SupplierReturn", ("receipt__branch_id",), "number"),
    "LandedCost": Record("inventory.LandedCost", ("bill__branch_id",), "number"),
    "Supplier": Record("inventory.Supplier", label="name"),
    "Promotion": Record("loyalty.Promotion", label="name_ar"),
    "StaffMember": Record("staff.StaffMember", label="full_name_ar"),
    "CommissionEntry": Record("staff.CommissionEntry", ("invoice_line__invoice__branch_id",), "staff__full_name_ar"),
    "TipPayout": Record("staff.TipPayout", ("branch_id",), "staff__full_name_ar"),
    "Membership": Record("tenancy.Membership", label="user__full_name"),
    "Role": Record("tenancy.Role", label="name_ar"),
    "JournalEntry": Record("accounting.JournalEntry", ("branch_id",), "number"),
    "Expense": Record("accounting.Expense", ("branch_id",)),
    "FixedAsset": Record("accounting.FixedAsset", ("branch_id",), "name"),
    "FiscalYear": Record("accounting.FiscalYear", label="name"),
    "Account": Record("accounting.Account", label="name_ar"),
    "Branch": Record("tenancy.Branch", ("id",)),
    "Register": Record("pos.Register", ("branch_id",), "name"),
    "PosDevice": Record("pos.PosDevice", ("branch_id",), "name"),
    "PosDisplay": Record("pos.PosDisplay", ("branch_id",), "name"),
    "HardwareDevice": Record("pos.HardwareDevice", ("branch_id",), "name"),
    "PaymentMethod": Record("pos.PaymentMethod", label="name_ar"),
}


# ---------- what this person may see ----------
def _may(membership, group) -> bool:
    return any(membership.has_perm(p) for p in group.permissions)


def areas_of(membership) -> list[str]:
    out = [k for k, groups in AREAS.items() if any(_may(membership, g) for g in groups)]
    return out + [OTHER] if _sees_other(membership) else out


def _sees_other(membership) -> bool:
    return membership.has_perm("org.manage") and membership.branch_ids() is None


def _allowed(membership, area) -> Q:
    """The rows of one area, or of all those this person may see."""
    places = membership.place_ids() is not None        # kept to some stores: the log does not say which one a row is about
    actions = [a for k, groups in AREAS.items() if area in ("", k) and not (places and k == "stock")
               for g in groups if _may(membership, g) for a in g.actions]
    rows = Q(action__in=actions)
    if area in ("", OTHER) and _sees_other(membership):
        rows |= ~Q(action__in=[a for groups in AREAS.values() for g in groups for a in g.actions])
    return rows


def people(tenant_id, membership) -> list[dict]:
    """Whom the log can be narrowed to: the company's people, and for someone limited to some branches those who work in them."""
    from apps.tenancy.models import Membership
    qs, mine = Membership.objects.filter(tenant_id=tenant_id).select_related("user"), membership.branch_ids()
    if mine is not None:
        qs = qs.filter(Q(all_branches=True) | Q(membershipbranch__branch_id__in=mine)).distinct()
    return sorted(({"id": m.user_id, "name": history.name_of(m.user)} for m in qs), key=lambda x: x["name"])


# ---------- the rows ----------
def _places(tenant_id, rows) -> dict[tuple[str, str], tuple[set[int], str]]:
    """(object_type, object_id) -> its branches and what it is called."""
    ids = defaultdict(set)
    for r in rows:
        if r.object_type in RECORDS and r.object_id.isdigit():
            ids[r.object_type].add(int(r.object_id))
    out = {}
    for kind, pks in ids.items():
        rec = RECORDS[kind]
        fields = [*rec.branches, *([rec.label] if rec.label else [])]
        for pk, *got in apps.get_model(rec.model).objects.filter(tenant_id=tenant_id, pk__in=pks).values_list("pk", *fields):
            n = len(rec.branches)
            out[kind, str(pk)] = ({b for b in got[:n] if b is not None}, (got[n] or "") if rec.label else "")
    return out


def _place(places, row) -> tuple[set[int], str]:
    if not row.object_type and isinstance(row.data.get("branch"), int):        # about no record, like a manager's approval of a cart
        return {row.data["branch"]}, ""
    return places.get((row.object_type, row.object_id), (set(), ""))


def page(tenant_id, membership, *, area="", who=None, start=None, end=None, branch=None, before=None) -> dict:
    """`who`: a user's id, or "support". `branch`: already checked. `next`: where the following page starts, None at the end."""
    from apps.identity.models import User
    from apps.tenancy.models import Membership
    qs = (AuditLog.objects.filter(_allowed(membership, area), tenant_id=tenant_id).exclude(action__startswith="platform.")
          .exclude(Q(action="journal.posted") & ~Q(data__source__0=""))         # the entry of each invoice: the invoice is here already
          .select_related("actor").order_by("-id"))
    if who == "support":
        team = User.objects.filter(Q(is_platform_staff=True) | Q(is_platform_accountant=True)).exclude(
            id__in=Membership.objects.filter(tenant_id=tenant_id).values("user_id"))
        qs = qs.filter(Q(acting_as_support=True) | Q(actor_id__in=team.values("id")))
    elif who is not None:
        qs = qs.filter(actor_id=who, acting_as_support=False)
    if start:          # days of the calendar in Kuwait, as the rows show them
        qs = qs.filter(created_at__gte=timezone.make_aware(datetime.combine(start, time.min)))
    if end:
        qs = qs.filter(created_at__lt=timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min)))
    mine = {branch} if branch is not None else membership.branch_ids()
    kept, places, ended = [], {}, False
    for _ in range(CHUNKS):
        rows = list(qs.filter(id__lt=before)[:CHUNK] if before else qs[:CHUNK])
        ended = len(rows) < CHUNK
        places.update(_places(tenant_id, rows))
        for n, r in enumerate(rows):
            before = r.id
            branches = _place(places, r)[0]
            if mine is None or branches & mine:
                kept.append(r)
                if len(kept) == SIZE:
                    ended = ended and n == len(rows) - 1
                    break
        if ended or len(kept) == SIZE:
            break
    out = history.say(tenant_id, kept)
    for r, x in zip(kept, out, strict=True):
        branches, label = _place(places, r)
        x["record"], x["branches"] = label, sorted(branches if mine is None else branches & mine)
    return {"rows": out, "next": None if ended else before}
