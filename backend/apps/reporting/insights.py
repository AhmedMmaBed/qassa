"""Things worth a manager's look, found with plain arithmetic on the shop's own records: no model, nothing sent anywhere, and every finding
carries the figures it came from. A finding is a question to ask, never an accusation; nothing here changes a price, a stock figure or a person's access.

Adding one: write a function that takes a Ctx and returns Findings, and decorate it with @insight."""
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import ROUND_CEILING, Decimal
from itertools import combinations

from django.db.models import Count, F, Min, Q, Sum

from apps.core.dates import business_date, day_bounds
from apps.core.money import qty_text
from apps.inventory.models import BatchLevel, Product, ProductUnit, PurchaseOrderLine, PurchaseRequestLine, StockCountLine, StockMove
from apps.pos.models import CashSession, CreditNote, Invoice, InvoiceLine
from apps.reporting import sales, stock
from apps.reporting.core import BUY, COST, ZERO, Col, Ctx, among, change, name, percent

URGENT, LOOK, INFO = "urgent", "look", "info"
# what a finding is, said beside it on every screen: written down in the records, worked out from them, a guess about later, or something to do
FACT, INDICATOR, PREDICTION, SUGGESTION = "fact", "indicator", "prediction", "suggestion"
D = Decimal


@dataclass
class Findings:
    cols: list[Col]
    rows: list[dict]
    level: str = LOOK
    more: int = 0


@dataclass(frozen=True)
class Insight:
    code: str
    ar: str
    en: str
    why_ar: str
    why_en: str
    fn: object
    perms: tuple[str, ...]
    nature: str
    feature: str = ""
    report: str = ""          # the full list behind it
    level: str = LOOK


INSIGHTS: dict[str, Insight] = {}
LIMIT = 50


def insight(code, ar, en, why, *, perms, nature, feature="", report="", level=LOOK):
    def add(fn):
        INSIGHTS[code] = Insight(code, ar, en, *why, fn, perms if isinstance(perms, tuple) else (perms,), nature, feature, report, level)
        return fn
    return add


def last(ctx: Ctx, days: int, *, skip=0) -> Ctx:
    """The `days` complete days that ended `skip` days before today."""
    end = business_date() - timedelta(days=1 + skip)
    return replace(ctx, d_from=end - timedelta(days=days - 1), d_to=end)


def once(ctx: Ctx, key, work):
    """Several findings start from the same figures: work them out once for each request."""
    kept = ctx.__dict__.setdefault("_kept", {})
    if key not in kept:
        kept[key] = work()
    return kept[key]


def median(values):
    v = sorted(values)
    n = len(v)
    return ZERO if not n else (v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2)


NAME, SKU = sales.NAME("المنتج", "Product"), sales.SKU
VIEW = "inventory.view"

# ---------- what to buy ----------
WINDOW, COVER_DAYS, LEAD = 56, 14, 7      # days of sales looked at, days an order should last, lead time when none is known
Z = D("1.65")                             # about 95% of the time the safety stock is enough


def daily_sales(ctx: Ctx) -> dict[int, list]:
    """product → pieces sold less returned, one figure per day of the period; a product that arrived ten days ago has ten figures"""
    from django.db.models.functions import TruncDate
    out = defaultdict(lambda: [ZERO] * ctx.length)
    q = stock.moves(ctx).filter(kind__in=["sale", "return"]).order_by().annotate(day=TruncDate("created_at")).values_list("product_id", "day").annotate(q=Sum("qty"))
    for p, day, qty in q:
        out[p][min(max((day - ctx.d_from).days, 0), ctx.length - 1)] -= qty      # after midnight still belongs to the last day
    first = dict(StockMove.objects.filter(ctx.at(), among(out, "product_id"), qty__gt=0).order_by().values_list("product_id").annotate(m=Min("created_at")))
    return {p: days[min(max((business_date(first[p]) - ctx.d_from).days, 0), ctx.length - 1):] if p in first else days for p, days in out.items()}


