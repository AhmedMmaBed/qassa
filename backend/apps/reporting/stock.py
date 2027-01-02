"""What is on the shelves, how it moves and what goes missing. Quantities are in each product's own unit; values are at average cost."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, F, Max, Min, OuterRef, Q, Subquery, Sum, Window

from apps.core.dates import business_date, day_bounds
from apps.inventory.models import BatchLevel, Product, Serial, StockCountLine, StockLevel, StockMove, StockValueChange, Warehouse
from apps.reporting.core import COST, STOCK, ZERO, Col, Ctx, Pages, Table, among, name, percent, report, total
from apps.reporting.sales import NAME, NUM, SKU

VIEW = "inventory.view"
SHOP = ("صالة البيع", "Shop floor")
HERE = ("branch", "place", "product", "category", "brand")
ON_HAND = Col("on_hand", "qty", "الموجود", "On hand")
VALUE = Col("value", "money", "القيمة بالتكلفة", "Value at cost", cost=True)
SOLD = Col("sold", "qty", "المبيع", "Sold")
LAST_SALE = Col("last_sale", "date", "آخر بيع", "Last sale")
COVER = Col("cover", "int", "يكفي (يوم)", "Days of stock")
BRANCH = Col("branch", "name", "الفرع", "Branch")
PLACE = Col("place", "name", "المكان", "Place")
DAY = Col("day", "date", "اليوم", "Day")
SELLABLE = Q(warehouse=None) | Q(warehouse__kind__in=Warehouse.GOOD)


def place_name(w) -> tuple[str, str]:
    return SHOP if w is None else name(w.name)


def levels(ctx: Ctx):
    return StockLevel.objects.filter(ctx.at(), ctx.goods())


def moves(ctx: Ctx, period=True):
    q = StockMove.objects.filter(ctx.at(), ctx.goods())
    return q.filter(created_at__gte=day_bounds(ctx.d_from)[0], created_at__lt=day_bounds(ctx.d_to)[1]) if period else q


def product_names(ids) -> dict:
    ids = ids if isinstance(ids, (set, dict)) else set(ids)
    return {pk: {"name": name(ar, en), "sku": sku, "_key": pk} for pk, ar, en, sku in Product.objects.filter(among(ids)).values_list("id", "name_ar", "name_en", "sku") if pk in ids}


def held(ctx: Ctx) -> dict[int, dict]:
    """product → on hand, value"""
    return {r["product_id"]: {"on_hand": r["q"], "value": r["v"]} for r in levels(ctx).filter(qty__gt=0).order_by().values("product_id")
            .annotate(q=Sum("qty"), v=Sum("value"))}


def sold(ctx: Ctx) -> dict[int, dict]:
    """product → pieces sold less pieces brought back, and what they cost"""
    return {r["product_id"]: {"sold": -r["q"], "cost": -r["v"]} for r in moves(ctx).filter(kind__in=["sale", "return"]).order_by().values("product_id").annotate(q=Sum("qty"), v=Sum("value"))}


@report("stock_now", STOCK, "المخزون الحالي", "Current stock", perms=VIEW, filters=HERE)
def stock_now(ctx, compare=""):
    q = levels(ctx).filter(qty__gt=0).select_related("product", "branch", "warehouse").order_by("product__name_ar", "product_id", "branch_id", F("warehouse_id").asc(nulls_first=True))
    a = q.order_by().aggregate(q=Sum("qty"), r=Sum("reserved"), v=Sum("value"))
    return Table([NAME("المنتج", "Product"), SKU, BRANCH, PLACE, ON_HAND, Col("reserved", "qty", "محجوز لتحويل أو طلب", "Held for a transfer or an order"),
                  Col("cost", "money", "متوسط التكلفة", "Average cost", cost=True), VALUE],
                 Pages(q, lambda x: {"_key": x.product_id, "name": name(x.product.name_ar, x.product.name_en), "sku": x.product.sku, "branch": name(x.branch.name_ar, x.branch.name_en),
                                     "place": place_name(x.warehouse), "on_hand": x.qty, "reserved": x.reserved, "cost": x.avg_cost, "value": x.value}),
                 {"on_hand": a["q"] or ZERO, "reserved": a["r"] or ZERO, "value": a["v"] or ZERO})


@report("stock_value", STOCK, "تقييم المخزون", "Stock valuation", perms=COST, filters=HERE,
        note=("القيمة بالمتوسط المرجّح للتكلفة، وهي نفسها في حساب المخزون. سعر البيع هو السعر الأساسي قبل أي عرض.",
              "Valued at weighted average cost, as in the stock account. The selling value uses the basic price, before offers."),
        fifo_note=("القيمة هي تكلفة القطع الباقية، والأقدم يخرج أولًا، وهي نفسها في حساب المخزون. سعر البيع هو السعر الأساسي قبل أي عرض.",
                   "Valued at what the pieces left really cost, the oldest leaving first, as in the stock account. The selling value uses the basic price, before offers."))
def stock_value(ctx, compare=""):
    rows = []
    q = (levels(ctx).filter(qty__gt=0).order_by().values("product__category_id", "product__category__name_ar", "product__category__name_en")
         .annotate(n=Count("product", distinct=True), q=Sum("qty"), v=Sum("value"),
                   s=Sum(F("qty") * F("product__sale_price"), filter=Q(product__kind="retail"), output_field=NUM),
                   c=Sum("value", filter=Q(product__kind="retail", product__sale_price__isnull=False), output_field=NUM)))
    for r in q:
        s = r["s"] or ZERO
        rows.append({"name": name(r["product__category__name_ar"], r["product__category__name_en"]) if r["product__category_id"] else ("بدون", "None"), "products": r["n"],
                     "on_hand": r["q"], "value": r["v"], "selling": s, "expected": s - (r["c"] or ZERO)})
    rows.sort(key=lambda r: -r["value"])
    t = total(rows, "products", "on_hand", "value", "selling", "expected")
    for r in rows:
        r["share"] = percent(r["value"], t["value"])
    return Table([NAME("القسم", "Category"), Col("products", "int", "المنتجات", "Products"), ON_HAND, VALUE, Col("share", "percent", "من الإجمالي", "Share"),
                  Col("selling", "money", "بسعر البيع", "At selling price"), Col("expected", "money", "الربح المتوقع", "Expected profit")], rows, t)


KINDS = {"receipt": ("استلام", "Received"), "sale": ("بيع", "Sold"), "return": ("مرتجع من عميل", "Returned by a customer"), "adjust": ("تسوية وجرد", "Adjusted or counted"),
         "consume": ("استخدام داخلي", "Used in the shop"), "transfer": ("تحويل", "Transferred"), "damage": ("تالف", "Damaged"), "expiry": ("منتهي الصلاحية", "Expired"),
         "supplier": ("مرتجع لمورد", "Returned to a supplier")}
IN, OUT = Col("in", "qty", "داخل", "In"), Col("out", "qty", "خارج", "Out")


@report("stock_moves", STOCK, "حركة المخزون", "Inventory movements", perms=VIEW, filters=("period", *HERE))
def stock_moves(ctx, compare=""):
    q = moves(ctx).select_related("product", "branch", "warehouse", "created_by").order_by("-id")
    a = q.order_by().aggregate(i=Sum("qty", filter=Q(qty__gt=0)), o=Sum("qty", filter=Q(qty__lt=0)), v=Sum("value"))
    return Table([Col("at", "time", "الوقت", "Time"), Col("kind", "name", "الحركة", "Movement"), NAME("المنتج", "Product"), SKU, BRANCH, PLACE, IN, OUT,
                  Col("value", "money", "القيمة", "Value", cost=True), Col("reason", "text", "السبب", "Reason"), Col("by", "text", "بواسطة", "By")],
                 Pages(q, lambda m: {"at": m.created_at, "kind": KINDS[m.kind], "name": name(m.product.name_ar, m.product.name_en), "sku": m.product.sku,
                                     "branch": name(m.branch.name_ar, m.branch.name_en), "place": place_name(m.warehouse), "in": m.qty if m.qty > 0 else None,
                                     "out": -m.qty if m.qty < 0 else None, "value": m.value, "reason": m.reason, "by": m.created_by.full_name if m.created_by_id else ""}),
                 {"in": a["i"] or ZERO, "out": -(a["o"] or ZERO), "value": a["v"] or ZERO})


@report("stock_move_totals", STOCK, "ملخص الحركة بالمنتج", "Movement summary by product", perms=VIEW, filters=("period", *HERE),
        note=("رصيد أول المدة زائد الحركة يساوي رصيد آخرها.", "The opening quantity plus the movements is the closing quantity."))
def move_totals(ctx, compare=""):
    now = {p: r["on_hand"] for p, r in held(ctx).items()}
    later = dict(moves(ctx, False).filter(created_at__gte=day_bounds(ctx.d_to)[1]).order_by().values_list("product_id").annotate(q=Sum("qty")))
    per = defaultdict(lambda: defaultdict(lambda: ZERO))
    groups = {"receipt": "received", "supplier": "received", "sale": "sold", "return": "sold", "transfer": "transferred", "damage": "lost", "expiry": "lost", "adjust": "adjusted", "consume": "used"}
    for p, kind, q in moves(ctx).order_by().values_list("product_id", "kind").annotate(q=Sum("qty")):
        per[p][groups[kind]] += q
    names, rows = product_names({*now, *per, *later}), []
    for p, label in names.items():
        closing = now.get(p, ZERO) - later.get(p, ZERO)
        m = per.get(p, {})
        if not m and not closing:
            continue
        rows.append(label | {k: m.get(k, ZERO) for k in ("received", "sold", "transferred", "lost", "adjusted", "used")} | {"closing": closing, "opening": closing - sum(m.values(), ZERO)})
    rows.sort(key=lambda r: r["name"][0])
    cols = [Col("opening", "qty", "أول المدة", "Opening"), Col("received", "qty", "مشتريات", "Purchased"), Col("sold", "qty", "مبيعات", "Sales"), Col("transferred", "qty", "تحويلات", "Transfers"),
            Col("lost", "qty", "تالف ومنتهي", "Damaged and expired"), Col("used", "qty", "استخدام", "Used"), Col("adjusted", "qty", "تسويات", "Adjusted"), Col("closing", "qty", "آخر المدة", "Closing")]
    return Table([NAME("المنتج", "Product"), SKU, *cols], rows, total(rows, *(c.key for c in cols)))


BUCKETS = [(30, "d30", "حتى 30 يوم", "Up to 30 days"), (60, "d60", "31–60", "31–60"), (90, "d90", "61–90", "61–90"), (180, "d180", "91–180", "91–180"), (None, "older", "أكثر من 180", "Over 180")]


@report("stock_aging", STOCK, "أعمار المخزون", "Stock aging", perms=VIEW, filters=HERE,
        note=("الموجود الآن محسوب على أحدث الكميات التي دخلت الشركة (الأقدم يُباع أولًا)، والعمر من يوم دخولها. النقل بين الفروع لا يغيّر العمر.",
              "What is on hand is matched to the latest quantities that entered the company (oldest sold first) and aged from that day. Moving goods between branches does not change their age."))
def aging(ctx, compare=""):
    today, have = business_date(), held(ctx)
    run = Window(Sum("qty"), partition_by=[F("product_id")], order_by=[F("created_at").desc(), F("id").desc()])
    came = (StockMove.objects.filter(ctx.goods(), among(have, "product_id"), qty__gt=0).filter(Q(kind="receipt") | Q(kind="adjust"))
            .annotate(run=run, have=Subquery(StockLevel.objects.filter(ctx.at(), product_id=OuterRef("product_id")).order_by().values("product_id").annotate(s=Sum("qty")).values("s")))
            .filter(run__lt=F("have") + F("qty")).order_by("product_id", "-created_at", "-id").values_list("product_id", "qty", "created_at"))
    left, rows = {p: r["on_hand"] for p, r in have.items()}, {p: defaultdict(lambda: ZERO) for p in have}
    for p, q, at in came:
        if p not in left:
            continue
        take, age = min(q, left[p]), (today - business_date(at)).days
        if take > 0:
            rows[p][next(k for top, k, *_ in BUCKETS if top is None or age <= top)] += take
            left[p] -= take
    out, value = [], defaultdict(lambda: ZERO)
    for p, label in product_names(have).items():
        rows[p]["older"] += left[p]          # entered before the records begin
        unit = have[p]["value"] / have[p]["on_hand"]
        r = label | {"on_hand": have[p]["on_hand"], "value": have[p]["value"], "old_value": (rows[p]["d180"] + rows[p]["older"]) * unit} | {k: rows[p][k] for _, k, *_ in BUCKETS}
        for _, k, *_ in BUCKETS:
            value[k] += rows[p][k] * unit
        out.append(r)
    out.sort(key=lambda r: (-r["older"], -r["d180"], r["name"][0]))
    cols = [NAME("المنتج", "Product"), SKU, ON_HAND, *[Col(k, "qty", ar, en) for _, k, ar, en in BUCKETS], VALUE, Col("old_value", "money", "قيمة ما زاد عن 90 يوم", "Value over 90 days", cost=True)]
    facts = [(Col(f"v_{k}", "money", f"قيمة {ar}", f"Value: {en}", cost=True), value[k]) for _, k, ar, en in BUCKETS]
    return Table(cols, out, total(out, "on_hand", "value", "old_value", *(k for _, k, *_ in BUCKETS)), facts)


def speed(ctx: Ctx) -> list[dict]:
    """Every stocked product: what sold in the period, what is left and how long it would last at that pace."""
    have, out, sold_ = held(ctx), [], sold(ctx)
    ids = {*have, *sold_}
    first, last = {}, {}
    for p, came, went in (StockMove.objects.filter(ctx.at(), among(ids, "product_id")).order_by().values_list("product_id")
                          .annotate(a=Min("created_at", filter=Q(qty__gt=0)), b=Max("created_at", filter=Q(kind="sale")))):
        if came:
            first[p] = came
        if went:
            last[p] = went
    for p, label in product_names(ids).items():
        on, s = have.get(p, {"on_hand": ZERO, "value": ZERO}), sold_.get(p, {"sold": ZERO, "cost": ZERO})
        came = business_date(first[p]) if p in first else ctx.d_from
        days = max((ctx.d_to - max(came, ctx.d_from)).days + 1, 1)       # a product that arrived last week is not judged by the whole period
        rate = s["sold"] / days if s["sold"] > 0 else ZERO
        out.append(label | on | s | {"rate": rate.quantize(Decimal("0.001")), "cover": int(on["on_hand"] / rate) if rate and on["on_hand"] else (None if on["on_hand"] else 0),
                                     "last_sale": business_date(last[p]) if p in last else None, "since": came})
    return out


SPEED = [NAME("المنتج", "Product"), SKU, SOLD, Col("rate", "qty", "المتوسط في اليوم", "Per day"), ON_HAND, COVER, LAST_SALE, VALUE]
SPEED_NOTE = "المتوسط اليومي من مبيعات الفترة ناقص المرتجع. "
SPEED_NOTE_EN = "The daily pace is the period's sales less returns. "


def _speed_table(rows):
    return Table(SPEED, rows, total(rows, "sold", "on_hand", "value"))


@report("stock_fast", STOCK, "الأسرع حركة", "Fast-moving products", perms=VIEW, filters=("period", *HERE),
        note=(SPEED_NOTE + "مرتبة بالكمية المباعة.", SPEED_NOTE_EN + "Sorted by quantity sold."))
def fast(ctx, compare=""):
    return _speed_table(sorted((r for r in speed(ctx) if r["sold"] > 0), key=lambda r: -r["rate"]))


SLOW_DAYS = 90


def slow_rows(ctx, all_=None):
    return sorted((r for r in all_ or speed(ctx) if r["sold"] > 0 and r["cover"] is not None and r["cover"] > SLOW_DAYS), key=lambda r: -r["value"])


def dead_rows(ctx, all_=None):
    """On the shelf since before the period began, and not one sold in it."""
    return sorted((r for r in all_ or speed(ctx) if r["sold"] <= 0 and r["on_hand"] > 0 and r["since"] < ctx.d_from), key=lambda r: -r["value"])


@report("stock_slow", STOCK, "بطيئة الحركة", "Slow-moving products", perms=VIEW, filters=("period", *HERE),
        note=(SPEED_NOTE + f"هنا ما يكفي الموجود منه أكثر من {SLOW_DAYS} يومًا.", SPEED_NOTE_EN + f"Listed when what is on hand would last more than {SLOW_DAYS} days."))
def slow(ctx, compare=""):
    return _speed_table(slow_rows(ctx))


@report("stock_dead", STOCK, "البضاعة الراكدة", "Dead stock", perms=VIEW, filters=("period", *HERE),
        note=("موجودة من قبل بداية الفترة ولم يُبع منها شيء فيها. اختر فترة طويلة، 90 يومًا مثلًا.", "Held since before the period began with none sold in it. Choose a long period, 90 days for example."))
def dead(ctx, compare=""):
    rows = dead_rows(ctx)
    return Table([NAME("المنتج", "Product"), SKU, ON_HAND, LAST_SALE, Col("since", "date", "عندك من", "Held since"), VALUE], rows, total(rows, "on_hand", "value"))


@report("stock_turnover", STOCK, "معدل دوران المخزون", "Stock turnover", perms=COST, filters=("period", *HERE),
        note=("تكلفة ما بيع ÷ متوسط قيمة المخزون بين أول الفترة وآخرها. الدوران السنوي يفترض نفس الوتيرة طوال السنة.",
              "Cost of what was sold ÷ the average of the stock's value at the start and end of the period. The yearly figure assumes the same pace all year."))
def turnover(ctx, compare=""):
    now, end, start = held(ctx), day_bounds(ctx.d_to)[1], day_bounds(ctx.d_from)[0]

    def since(at):
        out = dict(moves(ctx, False).filter(created_at__gte=at).order_by().values_list("product_id").annotate(v=Sum("value")))
        if ctx.place is None and ctx.places is None:        # freight, bill differences and write-downs change the value without a movement
            for p, v in (StockValueChange.objects.filter(ctx.branch("branch"), ctx.goods("product"), created_at__gte=at)
                         .order_by().values_list("product_id").annotate(v=Sum("amount"))):
                out[p] = out.get(p, ZERO) + v
        return out
    after, during, cost = since(end), since(start), sold(ctx)
    rows = []
    for p, label in product_names({*now, *during, *cost}).items():
        v = now.get(p, {"value": ZERO})["value"]
        closing, opening = max(v - after.get(p, ZERO), ZERO), max(v - during.get(p, ZERO), ZERO)
        rows.append(_turn(label | {"opening": opening, "closing": closing, "cost": cost.get(p, {"cost": ZERO})["cost"]}, ctx.length))
    rows.sort(key=lambda r: -r["cost"])
    t = _turn(total(rows, "opening", "closing", "cost"), ctx.length)
    return Table([NAME("المنتج", "Product"), SKU, Col("cost", "money", "تكلفة المبيع", "Cost of sales"), Col("opening", "money", "قيمة أول الفترة", "Opening value"),
                  Col("closing", "money", "قيمة آخر الفترة", "Closing value"), Col("turns", "qty", "مرات الدوران", "Turns"), Col("yearly", "qty", "الدوران السنوي", "Yearly turns"),
                  Col("days", "int", "أيام البيع", "Days to sell")], rows, t)


def _turn(r, days):
    average = (r["opening"] + r["closing"]) / 2
    turns = r["cost"] / average if average > 0 and r["cost"] > 0 else None
    q = Decimal("0.01")
    return r | {"turns": turns.quantize(q) if turns else None, "yearly": (turns * 365 / days).quantize(q) if turns else None, "days": int(days / turns) if turns else None}


def low_rows(ctx: Ctx) -> list[dict]:
    have = dict(levels(ctx).filter(SELLABLE).order_by().values_list("product_id").annotate(q=Sum(F("qty") - F("reserved"))))
    out = []
    for p in (Product.objects.filter(ctx.goods(""), is_active=True, reorder_level__isnull=False).exclude(type__in=Product.NOT_STOCKED).select_related("default_supplier").order_by("name_ar")):
        q = have.get(p.id, ZERO)
        if q <= p.reorder_level:
            out.append({"_key": p.id, "name": name(p.name_ar, p.name_en), "sku": p.sku, "on_hand": q, "reorder": p.reorder_level, "max": p.max_stock,
                        "missing": (p.max_stock if p.max_stock is not None else p.reorder_level) - q, "supplier": p.default_supplier.name if p.default_supplier_id else ""})
    return out


@report("stock_low", STOCK, "منتجات قاربت على النفاد", "Low-stock products", perms=VIEW, filters=HERE,
        note=("المتاح للبيع عند حد إعادة الطلب أو أقل. بدون اختيار فرع يُحسب مجموع كل الفروع.", "Available stock at or under the reorder level. Without a branch, all branches are added up."))
def low(ctx, compare=""):
    rows = sorted(low_rows(ctx), key=lambda r: r["on_hand"] - r["reorder"])
    return Table([NAME("المنتج", "Product"), SKU, Col("on_hand", "qty", "المتاح", "Available"), Col("reorder", "qty", "حد الطلب", "Reorder level"), Col("max", "qty", "الحد الأقصى", "Maximum"),
                  Col("missing", "qty", "الناقص", "Short by"), Col("supplier", "text", "المورد", "Supplier")], rows)


@report("stock_negative", STOCK, "محاولات البيع بدون رصيد", "Negative-stock exceptions", perms=("pos.invoices.view",), filters=("period", "branch"),
        note=("النظام لا يسمح برصيد سالب. هنا فواتير بيعت بدون إنترنت ولم تُسجل لأن الرصيد لا يكفي، وتحتاج مراجعة من شاشة فواتير بدون إنترنت.",
              "Stock can never go below zero. These are sales made offline that could not be recorded because the stock was not enough; settle them on the offline invoices screen."))
def negative(ctx, compare=""):
    from apps.pos.models import OfflineSale
    q = (OfflineSale.objects.filter(ctx.branch("device__branch"), error__in=["stock_insufficient", "batch_insufficient", "serial_sold", "serial_unknown"], created_at_client__gte=day_bounds(ctx.d_from)[0],
                                    created_at_client__lt=day_bounds(ctx.d_to)[1]).select_related("device__branch", "cashier").order_by("-id"))
    states = {"synced": ("سُجلت", "Recorded"), "review": ("سُجلت وتحتاج مراجعة", "Recorded, to review"), "conflict": ("لم تُسجل", "Not recorded")}
    return Table([Col("at", "time", "الوقت", "Time"), Col("ref", "text", "المرجع", "Reference"), BRANCH, Col("cashier", "text", "الموظف", "Cashier"), Col("status", "name", "الحالة", "Status")],
                 Pages(q, lambda s: {"at": s.created_at_client, "ref": f"OFF-{s.device_id}-{s.seq}", "branch": name(s.device.branch.name_ar, s.device.branch.name_en), "cashier": s.cashier.full_name,
                                     "status": states.get(s.status, name(s.status))}))


# ---------- batches, serial numbers ----------
def _batches(ctx, *where):
    q = BatchLevel.objects.filter(ctx.at("level__"), ctx.goods("level__product"), *where, qty__gt=0).select_related("batch__supplier", "level__product", "level__branch", "level__warehouse")
    return q.order_by(F("batch__expires_on").asc(nulls_last=True), "id")


BATCH = [NAME("المنتج", "Product"), SKU, Col("batch", "text", "التشغيلة", "Batch"), Col("expires", "date", "الانتهاء", "Expires"), Col("left", "int", "باقي (يوم)", "Days left"), BRANCH, PLACE, ON_HAND, VALUE,
         Col("supplier", "text", "المورد", "Supplier")]
STATE = {"active": ("سليمة", "Active"), "blocked": ("موقوفة", "Blocked"), "recalled": ("مسحوبة", "Recalled")}


BATCH_COST = ("الأقدم شراءً يخرج أولًا، والتشغيلات لا تحدد التكلفة. قيمة كل تشغيلة هنا بمتوسط تكلفة الموجود في مكانها.",
              "The oldest purchase leaves first, and batches do not decide the cost. Each batch is shown here at the average cost of what is left in its place.")


def _batch_table(q, cols=None):
    today = business_date()
    a = q.order_by().aggregate(q=Sum("qty"), v=Sum(F("qty") * F("level__avg_cost"), output_field=NUM))
    return Table(cols or BATCH, Pages(q, lambda x: {
        "_key": x.level.product_id, "name": name(x.level.product.name_ar, x.level.product.name_en), "sku": x.level.product.sku, "batch": x.batch.number, "expires": x.batch.expires_on,
        "left": (x.batch.expires_on - today).days if x.batch.expires_on else None, "branch": name(x.level.branch.name_ar, x.level.branch.name_en), "place": place_name(x.level.warehouse),
        "on_hand": x.qty, "value": x.qty * x.level.avg_cost, "supplier": x.batch.supplier.name if x.batch.supplier_id else "", "state": STATE.get(x.batch.status, name(x.batch.status))}),
        {"on_hand": a["q"] or ZERO, "value": a["v"] or ZERO})


@report("expiry_near", STOCK, "قرب انتهاء الصلاحية", "Near-expiry products", perms=VIEW, filters=(*HERE, "days"), feature="expiry", fifo_note=BATCH_COST)
def near(ctx, compare=""):
    today = business_date()
    return _batch_table(_batches(ctx, Q(batch__expires_on__gte=today, batch__expires_on__lte=today + timedelta(days=ctx.days))))


@report("expiry_past", STOCK, "منتهية الصلاحية", "Expired products", perms=VIEW, filters=HERE, feature="expiry", fifo_note=BATCH_COST)
def past(ctx, compare=""):
    return _batch_table(_batches(ctx, Q(batch__expires_on__lt=business_date())))


@report("batches", STOCK, "التشغيلات", "Batches", perms=VIEW, filters=HERE, feature="batches", fifo_note=BATCH_COST)
def batches(ctx, compare=""):
    return _batch_table(_batches(ctx), [*BATCH, Col("state", "name", "الحالة", "Status")])


SERIAL = {"in_stock": ("موجود", "In stock"), "sold": ("مباع", "Sold"), "out": ("خرج (تالف أو مفقود أو رجع للمورد)", "Gone (damaged, lost or returned)")}


@report("serials", STOCK, "الأرقام التسلسلية", "Serial numbers", perms=VIEW, filters=HERE, feature="serials")
def serials(ctx, compare=""):
    q = Serial.objects.filter(ctx.at(), ctx.goods()).select_related("product", "branch", "warehouse", "sold_line__invoice").order_by("-id")
    n = dict(q.order_by().values_list("status").annotate(n=Count("id")))
    return Table([NAME("المنتج", "Product"), SKU, Col("serial", "text", "الرقم التسلسلي", "Serial number"), Col("state", "name", "الحالة", "Status"), BRANCH, PLACE,
                  Col("sold_on", "date", "تاريخ البيع", "Sold on"), Col("invoice", "text", "الفاتورة", "Invoice"), Col("warranty", "date", "الضمان حتى", "Warranty until")],
                 Pages(q, lambda s: {"name": name(s.product.name_ar, s.product.name_en), "sku": s.product.sku, "serial": s.serial, "state": SERIAL.get(s.status, name(s.status)),
                                     "branch": name(s.branch.name_ar, s.branch.name_en), "place": place_name(s.warehouse), "sold_on": s.sold_on,
                                     "invoice": s.sold_line.invoice.number if s.sold_line_id else "", "warranty": s.warranty_until}), {},
                 [(Col(f"n_{k}", "int", *SERIAL.get(k, name(k))), v) for k, v in n.items()])


# ---------- what went missing ----------
def losses(ctx: Ctx) -> dict[int, dict]:
    """product → differences found by counting, goods written off, and goods lost on the way between two places. Minus is a loss."""
    out = defaultdict(lambda: {"counted": ZERO, "written_off": ZERO, "on_the_way": ZERO, "value": ZERO, "times": 0})
    lost = moves(ctx).filter(Q(kind__in=["damage", "expiry"]) | Q(kind="adjust") & ~Q(source_type__startswith="inventory.warranty"))
    for p, kind, source, q, v, n in lost.order_by().values_list("product_id", "kind", "source_type").annotate(q=Sum("qty"), v=Sum("value"), n=Count("id")):
        r = out[p]
        r["on_the_way" if source == "inventory.transfer" else "written_off" if kind != "adjust" else "counted"] += q
        r["value"] += v
        r["times"] += n
    return out


@report("stock_discrepancies", STOCK, "فروق المخزون", "Stock discrepancies", perms=VIEW, filters=("period", *HERE),
        note=("فروق الجرد والتسويات، والتالف والمنتهي، والمفقود أثناء التحويل. السالب نقص.", "Count differences and adjustments, damaged and expired goods, and goods lost in a transfer. Minus is a shortage."))
def discrepancies(ctx, compare=""):
    found = losses(ctx)
    rows = [label | found[p] for p, label in product_names(found).items()]
    rows.sort(key=lambda r: r["value"])
    cols = [Col("counted", "qty", "جرد وتسوية", "Counts and adjustments"), Col("written_off", "qty", "تالف ومنتهي", "Damaged and expired"), Col("on_the_way", "qty", "مفقود في التحويل", "Lost in transfer"),
            Col("times", "int", "عدد المرات", "Times"), Col("value", "money", "القيمة", "Value", cost=True)]
    return Table([NAME("المنتج", "Product"), SKU, *cols], rows, total(rows, *(c.key for c in cols)))


@report("count_differences", STOCK, "نتائج الجرد", "Count results", perms=VIEW, filters=("period", *HERE), feature="stocktaking")
def count_differences(ctx, compare=""):
    q = (StockCountLine.objects.filter(ctx.at("count__"), ctx.goods(), count__status="approved", count__closed_at__gte=day_bounds(ctx.d_from)[0], count__closed_at__lt=day_bounds(ctx.d_to)[1])
         .exclude(adjusted=None).exclude(adjusted=0).select_related("count__branch", "count__warehouse", "product", "batch").order_by("-count_id", "id"))
    return Table([Col("count", "text", "الجرد", "Count"), DAY, BRANCH, PLACE, NAME("المنتج", "Product"), SKU, Col("batch", "text", "التشغيلة", "Batch"), Col("expected", "qty", "المسجل", "Expected"),
                  Col("counted", "qty", "المعدود", "Counted"), Col("adjusted", "qty", "الفرق", "Difference")],
                 Pages(q, lambda x: {"count": x.count.number, "day": business_date(x.count.closed_at), "branch": name(x.count.branch.name_ar, x.count.branch.name_en), "place": place_name(x.count.warehouse),
                                     "name": name(x.product.name_ar, x.product.name_en), "sku": x.product.sku, "batch": x.batch.number if x.batch_id else "", "expected": x.expected, "counted": x.counted,
                                     "adjusted": x.adjusted}), {"adjusted": q.order_by().aggregate(s=Sum("adjusted"))["s"] or ZERO})
