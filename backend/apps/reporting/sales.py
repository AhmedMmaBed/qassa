"""What was sold, from issued invoices and credit notes.

net sales   = what was charged for goods and services, after discounts, less returns, without tax. A gift card sold is not a sale; it becomes
              one when it is spent. A return counts on the day it was made, against the branch, till and cashier of the original sale.
basket      = sales before returns, without tax ÷ invoices
goods cost  = the average cost each piece had when it was sold, less that of pieces that went back on the shelf"""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Case, Count, DecimalField, F, Min, Q, Sum, When
from django.db.models.functions import Coalesce, ExtractHour, TruncMonth
from django.utils import timezone

from apps.pos.models import CreditNoteLine, InvoiceLine, Payment
from apps.reporting.core import COST, FINANCE, SALES, ZERO, Col, Ctx, Pages, Table, among, change, name, percent, report, total

VIEW = "pos.invoices.view"
NUM = DecimalField(max_digits=24, decimal_places=9)
INVOICES = Col("invoices", "int", "الفواتير", "Invoices")
QTY = Col("qty", "qty", "الكمية", "Quantity")
GROSS = Col("gross", "money", "قبل الخصم", "Before discount")
DISCOUNT = Col("discount", "money", "الخصومات", "Discounts")
RETURNS = Col("returns", "money", "المرتجعات", "Returns")
TAX = Col("tax", "money", "الضريبة", "Tax")
NET = Col("net", "money", "صافي المبيعات", "Net sales")
SHARE = Col("share", "percent", "من الإجمالي", "Share")
GOODS_COST = Col("cost", "money", "تكلفة البضاعة", "Goods cost", cost=True)
# not "gross profit": that is the income statement's, which also holds costs no invoice line shows
PROFIT = Col("profit", "money", "ربح البيع", "Profit on sales", cost=True)
MARGIN = Col("margin", "percent", "هامش البيع", "Sales margin", cost=True)
BEFORE = Col("net_before", "money", "الفترة المقارنة", "Compared period")
CHANGE = Col("change", "percent", "التغيّر", "Change")
FIGURES = [INVOICES, QTY, GROSS, DISCOUNT, RETURNS, TAX, NET]

# dimension → where a sold line keeps it, and where a returned one does
BUYER = {"": "invoice__customer", "back": "invoice_line__invoice__customer"}
DIMS = {
    "day": ("invoice__business_date", "credit_note__business_date"),
    "month": (TruncMonth("invoice__business_date"), TruncMonth("credit_note__business_date")),
    "hour": (ExtractHour(Coalesce("invoice__offline_at", "invoice__issued_at")), ExtractHour("credit_note__issued_at")),
    "branch": ("invoice__branch_id", "invoice_line__invoice__branch_id"),
    "register": ("invoice__cash_session__register_id", "invoice_line__invoice__cash_session__register_id"),
    "cashier": ("invoice__issued_by_id", "invoice_line__invoice__issued_by_id"),
    "customer": tuple(Coalesce(f"{p}__merged_into_id", f"{p}_id") for p in BUYER.values()),
    "product": ("product_id", "invoice_line__product_id"),
    "category": ("product__category_id", "invoice_line__product__category_id"),
    "brand": ("product__brand_id", "invoice_line__product__brand_id"),
    "all": (None, None),
}
FIELDS = ("invoices", "qty", "gross", "discount", "returns", "tax", "net", "cost")


def lines(ctx: Ctx, goods_only=False):
    q = InvoiceLine.objects.exclude(kind="giftcard").filter(ctx.branch("invoice__branch"), ctx.goods(), invoice__business_date__gte=ctx.d_from,
                                                            invoice__business_date__lte=ctx.d_to)
    return q.filter(kind="product") if goods_only else q


def back_lines(ctx: Ctx, goods_only=False):
    q = CreditNoteLine.objects.exclude(invoice_line__kind="giftcard").filter(
        ctx.branch("invoice_line__invoice__branch"), ctx.goods("invoice_line__product"), credit_note__business_date__gte=ctx.d_from, credit_note__business_date__lte=ctx.d_to)
    return q.filter(invoice_line__kind="product") if goods_only else q


