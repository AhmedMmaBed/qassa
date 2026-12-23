"""Read-only views of the ledger for retail: one account's movements, where the cash came from, stock value against the books."""
from decimal import Decimal

from django.db.models import F, OuterRef, Q, Subquery, Sum

from apps.accounting.models import DEBIT_NORMAL, Account, AccountRoleMapping, JournalEntry, JournalLine
from apps.accounting.services.finance import balance_of
from apps.accounting.services.posting import resolve_role
from apps.core.money import money

ZERO = Decimal("0.000")
CASH = ("CASH_DRAWER", "BANK")
# cash flow heading → roles; an account without one of these falls back to its type
HEADINGS = {
    "customers": ["AR_CUSTOMERS", "KNET_CLEARING", "GATEWAY_CLEARING", "OTHER_PAYMENTS_CLEARING", "PSP_PAYABLE", "CUSTOMER_DEPOSITS", "CUSTOMER_WALLET", "GIFT_CARDS",
                  "CONTRACT_LIABILITY_PACKAGES"],
    "suppliers": ["AP_SUPPLIERS", "GRNI", "INVENTORY_RETAIL", "INVENTORY_SUPPLIES"],
    "staff": ["TIPS_PAYABLE", "COMMISSIONS_PAYABLE", "SALARIES_PAYABLE", "SALARIES", "COMMISSION_EXPENSE", "STAFF_ADVANCES"],
    "tax": ["TAX_INPUT", "TAX_OUTPUT", "TAX_PAYABLE"],
    "expenses": ["ACCRUED_EXPENSES", "PREPAID_EXPENSES", "DEPOSITS_PAID"],
    "assets": ["FIXED_ASSETS", "ACCUMULATED_DEPRECIATION"],
}
BY_TYPE = {"revenue": "customers", "expense": "expenses", "equity": "owners", "liability": "owners", "asset": "other"}
SECTION = {"assets": "investing", "owners": "financing"}


def _lines(entity, branch_id=None):
    q = JournalLine.objects.filter(entry__legal_entity=entity, entry__status=JournalEntry.Status.POSTED)
    return q.filter(branch_id=branch_id) if branch_id else q


def _net(q) -> Decimal:
    a = q.aggregate(d=Sum("debit"), c=Sum("credit"))
    return (a["d"] or ZERO) - (a["c"] or ZERO)


def before(line) -> Q:
    """The lines above this one in account_ledger's order."""
    return (Q(entry__entry_date__lt=line.entry.entry_date) | Q(entry__entry_date=line.entry.entry_date, entry_id__lt=line.entry_id)
            | Q(entry_id=line.entry_id, line_no__lt=line.line_no))


def account_ledger(entity, account, d_from, d_to, branch_id=None):
    """(opening, rows as a queryset, closing), signed to the account's normal side."""
    sign = 1 if account.type in DEBIT_NORMAL else -1
    q = _lines(entity, branch_id).filter(account=account)
    opening = _net(q.filter(entry__entry_date__lt=d_from))
    rows = q.filter(entry__entry_date__gte=d_from, entry__entry_date__lte=d_to).select_related("entry", "branch").order_by("entry__entry_date", "entry_id", "line_no")
    return sign * opening, rows, sign * (opening + _net(rows.order_by())), sign


def cash_flow(entity, d_from, d_to, branch_id=None) -> dict:
    """Direct method: every entry that touches the drawer or the bank, by what stands against it. KNET and gateway money counts when it reaches the bank."""
    roles = {}
    for role, acc in AccountRoleMapping.objects.filter(legal_entity=entity).values_list("role", "account_id"):
        roles.setdefault(acc, role)
    heading = {role: h for h, rs in HEADINGS.items() for role in rs}
    cash = [resolve_role(entity.id, r).id for r in CASH]
    q = _lines(entity, branch_id)
    period = q.filter(entry__entry_date__gte=d_from, entry__entry_date__lte=d_to)
    touched = period.filter(account_id__in=cash).values("entry_id")
    accounts = {a.id: a for a in Account.objects.filter(legal_entity=entity)}
    groups = {}
    for r in period.filter(entry_id__in=touched).exclude(account_id__in=cash).order_by("account__code").values("account_id", "account__code").annotate(c=Sum("credit"), d=Sum("debit")):
        a, v = accounts[r["account_id"]], r["c"] - r["d"]
        h = heading.get(roles.get(a.id)) or BY_TYPE[a.type]
        g = groups.setdefault(h, {"key": h, "section": SECTION.get(h, "operating"), "amount": ZERO, "accounts": []})
        if v:
            g["amount"] += v
            g["accounts"].append({"account_id": a.id, "code": a.code, "name_ar": a.name_ar, "name_en": a.name_en, "amount": str(v)})
    opening, closing = _net(q.filter(account_id__in=cash, entry__entry_date__lt=d_from)), _net(q.filter(account_id__in=cash, entry__entry_date__lte=d_to))
    net = sum((g["amount"] for g in groups.values()), ZERO)
    order = [*HEADINGS, "other", "owners"]
    return {"from": d_from.isoformat(), "to": d_to.isoformat(), "opening": str(opening), "closing": str(closing), "net": str(net),
            "balanced": opening + net == closing,       # a manual entry with its two sides in different branches shows here
            "groups": [{**g, "amount": str(g["amount"])} for g in sorted(groups.values(), key=lambda g: order.index(g["key"])) if g["accounts"]]}


def cost_check(entity, branch_ids=None, limit=200) -> dict:
    """Stock at cost against the ledger, and products whose cost looks wrong."""
    from apps.inventory.models import GoodsReceiptLine, StockLevel
    last = (GoodsReceiptLine.objects.filter(product_id=OuterRef("product_id"), receipt__branch__legal_entity=entity, qty__gt=0).order_by("-id")
            .annotate(c=F("line_total") / F("qty")).values("c")[:1])
    levels = StockLevel.objects.filter(branch__legal_entity=entity, qty__gt=0)
    if branch_ids is not None:
        levels = levels.filter(branch_id__in=branch_ids)
    value, found = ZERO, []
    for x in levels.select_related("product", "branch", "warehouse").annotate(last_cost=Subquery(last)).order_by("product__name_ar", "id"):
        p, cost = x.product, x.avg_cost
        value += x.qty * cost
        why = []
        if cost == 0:
            why.append("no_cost")
        if p.kind == "retail" and p.sale_price is not None and p.sale_price > 0 and cost > p.sale_price:
            why.append("above_price")
        if x.last_cost and cost and abs(cost - x.last_cost) * 100 > 30 * x.last_cost:
            why.append("far_from_last")
        if why:
            found.append({"product_id": p.id, "sku": p.sku, "name_ar": p.name_ar, "name_en": p.name_en, "branch_ar": x.branch.name_ar, "branch_en": x.branch.name_en,
                          "warehouse": x.warehouse.name_ar if x.warehouse else "", "qty": str(x.qty), "cost": str(money(cost)), "last_cost": str(money(x.last_cost)) if x.last_cost else None,
                          "price": str(p.sale_price) if p.sale_price is not None else None, "reasons": why})
    out = {"value": str(money(value)), "found": len(found), "rows": found[:limit]}
    if branch_ids is None:
        books = sum((balance_of(entity.id, resolve_role(entity.id, r)) for r in ("INVENTORY_RETAIL", "INVENTORY_SUPPLIES")), ZERO)
        out |= {"ledger": str(books), "difference": str(books - money(value))}
    return out