def reorder(ctx: Ctx) -> list[dict]:
    """What to order now. order point = pace × lead time + safety stock (1.65 × the pace's daily spread × √lead time), never under the product's own reorder level.
    Suggested = enough for the lead time, two weeks and the safety stock, less what is on hand and on order; up to its maximum; in whole buying packs."""
    from apps.reporting.buying import performance
    sold = once(ctx, "pace", lambda: daily_sales(last(ctx, WINDOW)))
    leads = {r["supplier_id"]: r["lead_days"] for r in performance(last(ctx, 365)) if r["lead_days"] is not None}
    have = dict(stock.levels(ctx).filter(stock.SELLABLE).order_by().values_list("product_id").annotate(q=Sum(F("qty") - F("reserved"))))
    coming = defaultdict(lambda: ZERO)
    for p, wanted, got in PurchaseOrderLine.objects.filter(ctx.branch("order__branch"), order__status__in=["submitted", "approved", "partial"]).values_list("product_id", F("qty") * F("unit_factor"), "received"):
        coming[p] += max(wanted - got, ZERO)
    for p, q in PurchaseRequestLine.objects.filter(ctx.branch("request__branch"), request__status__in=["requested", "approved"]).values_list("product_id", "qty"):
        coming[p] += q          # already asked for: suggesting it again would order it twice
    packs = {}
    for u in ProductUnit.objects.filter(for_purchase=True, is_active=True).select_related("unit").order_by("factor"):
        packs.setdefault(u.product_id, u)
    out = []
    q = (Product.objects.filter(ctx.goods(""), is_active=True, kind="retail").filter(Q(id__in=sold) | Q(reorder_level__isnull=False) if len(sold) <= 3000 else Q()).exclude(type__in=Product.NOT_STOCKED).select_related("default_supplier", "base_unit"))
    for p in q:
        days = sold.get(p.id, [])
        n = max(len(days), 1)
        pace = max(sum(days, ZERO) / n, ZERO)
        spread = (sum(((x - pace) ** 2 for x in days), ZERO) / n).sqrt()
        lead = D(str(max(leads.get(p.default_supplier_id, LEAD), 1)))
        safety = Z * spread * lead.sqrt()
        on, due = have.get(p.id, ZERO), coming[p.id]
        point = max(pace * lead + safety, p.reorder_level or ZERO)
        if on + due > point or not (pace or p.reorder_level is not None):
            continue
        target = max(pace * (lead + COVER_DAYS) + safety, point)
        if p.max_stock is not None:
            target = min(target, p.max_stock) if p.max_stock > 0 else target
        want = target - on - due
        pack = packs.get(p.id)
        step = pack.factor if pack else (D(1) if p.base_unit_id is None or p.base_unit.decimals == 0 else D("0.001"))
        want = (want / step).to_integral_value(ROUND_CEILING) * step
        if want <= 0:
            continue
        out.append({"_key": p.id, "name": name(p.name_ar, p.name_en), "sku": p.sku, "on_hand": on, "coming": due, "pace": pace.quantize(D("0.01")), "lead": int(lead.to_integral_value(ROUND_CEILING)),
                    "cover": int(on / pace) if pace else None, "suggested": want, "pack": f"{qty_text(want / step)} × {pack.unit.name_ar}" if pack else "",
                    "supplier": p.default_supplier.name if p.default_supplier_id else "", "supplier_id": p.default_supplier_id})
    return sorted(out, key=lambda r: (r["cover"] is None, r["cover"] or 0, r["name"][0]))


@insight("reorder", "اطلب الآن", "Order now", (
    "محسوب من مبيعات آخر 8 أسابيع ومدة توريد المورد ومخزون أمان. الكمية تكفي مدة التوريد وأسبوعين، بعد خصم الموجود وما في الطريق.",
    "From the last 8 weeks' sales, the supplier's delivery time and a safety stock. The quantity covers the delivery time and two weeks, less what is on hand and on order."),
    perms=VIEW, nature=SUGGESTION, report="stock_low", level=URGENT)
def reorder_now(ctx):
    rows = reorder(ctx)
    return Findings([NAME, SKU, Col("on_hand", "qty", "المتاح", "Available"), Col("coming", "qty", "في الطريق أو مطلوب", "Coming or requested"), Col("pace", "qty", "البيع في اليوم", "Sold per day"),
                     Col("cover", "int", "يكفي (يوم)", "Days left"), Col("suggested", "qty", "الكمية المقترحة", "Suggested quantity"), Col("pack", "text", "عبوات", "Packs"),
                     Col("supplier", "text", "المورد", "Supplier")], rows, URGENT if any(r["cover"] is not None and r["cover"] <= r["lead"] for r in rows) else LOOK)