def figures(ctx: Ctx, dim: str = "all", goods_only=False) -> dict:
    """{key: figures} of one period. A session paid with a package is priced and then discounted to nothing: prepaid, not a discount."""
    out = defaultdict(lambda: dict.fromkeys(FIELDS, ZERO))
    sold_by, back_by = DIMS[dim]

    def grouped(q, by):
        q = q.order_by()
        return q.annotate(k=by if not isinstance(by, str) else F(by)).values("k") if by is not None else q
    figs = dict(n=Count("invoice", distinct=True), q=Sum(F("qty") * F("unit_factor"), output_field=NUM), t=Sum("line_total"), x=Sum("tax"),
                d=Sum("discount", filter=Q(redeemed_package__isnull=True)),
                c=Sum(Case(When(kind="product", then=F("unit_cost") * F("qty") * F("unit_factor")), default=ZERO, output_field=NUM), output_field=NUM))
    sold = grouped(lines(ctx, goods_only), sold_by)
    for r in (sold.annotate(**figs) if sold_by is not None else [sold.aggregate(**figs)]):
        t, d, x = r["t"] or ZERO, r["d"] or ZERO, r["x"] or ZERO
        out[r.get("k")].update(invoices=r["n"], qty=r["q"] or ZERO, gross=t + d, discount=d, tax=x, net=t - x, cost=r["c"] or ZERO)
    figs = dict(t=Sum("amount"), x=Sum("tax"),
                c=Sum(F("restock_qty") * F("invoice_line__unit_factor") * F("invoice_line__unit_cost"), output_field=NUM))
    back = grouped(back_lines(ctx, goods_only), back_by)
    for r in (back.annotate(**figs) if back_by is not None else [back.aggregate(**figs)]):
        row, t, x = out[r.get("k")], r["t"] or ZERO, r["x"] or ZERO
        row["returns"] += t
        row["tax"] -= x
        row["net"] -= t - x
        row["cost"] -= r["c"] or ZERO
    for row in out.values():
        row["profit"] = row["net"] - row["cost"]
        row["margin"] = percent(row["profit"], row["net"]) if row["net"] > 0 else None
    return dict(out)


def sold_figures(ctx: Ctx, goods_only=False) -> dict:
    return figures(ctx, goods_only=goods_only).get(None) or dict.fromkeys((*FIELDS, "profit"), ZERO) | {"margin": None}


def facts(all_, ctx: Ctx) -> list:
    n = all_["invoices"]
    sold = all_["net"] + all_["returns_net"]
    return [(Col("basket", "money", "متوسط الفاتورة", "Average basket"), sold / n if n else None),
            (Col("items", "qty", "القطع في الفاتورة", "Items per transaction"), (all_["qty"] / n).quantize(Decimal("0.01")) if n else None),
            (Col("discount_rate", "percent", "نسبة الخصم", "Discount rate"), percent(all_["discount"], all_["gross"])),
            (Col("return_rate", "percent", "نسبة المرتجعات", "Return rate"), percent(all_["returns"], all_["gross"] - all_["discount"]))]


