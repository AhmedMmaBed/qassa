"""Purchases and suppliers, from receipts, returns, bills and orders."""
from collections import defaultdict
from decimal import Decimal

from django.db.models import Count, F, Max, Q, Sum, Window
from django.db.models.functions import Lag

from apps.core.dates import business_date
from apps.inventory.models import GoodsReceipt, GoodsReceiptLine, PurchaseOrder, PurchaseOrderLine, SupplierReturn, SupplierReturnLine
from apps.reporting.core import BUY, BUYING, ZERO, Col, Ctx, Pages, Table, change, name, percent, report, total
from apps.reporting.sales import BEFORE, CHANGE, NAME, SKU
from apps.reporting.stock import BRANCH

SUPPLIER = Col("supplier", "text", "المورد", "Supplier")
GOODS = ("product", "category", "brand")
OPEN = ("approved", "partial")


def _supplier(ctx: Ctx, field: str) -> Q:
    return Q(**{field: ctx.supplier_id}) if ctx.supplier_id else Q()


def received(ctx: Ctx):
    return GoodsReceiptLine.objects.filter(ctx.branch("receipt__branch"), ctx.goods(), _supplier(ctx, "receipt__supplier"), receipt__received_on__gte=ctx.d_from, receipt__received_on__lte=ctx.d_to)


@report("purchases_by_supplier", BUYING, "المشتريات بالمورد", "Purchases by supplier", perms=BUY, filters=("period", "compare", "branch", *GOODS, "supplier"),
        note=("قيمة البضاعة المستلمة بأسعار الشراء، ناقص ما رجع للمورد. بدون الشحن والجمارك.", "Goods received at purchase prices, less goods returned to the supplier. Without freight and customs."))
def purchases(ctx, compare=""):
    def get(c):
        out = defaultdict(lambda: {"receipts": 0, "received": ZERO, "returned": ZERO})
        for r in received(c).order_by().values("receipt__supplier_id", "receipt__supplier__name").annotate(n=Count("receipt", distinct=True), t=Sum("line_total")):
            out[r["receipt__supplier_id"]].update(supplier=r["receipt__supplier__name"], receipts=r["n"], received=r["t"])
        for r in (SupplierReturnLine.objects.filter(c.branch("supplier_return__receipt__branch"), c.goods("receipt_line__product"), _supplier(c, "supplier_return__receipt__supplier"),
                                                    supplier_return__returned_on__gte=c.d_from, supplier_return__returned_on__lte=c.d_to).order_by()
                  .values("supplier_return__receipt__supplier_id", "supplier_return__receipt__supplier__name").annotate(t=Sum("amount"))):
            out[r["supplier_return__receipt__supplier_id"]].update(supplier=r["supplier_return__receipt__supplier__name"], returned=r["t"])
        for r in out.values():
            r["net"] = r["received"] - r["returned"]
        return out
    now, then = get(ctx), get(ctx.before(compare)) if compare else {}
    rows = [r | {"net_before": then[k]["net"] if k in then else ZERO, "change": change(r["net"], then[k]["net"]) if k in then else None} for k, r in now.items()]
    rows += [{"supplier": r["supplier"], "receipts": 0, "received": ZERO, "returned": ZERO, "net": ZERO, "net_before": r["net"], "change": change(ZERO, r["net"])} for k, r in then.items() if k not in now]
    rows.sort(key=lambda r: -r["net"])
    t = total(rows, "receipts", "received", "returned", "net", "net_before")
    for r in rows:
        r["share"] = percent(r["net"], t["net"]) if t["net"] > 0 else None
    t["change"] = change(t["net"], t["net_before"])
    return Table([SUPPLIER, Col("receipts", "int", "مرات الاستلام", "Receipts"), Col("received", "money", "المستلم", "Received"), Col("returned", "money", "المرتجع", "Returned"), Col("net", "money", "الصافي", "Net"),
                  Col("share", "percent", "من الإجمالي", "Share"), *([BEFORE, CHANGE] if compare else [])], rows, t)