@insight("slow", "بضاعة بطيئة أو راكدة", "Slow and dead stock", (
    "لم تُبع في آخر 90 يومًا، أو يكفي الموجود منها أكثر من 90 يومًا. الأعلى قيمة أولًا.", "Not sold in the last 90 days, or enough on hand for more than 90 days. Highest value first."),
    perms=VIEW, nature=INDICATOR, report="stock_slow")
def slow(ctx):
    span = last(ctx, 90)
    all_ = stock.speed(span)
    rows = [r | {"state": ("راكد", "Dead")} for r in stock.dead_rows(span, all_)] + [r | {"state": ("بطيء", "Slow")} for r in stock.slow_rows(span, all_)]
    rows.sort(key=lambda r: -r["value"])
    return Findings([NAME, SKU, Col("state", "name", "الحالة", "State"), stock.ON_HAND, stock.SOLD, stock.COVER, stock.LAST_SALE, stock.VALUE], rows)


@insight("expiry", "بضاعة قد تنتهي قبل بيعها", "Goods that may expire unsold", (
    "الأقرب انتهاءً يُباع أولًا بمتوسط بيع آخر 8 أسابيع. الظاهر هنا هو ما سيتبقى يوم انتهائه: فكّر في عرض أو نقل لفرع آخر.",
    "Assuming the earliest to expire is sold first at the last 8 weeks' pace, this is what would be left on its last day. Consider an offer, or moving it to another branch."),
    perms=VIEW, nature=PREDICTION, feature="expiry", report="expiry_near", level=URGENT)
def expiry(ctx):
    today, sold = business_date(), once(ctx, "pace", lambda: daily_sales(last(ctx, WINDOW)))
    pace = {p: max(sum(v, ZERO) / len(v), ZERO) for p, v in sold.items()}
    rows, used = [], defaultdict(lambda: ZERO)
    q = (BatchLevel.objects.filter(ctx.at("level__"), qty__gt=0, batch__expires_on__gte=today, batch__expires_on__lte=today + timedelta(days=180), batch__status="active")
         .order_by().values("batch_id", "batch__number", "batch__expires_on", "level__product_id").annotate(q=Sum("qty"), v=Sum(F("qty") * F("level__avg_cost"), output_field=sales.NUM)).order_by("batch__expires_on", "batch_id"))
    names = stock.product_names({r["level__product_id"] for r in q})
    for r in q:
        p, days = r["level__product_id"], (r["batch__expires_on"] - today).days + 1
        can = max(pace.get(p, ZERO) * days - used[p], ZERO)
        going = min(can, r["q"])
        used[p] += going
        left = (r["q"] - going).quantize(D("0.001"))
        if left >= 1 or left and left == r["q"]:
            rows.append(names[p] | {"batch": r["batch__number"], "expires": r["batch__expires_on"], "left": days - 1, "on_hand": r["q"], "risk": left, "value": r["v"] * left / r["q"]})
    return Findings([NAME, SKU, Col("batch", "text", "التشغيلة", "Batch"), Col("expires", "date", "الانتهاء", "Expires"), Col("left", "int", "باقي (يوم)", "Days left"), stock.ON_HAND,
                     Col("risk", "qty", "قد يتبقى", "May be left"), Col("value", "money", "قيمته بالتكلفة", "Its cost", cost=True)], rows, URGENT if any(r["left"] <= 14 for r in rows) else LOOK)


@insight("cost_up", "أسعار شراء زادت", "Purchase prices that went up", (
    "آخر استلام لنفس المنتج زاد 5% أو أكثر عن السابق خلال 60 يومًا. راجع سعر البيع أو المورد.", "The latest receipt of the product cost at least 5% more than the one before, in the last 60 days. Review the selling price or the supplier."),
    perms=BUY, nature=FACT, report="purchase_prices")
def cost_up(ctx):
    from apps.reporting.buying import price_steps
    seen, rows = set(), []
    for r in price_steps(replace(last(ctx, 60), d_to=business_date())):         # newest first
        if r["_key"] not in seen:
            seen.add(r["_key"])
            if r["change"] and r["change"] >= 5:
                rows.append(r)
    rows.sort(key=lambda r: (r["margin"] is None, r["margin"] or 0))
    return Findings([NAME, SKU, Col("supplier", "text", "المورد", "Supplier"), Col("day", "date", "الاستلام", "Received on"), Col("was", "money", "كان", "Was"), Col("now", "money", "أصبح", "Now"),
                     Col("change", "percent", "الزيادة", "Increase"), Col("price", "money", "سعر البيع", "Selling price"), Col("margin", "percent", "الهامش الآن", "Margin now")], rows,
                    URGENT if any(r["margin"] is not None and r["margin"] <= 0 for r in rows) else LOOK)