def by(ctx: Ctx, compare: str, dim: str, label: list[Col], names, *, keys=None, goods_only=False, cost=False, time=False) -> Table:
    """One row per value of the dimension. names: key → the label columns' values."""
    data = figures(ctx, dim, goods_only)
    then = figures(ctx.before(compare), dim, goods_only) if compare and not time else {}
    all_ = sold_figures(ctx, goods_only)
    all_["returns_net"] = sold_net_back(ctx, goods_only)
    known = names({k for k in {**data, **then} if k is not None})
    order = keys if keys is not None else sorted({**data, **then}, key=lambda k: -(data.get(k) or {"net": ZERO})["net"])
    zero = dict.fromkeys((*FIELDS, "profit"), ZERO) | {"margin": None}
    rows = []
    for k in order:
        r = dict(data.get(k) or zero)
        r |= known.get(k) or {label[0].key: OTHER if label[0].type == "name" else OTHER[0]}
        r["share"] = percent(r["net"], all_["net"]) if all_["net"] > 0 else None
        if compare and not time:
            r["net_before"] = (then.get(k) or zero)["net"]
            r["change"] = change(r["net"], r["net_before"])
        rows.append(r | {"_key": k if isinstance(k, int) else None})
    totals = {c: all_[c] for c in (*FIELDS, "profit", "margin")}
    if compare:
        totals["net_before"] = sold_figures(ctx.before(compare), goods_only)["net"]
        totals["change"] = change(totals["net"], totals["net_before"])
    cols = [*label, *FIGURES, *([GOODS_COST, PROFIT, MARGIN] if cost else []), *([] if time else [SHARE]), *([BEFORE, CHANGE] if compare and not time else [])]
    return Table(cols, rows, totals, [*facts(all_, ctx), *([(BEFORE, totals["net_before"]), (CHANGE, totals["change"])] if compare else [])])


def sold_net_back(ctx: Ctx, goods_only=False):
    a = back_lines(ctx, goods_only).aggregate(t=Sum("amount"), x=Sum("tax"))
    return (a["t"] or ZERO) - (a["x"] or ZERO)


OTHER = ("بدون", "None")
PERIOD = ("period", "compare", "branch", "product", "category", "brand")


def names_of(model, *fields, bilingual=("name_ar", "name_en")):
    def get(keys):
        out = {}
        for r in model.objects.filter(among(keys)).values("id", *(bilingual or ()), *fields):
            out[r["id"]] = {"name": name(*(r[b] for b in bilingual))} if bilingual else {}
            out[r["id"]] |= {f.split("__")[-1]: r[f] for f in fields}
        return out
    return get


NAME = lambda ar, en: Col("name", "name", ar, en)      # noqa: E731


@report("sales_daily", SALES, "المبيعات اليومية", "Daily sales", perms=VIEW, filters=PERIOD)
def daily(ctx, compare=""):
    days = [ctx.d_from + timedelta(days=i) for i in range(ctx.length)]
    return by(ctx, compare, "day", [Col("day", "date", "اليوم", "Day")], lambda ks: {d: {"day": d} for d in days}, keys=days, time=True)


@report("sales_hourly", SALES, "المبيعات بالساعة", "Hourly sales", perms=VIEW, filters=PERIOD,
        note=("الساعة هي ساعة إصدار الفاتورة، لكل أيام الفترة مجتمعة.", "The hour each invoice was issued, all days of the period together."))
def hourly(ctx, compare=""):
    start = timezone.localtime().replace(hour=4).hour      # a shop's day starts at four
    seen = figures(ctx, "hour")
    hours = [h % 24 for h in range(start, start + 24) if h % 24 in seen]
    return by(ctx, compare, "hour", [Col("hour", "text", "الساعة", "Hour")], lambda ks: {h: {"hour": f"{h:02d}:00"} for h in hours}, keys=hours, time=True)