def price_steps(ctx: Ctx) -> list[dict]:
    """Each receipt of the period whose unit cost differs from the receipt of the same product before it, whoever supplied it."""
    # the receipts of each product are read once, in order: looking up the one before for every line took seconds in a shop with many receipts
    before = {k: Window(Lag(f), partition_by=F("product"), order_by=[F("receipt__received_on").asc(), F("id").asc()]) for k, f in
              (("was", "unit_cost"), ("was_on", "receipt__received_on"), ("was_from", "receipt__supplier__name"))}
    changed = (GoodsReceiptLine.objects.filter(ctx.branch("receipt__branch"), ctx.goods(), unit_cost__gt=0, receipt__received_on__lte=ctx.d_to).order_by().annotate(**before)
               .filter(was__isnull=False).exclude(was=F("unit_cost")).values("id", "receipt__received_on", *before))
    was = {r["id"]: r for r in changed if r["receipt__received_on"] >= ctx.d_from}
    q = received(ctx).filter(id__in=was).select_related("product", "receipt__supplier").order_by("-receipt__received_on", "-id")
    return [{"_key": x.product_id, "name": name(x.product.name_ar, x.product.name_en), "sku": x.product.sku, "day": x.receipt.received_on, "supplier": x.receipt.supplier.name, "number": x.receipt.number,
             "was": was[x.id]["was"], "now": x.unit_cost, "change": change(x.unit_cost, was[x.id]["was"]), "was_on": was[x.id]["was_on"], "was_from": was[x.id]["was_from"], "price": x.product.sale_price,
             "margin": percent(x.product.sale_price - x.unit_cost, x.product.sale_price) if x.product.sale_price else None} for x in q]


@report("purchase_prices", BUYING, "تغيّر أسعار الشراء", "Purchase price changes", perms=BUY, filters=("period", "branch", *GOODS, "supplier"),
        note=("كل استلام اختلف سعره عن الاستلام السابق لنفس المنتج. هامش الربح بسعر البيع الحالي.", "Each receipt whose price differs from the previous receipt of the same product. The margin uses today's selling price."))
def prices(ctx, compare=""):
    rows = sorted(price_steps(ctx), key=lambda r: -(r["change"] or ZERO))
    return Table([NAME("المنتج", "Product"), SKU, Col("day", "date", "الاستلام", "Received on"), SUPPLIER, Col("was", "money", "السعر السابق", "Previous price"), Col("now", "money", "السعر الجديد", "New price"), CHANGE,
                  Col("was_on", "date", "تاريخ السابق", "Previous on"), Col("was_from", "text", "المورد السابق", "Previous supplier"), Col("price", "money", "سعر البيع", "Selling price"), Col("margin", "percent", "الهامش الآن", "Margin now")], rows,
                 {}, [(Col("up", "int", "زادت", "Went up"), sum(1 for r in rows if r["now"] > r["was"])), (Col("down", "int", "نزلت", "Went down"), sum(1 for r in rows if r["now"] < r["was"]))])


ORDER = {"draft": ("مسودة", "Draft"), "submitted": ("بانتظار الموافقة", "Waiting for approval"), "approved": ("معتمد", "Approved"), "partial": ("وصل جزء", "Partly received")}


@report("orders_open", BUYING, "أوامر الشراء المفتوحة", "Open purchase orders", perms=BUY, filters=("branch", "supplier"), feature="purchase_orders")
def orders_open(ctx, compare=""):
    today, rows = business_date(), []
    q = PurchaseOrder.objects.filter(ctx.branch(), _supplier(ctx, "supplier"), status__in=ORDER).select_related("supplier", "branch").prefetch_related("lines").order_by("expected_on", "id")
    for o in q:
        lines = list(o.lines.all())
        arrived = sum((x.net * min(x.received / (x.qty * x.unit_factor), Decimal(1)) for x in lines if x.qty), ZERO)
        rows.append({"number": o.number, "day": o.created_at.date(), "supplier": o.supplier.name, "branch": name(o.branch.name_ar, o.branch.name_en), "status": ORDER[o.status], "total": o.total,
                     "arrived": percent(arrived, o.total), "left": o.total - arrived, "expected": o.expected_on, "late": (today - o.expected_on).days if o.expected_on and o.expected_on < today and o.status in OPEN else None})
    return Table([Col("number", "text", "الأمر", "Order"), Col("day", "date", "التاريخ", "Date"), SUPPLIER, BRANCH, Col("status", "name", "الحالة", "Status"), Col("total", "money", "القيمة", "Value"), Col("arrived", "percent", "وصل", "Received"),
                  Col("left", "money", "لم يصل", "Outstanding"), Col("expected", "date", "الموعد", "Expected"), Col("late", "int", "تأخير (يوم)", "Days late")], rows, total(rows, "total", "left"))