# ---------- people at the till ----------
MIN_INVOICES, PEERS = 20, 3


def unusual(rates: dict[int, D], own: dict[int, D], floor: D) -> dict[int, tuple[D, str]]:
    """Whose rate stands out: at least twice the usual, over the floor, and further from it than three spreads of the group (median absolute deviation).
    With fewer than three people to compare, each person is held against their own earlier rate."""
    out = {}
    for who, rate in rates.items():
        others = [r for w, r in rates.items() if w != who]
        if len(rates) >= PEERS:
            usual = median(others)
            spread = median([abs(r - usual) for r in others]) * D("1.4826")
            basis = "others"
        elif who in own:
            usual, spread, basis = own[who], ZERO, "self"
        else:
            continue
        if rate >= floor and rate >= usual * 2 and rate > usual + 3 * spread:
            out[who] = (usual, basis)
    return out


def till_rates(ctx: Ctx) -> dict[str, dict[int, D]]:
    """Per person who issued at least 20 invoices: discount by hand as a share of price, returns they made as a share of what they sold."""
    sold = InvoiceLine.objects.exclude(kind="giftcard").filter(ctx.branch("invoice__branch"), invoice__business_date__gte=ctx.d_from, invoice__business_date__lte=ctx.d_to, redeemed_package__isnull=True)
    agg = {r["invoice__issued_by"]: r for r in sold.order_by().values("invoice__issued_by").annotate(n=Count("invoice", distinct=True), t=Sum("line_total"), d=Sum("discount"))}
    offers = defaultdict(lambda: ZERO)
    for who, promos in sold.exclude(promotions=[]).values_list("invoice__issued_by", "promotions").iterator():
        offers[who] += sum((D(str(p["amount"])) for p in promos), ZERO)         # an offer is the shop's decision, not the cashier's
    coupon = dict(sold.filter(invoice__coupon__isnull=False).order_by().values_list("invoice__issued_by").annotate(d=Sum("discount")))
    backs = {r["issued_by"]: r for r in CreditNote.objects.filter(ctx.branch("invoice__branch"), business_date__gte=ctx.d_from, business_date__lte=ctx.d_to).order_by().values("issued_by").annotate(t=Sum("total"), n=Count("id"))}
    out = {"discount": {}, "returns": {}, "by_hand": {}, "returned": {}, "times": {}, "invoices": {}}
    for who, r in agg.items():
        if r["n"] < MIN_INVOICES:
            continue
        hand = max(r["d"] - max(offers[who], ZERO) - max(coupon.get(who, ZERO), ZERO), ZERO)
        back = backs.get(who, {"t": ZERO, "n": 0})
        out["invoices"][who], out["by_hand"][who], out["returned"][who], out["times"][who] = r["n"], hand, back["t"], back["n"]
        out["discount"][who] = percent(hand, r["t"] + r["d"]) or ZERO
        out["returns"][who] = percent(back["t"], r["t"]) or ZERO
    return out


def people(ids) -> dict[int, str]:
    from apps.identity.models import User
    return {u.id: u.full_name for u in User.objects.filter(id__in=ids)}


WHO = Col("cashier", "text", "الموظف", "Cashier")
BASIS = {"others": ("باقي الموظفين", "Other cashiers"), "self": ("الموظف نفسه سابقًا", "Their own past")}
TILL_WHY = ("آخر 30 يومًا، لمن أصدر 20 فاتورة على الأقل. يظهر من نسبته ضعف المعتاد أو أكثر وبعيدة عن باقي الموظفين. قد يكون لها سبب عادي، فاسأل قبل أن تحكم.",
            "The last 30 days, for people with at least 20 invoices. Shown when their rate is twice the usual or more and far from everyone else's. There may be an ordinary reason: ask before you judge.")


