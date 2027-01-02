"""Read-only views of the ledger for retail: one account's movements, where the cash came from, stock value against the books."""
from decimal import Decimal

from django.db import connection
from django.db.models import F, Q, Sum

from apps.accounting.models import DEBIT_NORMAL, Account, JournalEntry, JournalLine
from apps.accounting.services import tree
from apps.accounting.services.finance import balance_of
from apps.accounting.services.posting import resolve_role
from apps.core.money import money

ZERO = Decimal("0.000")
CASH = ("CASH_DRAWER", "BANK")
# cash flow heading → roles; an account without one of these falls back to its type
HEADINGS = {
    "customers": ["AR_CUSTOMERS", "KNET_CLEARING", "GATEWAY_CLEARING", "OTHER_PAYMENTS_CLEARING", "PSP_PAYABLE", "CUSTOMER_DEPOSITS", "CUSTOMER_WALLET", "GIFT_CARDS",
                  "CONTRACT_LIABILITY_PACKAGES", "CASH_ROUNDING"],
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
    roles = tree.roles(entity.id)
    heading = {role: h for h, rs in HEADINGS.items() for role in rs}
    cash = tree.accounts_of(entity.id, *CASH)
    q = _lines(entity, branch_id)
    period = q.filter(entry__entry_date__gte=d_from, entry__entry_date__lte=d_to)
    touched = period.filter(account_id__in=cash).values("entry_id")
    accounts = {a.id: a for a in Account.objects.filter(legal_entity=entity)}
    groups = {}
    for r in period.filter(entry_id__in=touched).exclude(account_id__in=cash).order_by("account__code").values("account_id", "account__code").annotate(c=Sum("credit"), d=Sum("debit")):
        a, v = accounts[r["account_id"]], r["c"] - r["d"]
        h = next((heading[r] for r in sorted(roles.get(a.id, ())) if r in heading), None) or BY_TYPE[a.type]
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
    """Stock at cost against the ledger, products whose cost looks wrong, and written-down goods whose selling value somebody should look at again."""
    from apps.inventory.models import StockLevel
    from apps.inventory.services.carrying import to_test_again
    levels = StockLevel.objects.filter(branch__legal_entity=entity, qty__gt=0)
    if branch_ids is not None:
        levels = levels.filter(branch_id__in=branch_ids)
    value = levels.aggregate(v=Sum("value"))["v"] or ZERO
    # one statement, because a large shop has hundreds of thousands of levels: the ORM would look the last cost up again in every condition
    with connection.cursor() as cur:
        cur.execute("""
            WITH last AS (SELECT DISTINCT ON (l.product_id) l.product_id, l.line_total / l.qty AS cost
                          FROM inventory_goodsreceiptline l JOIN inventory_goodsreceipt r ON r.id = l.receipt_id JOIN tenancy_branch b ON b.id = r.branch_id
                          WHERE l.tenant_id = %(tenant)s AND b.legal_entity_id = %(entity)s AND l.qty > 0 ORDER BY l.product_id, l.id DESC),
                 seen AS (SELECT s.id, p.name_ar, last.cost AS last_cost, s.avg_cost = 0 AS no_cost,
                                 COALESCE(p.kind = 'retail' AND p.sale_price > 0 AND s.avg_cost > p.sale_price, false) AS above_price,
                                 COALESCE(s.avg_cost > 0 AND last.cost > 0 AND abs(s.avg_cost - last.cost) * 100 > 30 * last.cost, false) AS far_from_last
                          FROM inventory_stocklevel s JOIN inventory_product p ON p.id = s.product_id JOIN tenancy_branch b ON b.id = s.branch_id LEFT JOIN last ON last.product_id = s.product_id
                          WHERE s.tenant_id = %(tenant)s AND b.legal_entity_id = %(entity)s AND s.qty > 0 AND (%(branches)s::bigint[] IS NULL OR s.branch_id = ANY(%(branches)s::bigint[])))
            SELECT id, last_cost, no_cost, above_price, far_from_last, count(*) OVER () FROM seen WHERE no_cost OR above_price OR far_from_last ORDER BY name_ar, id LIMIT %(limit)s
            """, {"tenant": entity.tenant_id, "entity": entity.id, "branches": None if branch_ids is None else list(branch_ids), "limit": limit})
        odd = cur.fetchall()
    level = StockLevel.objects.select_related("product", "branch", "warehouse").in_bulk([r[0] for r in odd])
    rows = []
    for pk, last, *flags, _ in odd:
        x = level[pk]
        rows.append({"product_id": x.product_id, "sku": x.product.sku, "name_ar": x.product.name_ar, "name_en": x.product.name_en, "branch_ar": x.branch.name_ar, "branch_en": x.branch.name_en,
                     "warehouse": x.warehouse.name if x.warehouse else "", "qty": str(x.qty), "cost": str(money(x.avg_cost)), "last_cost": str(money(last)) if last else None,
                     "price": str(x.product.sale_price) if x.product.sale_price is not None else None,
                     "reasons": [k for k, on in zip(("no_cost", "above_price", "far_from_last"), flags, strict=True) if on]})
    again = to_test_again(entity, branch_ids)
    written = [{"product_id": x.product_id, "sku": x.product.sku, "name_ar": x.product.name_ar, "name_en": x.product.name_en, "branch_ar": x.branch.name_ar, "branch_en": x.branch.name_en,
                "warehouse": x.warehouse.name if x.warehouse else "", "qty": str(x.qty), "value": str(x.value), "lost": str(money(d.lost)),
                "to": str(money(d.floor)) if d.floor is not None else None, "above": str(above)} for x, d, above in again[:limit]]
    out = {"written_down": written, "written_down_found": len(again), "value": str(money(value)), "found": odd[0][-1] if odd else 0, "rows": rows}
    if branch_ids is None:
        books = sum((balance_of(entity.id, resolve_role(entity.id, r)) for r in ("INVENTORY_RETAIL", "INVENTORY_SUPPLIES")), ZERO)
        out |= {"ledger": str(books), "difference": str(books - money(value))}
    return out