@report("receipts_pending", BUYING, "بضاعة في انتظار الاستلام", "Pending receipts", perms=("inventory.view",), filters=("branch", *GOODS, "supplier"), feature="purchase_orders")
def pending(ctx, compare=""):
    today = business_date()
    q = (PurchaseOrderLine.objects.filter(ctx.branch("order__branch"), ctx.goods(), _supplier(ctx, "order__supplier"), order__status__in=OPEN).annotate(ordered=F("qty") * F("unit_factor")).filter(received__lt=F("ordered"))
         .select_related("order__supplier", "order__branch", "product").order_by(F("order__expected_on").asc(nulls_last=True), "order_id", "id"))
    return Table([NAME("المنتج", "Product"), SKU, Col("number", "text", "الأمر", "Order"), SUPPLIER, BRANCH, Col("ordered", "qty", "المطلوب", "Ordered"), Col("received", "qty", "وصل", "Received"),
                  Col("left", "qty", "الباقي", "Outstanding"), Col("expected", "date", "الموعد", "Expected"), Col("late", "int", "تأخير (يوم)", "Days late")],
                 Pages(q, lambda x: {"_key": x.product_id, "name": name(x.product.name_ar, x.product.name_en), "sku": x.product.sku, "number": x.order.number, "supplier": x.order.supplier.name,
                                     "branch": name(x.order.branch.name_ar, x.order.branch.name_en), "ordered": x.ordered, "received": x.received, "left": x.ordered - x.received, "expected": x.order.expected_on,
                                     "late": (today - x.order.expected_on).days if x.order.expected_on and x.order.expected_on < today else None}))


def performance(ctx: Ctx) -> list[dict]:
    """The same figures as on the purchasing screen."""
    from apps.inventory.services import payables
    return [r for r in payables.performance(ctx.d_from, ctx.d_to, ctx.branch_ids) if r["orders"] and ctx.supplier_id in (None, r["supplier_id"])]


@report("supplier_delivery", BUYING, "التزام الموردين بالتسليم", "Supplier delivery performance", perms=BUY, filters=("period", "branch", "supplier"), feature="purchase_orders",
        note=("أوامر الشراء المعتمدة في الفترة. في الموعد = وصل كل المطلوب في تاريخه المتوقع أو قبله. نسبة ما وصل محسوبة بالقيمة.",
              "Orders approved in the period. On time = everything came by the expected date. The fill rate is by value."))
def delivery(ctx, compare=""):
    pct = lambda v: None if v is None else Decimal(v)      # noqa: E731
    rows = [{"supplier": r["supplier"], "orders": r["orders"], "rate": pct(r["on_time"]), "filled": pct(r["fill_rate"]), "lead": None if r["lead_days"] is None else Decimal(str(r["lead_days"])),
             "returned": pct(r["return_rate"])} for r in performance(ctx)]
    rows.sort(key=lambda r: (r["rate"] is None, r["rate"] or 0))
    return Table([SUPPLIER, Col("orders", "int", "الأوامر", "Orders"), Col("rate", "percent", "في الموعد", "On time"), Col("filled", "percent", "وصل من المطلوب", "Fill rate"),
                  Col("lead", "qty", "أول توريد بعد (يوم)", "Days to first delivery"), Col("returned", "percent", "نسبة المرتجع", "Return rate")], rows, total(rows, "orders"))


@report("supplier_balances", BUYING, "أرصدة الموردين", "Supplier balances", perms=BUY, filters=("supplier",), whole_company=True,
        note=("بضاعة بدون فاتورة = وصلت ولم تُسجل فاتورة المورد بعد.", "Goods without a bill = received, but the supplier's bill is not recorded yet."))
def balances(ctx, compare=""):
    from apps.inventory.models import Supplier
    from apps.inventory.services import purchasing
    owed = {s["supplier_id"]: s for s in purchasing.payables()["suppliers"]}
    waiting = {r["supplier_id"]: r["t"] for r in GoodsReceipt.objects.filter(bill__isnull=True).order_by().values("supplier_id").annotate(t=Sum("total"))}
    for r in SupplierReturn.objects.filter(before_bill=True, receipt__bill__isnull=True).order_by().values("receipt__supplier_id").annotate(t=Sum("total")):
        waiting[r["receipt__supplier_id"]] = waiting.get(r["receipt__supplier_id"], ZERO) - r["t"]
    last = dict(GoodsReceipt.objects.order_by().values_list("supplier_id").annotate(m=Max("received_on")))
    rows = []
    for s in Supplier.objects.filter(_supplier(ctx, "id"), id__in={*owed, *(k for k, v in waiting.items() if v)}):
        o = owed.get(s.id)
        due = Decimal(o["total"]) if o else ZERO
        rows.append({"supplier": s.name, "phone": s.phone, "owed": due, "overdue": due - Decimal(o["buckets"]["not_due"]) if o else ZERO, "waiting": waiting.get(s.id, ZERO), "limit": s.credit_limit, "last": last.get(s.id)})
    rows.sort(key=lambda r: -r["owed"])
    return Table([SUPPLIER, Col("phone", "text", "الهاتف", "Phone"), Col("owed", "money", "المستحق", "Owed"), Col("overdue", "money", "متأخر", "Overdue"), Col("waiting", "money", "بضاعة بدون فاتورة", "Goods without a bill"),
                  Col("limit", "money", "حد الائتمان", "Credit limit"), Col("last", "date", "آخر استلام", "Last receipt")], rows, total(rows, "owed", "overdue", "waiting"))