def _till(ctx, key, amount, floor, extra):
    now, was = once(ctx, "till", lambda: (till_rates(last(ctx, 30)), till_rates(last(ctx, 90, skip=30))))
    odd = unusual(now[key], was[key], floor)
    who = people(odd)
    rows = [{"cashier": who[w], "invoices": now["invoices"][w], "amount": now[amount][w], "times": now["times"][w], "rate": now[key][w], "usual": usual, "basis": BASIS[basis]} for w, (usual, basis) in odd.items()]
    rows.sort(key=lambda r: -r["rate"])
    return Findings([WHO, Col("invoices", "int", "الفواتير", "Invoices"), *extra, Col("rate", "percent", "النسبة", "Rate"), Col("usual", "percent", "المعتاد", "Usual"), Col("basis", "name", "مقارنة بـ", "Compared with")], rows)


TILL = ("cash.variance.approve", COST)


@insight("discounts", "خصومات أعلى من المعتاد", "Unusual discounts", TILL_WHY, perms=TILL, nature=INDICATOR, report="discounts")
def odd_discounts(ctx):
    return _till(ctx, "discount", "by_hand", D(3), [Col("amount", "money", "خصم يدوي", "Discount by hand")])


@insight("returns", "مرتجعات أعلى من المعتاد", "Unusual returns", TILL_WHY, perms=TILL, nature=INDICATOR, report="returns")
def odd_returns(ctx):
    return _till(ctx, "returns", "returned", D(3), [Col("times", "int", "عدد المرتجعات", "Returns"), Col("amount", "money", "قيمتها", "Their value")])


@insight("drawer", "عجز متكرر في الصندوق", "Repeated drawer shortages", (
    "ثلاث ورديات بعجز أو أكثر لنفس الموظف في آخر 60 يومًا، من ورديات أغلقها أو فتحها.", "Three or more short shifts for the same person in the last 60 days, among shifts they opened."),
    perms="cash.variance.approve", nature=FACT)
def drawer(ctx):
    span = last(ctx, 60)
    q = CashSession.objects.filter(ctx.branch(), status="closed", closed_at__gte=day_bounds(span.d_from)[0]).order_by().values("opened_by").annotate(
        n=Count("id"), short=Count("id", filter=Q(variance__lt=0)), lost=Sum("variance", filter=Q(variance__lt=0)), over=Sum("variance", filter=Q(variance__gt=0))).filter(short__gte=3)
    who = people([r["opened_by"] for r in q])
    rows = sorted(({"cashier": who[r["opened_by"]], "shifts": r["n"], "short": r["short"], "lost": -r["lost"], "over": r["over"] or ZERO} for r in q), key=lambda r: -r["lost"])
    return Findings([WHO, Col("shifts", "int", "الورديات", "Shifts"), Col("short", "int", "بعجز", "Short"), Col("lost", "money", "مجموع العجز", "Total short"), Col("over", "money", "مجموع الزيادة", "Total over")], rows)


@insight("missing", "منتجات تنقص باستمرار", "Products that keep going missing", (
    "نقصت في جردين معتمدين أو أكثر خلال 6 أشهر.", "Short in two or more approved counts within six months."), perms=VIEW, nature=FACT, feature="stocktaking", report="stock_discrepancies")
def missing(ctx):
    since = day_bounds(business_date() - timedelta(days=182))[0]
    q = (StockCountLine.objects.filter(ctx.at("count__"), count__status="approved", count__closed_at__gte=since, adjusted__lt=0).order_by().values("product_id")
         .annotate(n=Count("count", distinct=True), q=Sum("adjusted")).filter(n__gte=2))
    names, cost = stock.product_names([r["product_id"] for r in q]), {p: r["value"] / r["on_hand"] for p, r in (stock.held(ctx) if q else {}).items()}
    rows = [names[r["product_id"]] | {"times": r["n"], "short": -r["q"], "value": -r["q"] * cost[r["product_id"]] if r["product_id"] in cost else None} for r in q]
    return Findings([NAME, SKU, Col("times", "int", "عدد الجرد", "Counts"), Col("short", "qty", "النقص", "Short by"), Col("value", "money", "قيمته بالتكلفة", "Its cost", cost=True)], sorted(rows, key=lambda r: -r["short"]))


# ---------- where sales are going ----------
@insight("trend", "اتجاه المبيعات", "Sales trend", (
    "آخر 4 أسابيع كاملة مقابل الأربعة التي قبلها، لكل قسم. تظهر الأقسام التي تغيرت 20% أو أكثر.", "The last four full weeks against the four before, by category. Categories that changed by 20% or more are shown."),
    perms="pos.invoices.view", nature=INDICATOR, report="sales_by_category", level=INFO)