@report("sales_monthly", SALES, "المبيعات الشهرية", "Monthly sales", perms=VIEW, filters=PERIOD)
def monthly(ctx, compare=""):
    months, d = [], ctx.d_from.replace(day=1)
    while d <= ctx.d_to:
        months.append(d)
        d = date(d.year + d.month // 12, d.month % 12 + 1, 1)
    return by(ctx, compare, "month", [Col("month", "text", "الشهر", "Month")], lambda ks: {m: {"month": m.strftime("%Y-%m")} for m in months}, keys=months, time=True)


@report("sales_by_branch", SALES, "المبيعات بالفرع", "Sales by branch", perms=VIEW, filters=PERIOD)
def by_branch(ctx, compare=""):
    from apps.tenancy.models import Branch
    return by(ctx, compare, "branch", [NAME("الفرع", "Branch")], names_of(Branch))


@report("sales_by_register", SALES, "المبيعات بالكاشير (الجهاز)", "Sales by register", perms=VIEW, filters=PERIOD)
def by_register(ctx, compare=""):
    from apps.pos.models import Register
    def names(keys):      # noqa: E306
        return {r.id: {"till": r.name, "branch": name(r.branch.name_ar, r.branch.name_en)} for r in Register.objects.filter(id__in=keys).select_related("branch")}
    return by(ctx, compare, "register", [Col("till", "text", "الجهاز", "Register"), Col("branch", "name", "الفرع", "Branch")], names)


@report("sales_by_cashier", SALES, "المبيعات بالموظف", "Sales by cashier", perms=VIEW, filters=PERIOD,
        note=("المرتجع محسوب على من باع الفاتورة الأصلية.", "A return counts against whoever made the original sale."))
def by_cashier(ctx, compare=""):
    from apps.identity.models import User
    return by(ctx, compare, "cashier", [Col("cashier", "text", "الموظف", "Cashier")], lambda ks: {
        u.id: {"cashier": u.full_name} for u in User.objects.filter(id__in=ks)})


SKU = Col("sku", "text", "الكود", "SKU")


@report("sales_by_product", SALES, "المبيعات بالمنتج", "Sales by product", perms=VIEW, filters=PERIOD)
def by_product(ctx, compare=""):
    from apps.inventory.models import Product
    return by(ctx, compare, "product", [NAME("المنتج", "Product"), SKU], names_of(Product, "sku"))


@report("sales_by_category", SALES, "المبيعات بالقسم", "Sales by category", perms=VIEW, filters=PERIOD)
def by_category(ctx, compare=""):
    from apps.inventory.models import ProductCategory
    return by(ctx, compare, "category", [NAME("القسم", "Category")], names_of(ProductCategory))


@report("sales_by_brand", SALES, "المبيعات بالماركة", "Sales by brand", perms=VIEW, filters=PERIOD)
def by_brand(ctx, compare=""):
    from apps.inventory.models import Brand
    return by(ctx, compare, "brand", [NAME("الماركة", "Brand")], names_of(Brand))


@report("sales_by_customer", SALES, "المبيعات بالعميل", "Sales by customer", perms="customers.view", filters=PERIOD)
def by_customer(ctx, compare=""):
    from apps.customers.models import Customer
    return by(ctx, compare, "customer", [Col("full_name", "text", "العميل", "Customer")], names_of(Customer, "full_name", bilingual=None))


METHODS = {"cash": ("كاش", "Cash"), "knet": ("كي نت", "KNET"), "transfer": ("تحويل", "Transfer"), "online": ("دفع أونلاين", "Online"), "deposit": ("عربون", "Deposit"),
           "store": ("رصيد العميل", "Store credit"), "gift": ("كارت هدية", "Gift card")}


@report("sales_by_payment", SALES, "المقبوضات بطريقة الدفع", "Takings by payment method", perms=VIEW, filters=("period", "compare", "branch"),
        note=("المبالغ المقبوضة في الفترة، ومنها سداد فواتير آجلة قديمة والبقشيش وكروت الهدايا المباعة، فتختلف عن صافي المبيعات.",
              "Money taken in the period, with payments on older credit invoices, tips and gift cards sold, so it differs from net sales."))
def by_payment(ctx, compare=""):
    def get(c):
        out = defaultdict(lambda: {"n": 0, "taken": ZERO, "refunded": ZERO})
        for r in (Payment.objects.filter(c.branch(), business_date__gte=c.d_from, business_date__lte=c.d_to).order_by()
                  .values("method", "custom_method_id", "custom_method__name_ar", "custom_method__name_en", "direction").annotate(t=Sum("amount"), n=Count("id"))):
            label = METHODS.get(r["method"]) or name(r["custom_method__name_ar"], r["custom_method__name_en"])
            row = out[(r["method"], r["custom_method_id"])]
            row["name"] = label
            row["taken" if r["direction"] == "in" else "refunded"] += r["t"]
            row["n"] += r["n"] if r["direction"] == "in" else 0
        for row in out.values():
            row["net"] = row["taken"] - row["refunded"]
        return out
    now, then = get(ctx), get(ctx.before(compare)) if compare else {}
    rows = [r | ({"net_before": then[k]["net"] if k in then else ZERO, "change": change(r["net"], then[k]["net"]) if k in then else None} if compare else {})
            for k, r in sorted(now.items(), key=lambda x: -x[1]["net"])]
    net = Col("net", "money", "الصافي", "Net")
    t = total(rows, "n", "taken", "refunded", "net")
    if compare:
        t["net_before"] = sum((r["net"] for r in then.values()), ZERO)
        t["change"] = change(t["net"], t["net_before"])
    return Table([NAME("طريقة الدفع", "Method"), Col("n", "int", "عدد العمليات", "Payments"), Col("taken", "money", "المقبوض", "Taken"),
                  Col("refunded", "money", "المردود", "Refunded"), net, *([BEFORE, CHANGE] if compare else [])], rows, t)


@report("discounts", SALES, "خصومات المبيعات", "Sales discounts", perms=VIEW, filters=PERIOD,
        note=("الخصومات حسب مصدرها. كوبون أو خصم على الفاتورة كلها موزع على أصنافها.", "Discounts by where they came from. A coupon or a discount on the whole invoice is shared over its lines."))
def discounts(ctx, compare=""):
    sold = lines(ctx).filter(discount__gt=0, redeemed_package__isnull=True)
    offers, by_offer = ZERO, defaultdict(lambda: {"amount": ZERO, "lines": 0})
    for promos in sold.exclude(promotions=[]).values_list("promotions", flat=True).iterator():
        for p in promos:
            row = by_offer[p["id"]]
            row["name"], row["amount"], row["lines"] = name(p["name_ar"], p.get("name_en", "")), row["amount"] + _dec(p["amount"]), row["lines"] + 1
            offers += _dec(p["amount"])
    rows = [r | {"source": ("عرض", "Offer")} for r in by_offer.values()]
    coupons = ZERO
    for r in sold.filter(invoice__coupon__isnull=False).order_by().values("invoice__coupon__code").annotate(d=Sum("discount"), n=Count("id"), p=Min("invoice_id")):
        inside = sum((_dec(p["amount"]) for ps in sold.filter(invoice__coupon__code=r["invoice__coupon__code"]).exclude(promotions=[]).values_list("promotions", flat=True) for p in ps), ZERO)
        rows.append({"name": name(r["invoice__coupon__code"]), "source": ("كوبون وخصومات فاتورته", "Coupon and its invoice's discounts"), "amount": r["d"] - inside, "lines": r["n"]})
        coupons += r["d"] - inside
    all_ = sold.aggregate(d=Sum("discount"))["d"] or ZERO
    rows = [r for r in rows if r["amount"]]
    if all_ - offers - coupons:
        rows.append({"name": ("خصم الكاشير والنقاط", "Cashier's discounts and points"), "source": ("يدوي", "By hand"), "amount": all_ - offers - coupons, "lines": None})
    rows.sort(key=lambda r: -r["amount"])
    for r in rows:
        r["share"] = percent(r["amount"], all_)
    facts_ = []
    if compare:
        then = lines(ctx.before(compare)).filter(redeemed_package__isnull=True).aggregate(d=Sum("discount"))["d"] or ZERO
        facts_ = [(BEFORE, then), (CHANGE, change(all_, then))]
    return Table([NAME("الخصم", "Discount"), Col("source", "name", "المصدر", "Source"), Col("lines", "int", "عدد الأصناف", "Lines"), Col("amount", "money", "القيمة", "Amount"), SHARE],
                 rows, {"amount": all_}, facts_)


def _dec(v):
    return Decimal(str(v or 0))


@report("returns", SALES, "المرتجعات", "Returns", perms=VIEW, filters=PERIOD)
def returns(ctx, compare=""):
    q = (back_lines(ctx).select_related("credit_note__issued_by", "invoice_line__invoice__branch", "invoice_line__product").order_by("-credit_note__business_date", "-id"))
    a = q.order_by().aggregate(t=Sum("amount"), r=Sum(F("restock_qty") * F("invoice_line__unit_factor"), output_field=NUM))
    facts_ = []
    if compare:
        then = back_lines(ctx.before(compare)).aggregate(t=Sum("amount"))["t"] or ZERO
        facts_ = [(BEFORE, then), (CHANGE, change(a["t"] or ZERO, then))]

    def row(c):
        ln, cn = c.invoice_line, c.credit_note
        return {"day": cn.business_date, "number": cn.number, "invoice": ln.invoice.number, "branch": name(ln.invoice.branch.name_ar, ln.invoice.branch.name_en),
                "name": name(ln.name_ar, ln.name_en), "amount": c.amount, "restock": c.restock_qty * ln.unit_factor, "reason": cn.reason, "by": cn.issued_by.full_name}
    return Table([Col("day", "date", "اليوم", "Day"), Col("number", "text", "المرتجع", "Credit note"), Col("invoice", "text", "الفاتورة", "Invoice"),
                  Col("branch", "name", "الفرع", "Branch"), NAME("الصنف", "Item"), Col("amount", "money", "القيمة", "Amount"),
                  Col("restock", "qty", "رجع للمخزون", "Back in stock"), Col("reason", "text", "السبب", "Reason"), Col("by", "text", "بواسطة", "By")],
                 Pages(q, row), {"amount": a["t"] or ZERO, "restock": a["r"] or ZERO}, facts_)


# ---------- profit on goods ----------
GOODS_NOTE = ("ربح البضاعة من الفواتير: صافي البيع بدون ضريبة ناقص متوسط تكلفة القطعة وقت بيعها. وليس مجمل الربح: فروق الجرد وفواتير الموردين والشحن المتأخر ومستهلكات الخدمات تكلفة لا تظهر على سطر بيع. مجموعها في «تكلفة أخرى في الدفاتر»، ومجمل الربح في تقرير صافي الربح.",
              "Profit on goods from the invoices: net sales without tax less each piece's average cost when sold. Not the gross profit: count differences, supplier bill differences, late freight and supplies used in services are costs no sale line shows. “Other cost in the books” is their sum; gross profit is in the net profit report.")
IN_BOOKS = Col("books_cost", "money", "تكلفة المبيعات في الدفاتر", "Cost of sales in the books", cost=True)
OTHER_COST = Col("other_cost", "money", "تكلفة أخرى في الدفاتر", "Other cost in the books", cost=True)


def _profit(code, ar, en, dim, label, names, filters=PERIOD):
    @report(code, FINANCE, ar, en, perms=COST, filters=filters, note=GOODS_NOTE)
    def fn(ctx, compare=""):
        t = by(ctx, compare, dim, label, names, goods_only=True, cost=True)
        t.cols = [c for c in t.cols if c not in (GROSS, DISCOUNT, TAX, SHARE)]
        t.rows.sort(key=lambda r: -r["profit"])
        t.facts = [f for f in t.facts if f[0] in (BEFORE, CHANGE)]
        if not ctx.any_goods:       # the ledger does not know products
            from apps.accounting.services.finance import profit_summary
            books = Decimal(profit_summary(ctx.d_from, ctx.d_to, ctx.branch_ids)["profit"]["cogs"])
            t.facts += [(IN_BOOKS, books), (OTHER_COST, books - t.totals["cost"])]
        return t
    return fn


def _lazy(model, *fields):
    def get(keys):
        from apps.inventory import models as inv
        from apps.tenancy.models import Branch
        return names_of({"Branch": Branch}.get(model) or getattr(inv, model), *fields)(keys)
    return get


_profit("profit_by_product", "الربح بالمنتج", "Profit by product", "product", [NAME("المنتج", "Product"), SKU], _lazy("Product", "sku"))
_profit("profit_by_category", "الربح بالقسم", "Profit by category", "category", [NAME("القسم", "Category")], _lazy("ProductCategory"))
_profit("profit_by_branch", "ربح البضاعة بالفرع", "Goods profit by branch", "branch", [NAME("الفرع", "Branch")], _lazy("Branch"))