def trend(ctx):
    from apps.inventory.models import ProductCategory
    now, then = sales.figures(last(ctx, 28), "category"), sales.figures(last(ctx, 28, skip=28), "category")
    names, rows = {c.id: name(c.name_ar, c.name_en) for c in ProductCategory.objects.all()}, []
    whole = sum((r["net"] for r in then.values()), ZERO)
    for k in {**now, **then}:
        a, b = (now.get(k) or {"net": ZERO})["net"], (then.get(k) or {"net": ZERO})["net"]
        c = change(a, b)
        if c is not None and abs(c) >= 20 and max(a, b) * 100 >= whole:     # under 1% of sales is noise
            rows.append({"name": names.get(k, sales.OTHER), "net": a, "net_before": b, "change": c})
    rows.sort(key=lambda r: r["net"] - r["net_before"])
    a, b = sum((r["net"] for r in now.values()), ZERO), whole
    if b:
        rows.insert(0, {"name": ("كل المبيعات", "All sales"), "net": a, "net_before": b, "change": change(a, b)})
    return Findings([sales.NAME("القسم", "Category"), Col("net", "money", "آخر 4 أسابيع", "Last 4 weeks"), Col("net_before", "money", "الأربعة قبلها", "4 weeks before"), sales.CHANGE], rows, INFO)


def _two_months(ctx, dim, goods_only=False):
    """The last four full weeks and the four before them, worked out once however many findings ask."""
    return once(ctx, ("4w", dim, goods_only), lambda: tuple(sales.figures(last(ctx, 28, skip=skip), dim, goods_only) for skip in (0, 28)))


NONE = dict.fromkeys((*sales.FIELDS, "profit"), ZERO) | {"margin": None}
NOW, THEN = Col("net", "money", "آخر 4 أسابيع", "Last 4 weeks"), Col("net_before", "money", "الأربعة قبلها", "4 weeks before")


@insight("branches", "الفروع جنب بعض", "Branches side by side", (
    "صافي مبيعات كل فرع في آخر 4 أسابيع كاملة مقابل الأربعة التي قبلها. الفروع تختلف في الموقع وساعات العمل، فقارن الفرع بنفسه أولًا.",
    "Each branch's net sales in the last four full weeks against the four before. Branches differ in place and opening hours: compare each with itself first."),
    perms="pos.invoices.view", nature=INDICATOR, report="sales_by_branch", level=INFO)
def branches(ctx):
    from apps.tenancy.models import Branch
    now, then = _two_months(ctx, "branch")
    names = {b.id: name(b.name_ar, b.name_en) for b in Branch.objects.filter(id__in={*now, *then} - {None})}
    if len(names) < 2:
        return Findings([], [], INFO)
    whole = sum((r["net"] for r in now.values()), ZERO)
    rows = []
    for k, label in names.items():
        a, b = now.get(k) or NONE, then.get(k) or NONE
        rows.append({"name": label, "net": a["net"], "net_before": b["net"], "change": change(a["net"], b["net"]), "share": percent(a["net"], whole) if whole > 0 else None, "invoices": int(a["invoices"]), "margin": a["margin"]})
    return Findings([sales.NAME("الفرع", "Branch"), NOW, THEN, sales.CHANGE, sales.SHARE, sales.INVOICES, sales.MARGIN], sorted(rows, key=lambda r: -r["net"]), INFO)


@insight("products", "منتجات تغيّر بيعها", "Products selling more or less", (
    "آخر 4 أسابيع كاملة مقابل الأربعة التي قبلها. يظهر ما تغير 30% أو أكثر ويمثل 1% من المبيعات على الأقل. نفاد المخزون أو عرض سابق قد يفسر التغير.",
    "The last four full weeks against the four before. Shown when sales changed by 30% or more and are at least 1% of the whole. Running out of stock, or an earlier offer, may explain it."),
    perms="pos.invoices.view", nature=INDICATOR, report="sales_by_product", level=INFO)
def products(ctx):
    now, then = _two_months(ctx, "product", True)
    whole, rows = max(sum((r["net"] for r in x.values()), ZERO) for x in (now, then)), []
    names = stock.product_names([k for k in {**now, **then} if k])
    for k, label in names.items():
        a, b = now.get(k) or NONE, then.get(k) or NONE
        c = change(a["net"], b["net"])
        if c is not None and abs(c) >= 30 and max(a["net"], b["net"]) * 100 >= whole:
            rows.append(label | {"net": a["net"], "net_before": b["net"], "change": c, "qty": a["qty"]})
    return Findings([NAME, SKU, NOW, THEN, sales.CHANGE, sales.QTY], sorted(rows, key=lambda r: -abs(r["net"] - r["net_before"])), INFO)


@insight("margin", "منتجات ربحها قليل أو يقل", "Products earning little or less", (
    "بيعت بأقل من تكلفتها في آخر 4 أسابيع كاملة، أو نزل هامشها 5 نقاط أو أكثر عن الأربعة التي قبلها. قد يكون السبب عرضًا مقصودًا أو تكلفة مسجلة خطأ.",
    "Sold for less than they cost in the last four full weeks, or their margin fell by 5 points or more from the four before. It may be an offer you meant, or a cost entered wrongly."),
    perms=COST, nature=INDICATOR, report="profit_by_product")
def margin(ctx):
    now, then = _two_months(ctx, "product", True)
    rows, names = [], stock.product_names([k for k in now if k])
    for k, label in names.items():
        a, b = now[k], then.get(k) or NONE
        if a["margin"] is None:          # everything came back: nothing was sold
            continue
        loss = a["profit"] < 0
        fell = b["margin"] is not None and a["qty"] >= 5 and b["qty"] >= 5 and b["margin"] - a["margin"] >= 5
        if loss or fell:
            rows.append(label | {"state": ("بخسارة", "At a loss") if loss else ("هامشه نزل", "Margin fell"), "net": a["net"], "profit": a["profit"], "margin": a["margin"], "margin_before": b["margin"]})
    rows.sort(key=lambda r: r["profit"])
    return Findings([NAME, SKU, Col("state", "name", "الحالة", "State"), NOW, sales.PROFIT, sales.MARGIN, Col("margin_before", "percent", "الهامش قبلها", "Margin before", cost=True)], rows,
                    URGENT if any(r["profit"] < 0 for r in rows) else LOOK)


@insight("staff", "مبيعات الموظفين على الكاشير", "Sales by person at the till", (
    "آخر 4 أسابيع كاملة، لمن أصدر 20 فاتورة على الأقل. الأرقام تتأثر بعدد الورديات ووقتها والفرع، فلا تكفي وحدها للحكم على أحد.",
    "The last four full weeks, for people with at least 20 invoices. The figures depend on how many shifts, when and where: they are not enough to judge anyone by."),
    perms=TILL, nature=INDICATOR, report="sales_by_cashier", level=INFO)
def staff(ctx):
    now, then = _two_months(ctx, "cashier")
    rows, who = [], people([k for k, r in now.items() if k and r["invoices"] >= MIN_INVOICES])
    if len(who) < 2:
        return Findings([], [], INFO)
    for k, label in who.items():
        a, b = now[k], then.get(k) or NONE
        rows.append({"cashier": label, "invoices": int(a["invoices"]), "net": a["net"], "average": a["net"] / a["invoices"], "net_before": b["net"], "change": change(a["net"], b["net"])})
    return Findings([WHO, sales.INVOICES, NOW, Col("average", "money", "الصافي لكل فاتورة", "Net per invoice"), THEN, sales.CHANGE], sorted(rows, key=lambda r: -r["net"]), INFO)


@insight("season", "موسم قادم", "Coming season", (
    "منتجات باعت في الشهر القادم من العام الماضي مرة ونصف متوسطها الشهري أو أكثر. تحتاج سنة كاملة من المبيعات.", "Products that sold at least one and a half times their monthly average in next month of last year. Needs a full year of sales."),
    perms="pos.invoices.view", nature=PREDICTION, report="sales_monthly", level=INFO)
def season(ctx):
    today = business_date()
    start = date(today.year - 1, today.month, 1)                                    # the twelve full months before this one
    if not Invoice.objects.filter(ctx.branch(), business_date__lt=start + timedelta(days=7)).exists():
        return Findings([], [], INFO)
    year = replace(ctx, d_from=start, d_to=today.replace(day=1) - timedelta(days=1))
    nxt = date(start.year + start.month // 12, start.month % 12 + 1, 1)              # next month, last year
    end = date(nxt.year + nxt.month // 12, nxt.month % 12 + 1, 1) - timedelta(days=1)
    whole, month = sales.figures(year, "product", True), sales.figures(replace(ctx, d_from=nxt, d_to=end), "product", True)
    names, rows = stock.product_names([k for k in month if k]), []
    for k, r in month.items():
        usual = whole[k]["qty"] / 12 if k in whole else ZERO
        if k in names and usual and r["qty"] >= 10 and r["qty"] >= usual * D("1.5"):
            rows.append(names[k] | {"sold": r["qty"], "usual": usual.quantize(D("0.1")), "index": (r["qty"] / usual).quantize(D("0.1"))})
    return Findings([NAME, SKU, Col("sold", "qty", "بيع في نفس الشهر", "Sold that month"), Col("usual", "qty", "متوسط الشهر", "Monthly average"), Col("index", "qty", "ضعف المتوسط", "Times the average")],
                    sorted(rows, key=lambda r: -r["index"]), INFO)


# ---------- bought together ----------
BASKETS, TOGETHER = 20000, 5


def pairs(ctx: Ctx, product_id: int | None = None, days: int = 180) -> list[dict]:
    """Two products on the same invoice, among the latest 20,000 invoices of the period with at least two.
    support = share of invoices with both · confidence = of those who bought the first, how many took the second ·
    lift = how much more often than chance; one means no link."""
    span = last(ctx, days)
    invoices = Invoice.objects.filter(ctx.branch(), business_date__gte=span.d_from, business_date__lte=span.d_to)
    if product_id:
        invoices = invoices.filter(lines__product_id=product_id).distinct()
    ids = list(invoices.order_by("-id").values_list("id", flat=True)[:BASKETS])
    baskets = defaultdict(set)
    for i, p in InvoiceLine.objects.filter(invoice_id__in=ids, kind="product", product__isnull=False).values_list("invoice_id", "product_id"):
        baskets[i].add(p)
    alone, both = defaultdict(int), defaultdict(int)
    for b in baskets.values():
        for p in b:
            alone[p] += 1
        for pair in combinations(sorted(b)[:40], 2):
            if product_id is None or product_id in pair:
                both[pair] += 1
    n = len(baskets)
    if product_id:         # chance is measured against every invoice, not only those with this product
        others = {p for pair in both for p in pair}
        everyone = Invoice.objects.filter(ctx.branch(), business_date__gte=span.d_from, business_date__lte=span.d_to, lines__kind="product")
        n = everyone.values("id").distinct().count()
        alone = dict(InvoiceLine.objects.filter(invoice__in=everyone.values("id"), kind="product", product_id__in=others).order_by().values_list("product_id").annotate(c=Count("invoice", distinct=True)))
    out = []
    for (a, b), c in both.items():
        if c < TOGETHER:
            continue
        lift = D(c) * n / (alone[a] * alone[b])
        if lift < D("1.2"):
            continue
        if b == product_id or product_id is None and alone[a] > alone[b]:       # start from the one that leads to the other more often
            a, b = b, a
        out.append({"a": a, "b": b, "times": c, "support": percent(c, n), "confidence": percent(c, alone[a]), "lift": lift.quantize(D("0.1"))})
    return sorted(out, key=lambda r: (-r["times"] * r["lift"], r["a"]))


@insight("together", "منتجات تُشترى معًا", "Bought together", (
    "من فواتير آخر 6 أشهر. «معًا» عدد الفواتير التي جمعتهما، و«مرات أكثر من الصدفة» قوة العلاقة. تفيد في ترتيب الرفوف والعروض واقتراح منتج للعميل.",
    "From the last six months' invoices. “Together” counts invoices with both; “times chance” is how strong the link is. Useful for shelves, offers and what to suggest to a customer."),
    perms="pos.invoices.view", nature=INDICATOR, level=INFO)
def together(ctx):
    found = pairs(ctx)
    names = stock.product_names({x for r in found[:LIMIT] for x in (r["a"], r["b"])})
    return Findings([Col("name", "name", "من اشترى", "Whoever bought"), Col("other", "name", "اشترى أيضًا", "Also bought"), Col("times", "int", "معًا", "Together"), Col("confidence", "percent", "نسبة من أخذ الاثنين", "Took both"),
                     Col("lift", "qty", "مرات أكثر من الصدفة", "Times chance")],
                    [r | {"name": names[r["a"]]["name"], "other": names[r["b"]]["name"]} for r in found[:LIMIT]], INFO, max(len(found) - LIMIT, 0))
