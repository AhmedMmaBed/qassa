"""What a shop sees first when it opens one of its sections: a few figures and short lists, each leading to the page it comes from.

Every figure has its own permission, the one of that page, and is left out for a member who lacks it: a summary never shows what its page
would refuse. One request answers for one section only. Adding one: write a function that takes a Ctx and decorate it with @figure (a value,
or None to leave it out) or @listing (a Table whose first rows are shown)."""
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Exists, OuterRef, Q, Sum
from django.utils import timezone

from apps.core.dates import business_date
from apps.reporting import buying, finance, insights, sales, stock
from apps.reporting.core import BUY, COST, REPORTS, ZERO, Col, Ctx, Table, name
from apps.reporting.insights import last, once
from apps.reporting.stock import SELLABLE

SECTIONS = ("sales", "till", "stock", "buying", "customers", "staff", "books", "setup")
FIRST = 5
BOOKS = "accounting.view"
CASH = ("cash.variance.approve", BOOKS, "accounting.journal.post")      # those who see the safes on the treasury page


@dataclass(frozen=True)
class Item:
    section: str
    code: str
    ar: str
    en: str
    fn: object
    perms: tuple[str, ...]
    to: str                       # the page behind it
    type: str = ""                # of a figure; empty for a list
    feature: str = ""
    whole_company: bool = False
    all_branches: bool = False    # not kept by branch: the same for every branch, and the screen says so
    look: str = "table"           # of a list: table | days | bars | checks


ITEMS: dict[str, list[Item]] = {s: [] for s in SECTIONS}


def _add(section, code, ar, en, perms, to, **kw):
    def add(fn):
        ITEMS[section].append(Item(section, code, ar, en, fn, perms if isinstance(perms, tuple) else (perms,), to, **kw))
        return fn
    return add


def figure(section, code, ar, en, type, *, perms, to, **kw):
    return _add(section, code, ar, en, perms, to, type=type, **kw)


def listing(section, code, ar, en, *, perms, to, **kw):
    return _add(section, code, ar, en, perms, to, **kw)


@dataclass
class Beside:
    """A figure and the one it is read against."""
    value: object
    was: object
    ar: str
    en: str


def today(ctx: Ctx) -> Ctx:
    d = business_date()
    return replace(ctx, d_from=d, d_to=d)


def month(ctx: Ctx) -> Ctx:
    d = business_date()
    return replace(ctx, d_from=d.replace(day=1), d_to=d)


# ---------- sales ----------
VIEW = "pos.invoices.view"


def _day(ctx):
    return once(ctx, "day", lambda: REPORTS["sales_daily"].fn(today(ctx), ""))


@figure("sales", "today", "صافي مبيعات اليوم", "Net sales today", "money", perms=VIEW, to="/invoices")
def sales_today(ctx):
    d = business_date() - timedelta(days=7)
    return Beside(_day(ctx).totals["net"], sales.sold_figures(replace(ctx, d_from=d, d_to=d))["net"], "نفس اليوم الأسبوع الماضي (اليوم كله)", "Same day last week (the whole day)")


@figure("sales", "invoices", "عدد الفواتير اليوم", "Invoices today", "int", perms=VIEW, to="/invoices")
def invoices(ctx):
    return _day(ctx).totals["invoices"]


@figure("sales", "basket", "متوسط الفاتورة", "Average basket", "money", perms=VIEW, to="/invoices")
def basket(ctx):
    return next(v for c, v in _day(ctx).facts if c.key == "basket") or ZERO


@figure("sales", "returns", "مرتجعات اليوم", "Returns today", "money", perms=VIEW, to="/invoices")
def returns(ctx):
    return _day(ctx).totals["returns"]


@listing("sales", "week", "صافي المبيعات آخر 7 أيام", "Net sales, last 7 days", perms=VIEW, to="/reports", look="days")
def week(ctx):
    end = business_date()
    got = sales.figures(replace(ctx, d_from=end - timedelta(days=6), d_to=end), "day")
    days = [end - timedelta(days=n) for n in range(6, -1, -1)]
    return Table([Col("day", "date", "اليوم", "Day"), sales.NET], [{"day": d, "net": got[d]["net"] if d in got else ZERO} for d in days])


def _owed(ctx):
    return once(ctx, "owed", lambda: REPORTS["receivables"].fn(ctx, ""))


@listing("sales", "unpaid", "فواتير آجلة غير محصّلة", "Unpaid credit invoices", perms=REPORTS["receivables"].perms, to="/invoices")
def unpaid(ctx):
    t = _owed(ctx)
    keep = ("customer", "invoices", "amount", "oldest")
    return Table([c for c in t.cols if c.key in keep], t.rows, {k: v for k, v in t.totals.items() if k in ("invoices", "amount")})


# ---------- products and stock ----------
STOCK = "inventory.view"


@figure("stock", "value", "قيمة المخزون بالتكلفة", "Stock value at cost", "money", perms=COST, to="/inventory")
def value(ctx):
    return stock.levels(ctx).aggregate(v=Sum("value"))["v"] or ZERO


@figure("stock", "out", "منتجات نفدت", "Out of stock", "int", perms=STOCK, to="/inventory")
def out(ctx):
    """Goods that were kept here and of which nothing can be sold now."""
    from apps.inventory.models import Product
    return (stock.levels(ctx).filter(product__is_active=True, product__kind="retail").exclude(product__type__in=Product.NOT_STOCKED).order_by().values("product_id")
            .annotate(q=Sum("qty", filter=SELLABLE)).filter(Q(q__lte=0) | Q(q=None)).count())


@figure("stock", "low", "وصلت حد إعادة الطلب", "At their reorder level", "int", perms=STOCK, to="/inventory")
def low(ctx):
    return len(stock.low_rows(ctx))


@figure("stock", "expiry", "تنتهي خلال 30 يومًا", "Expire within 30 days", "int", perms=STOCK, to="/stock", feature="expiry")
def expiry(ctx):
    d = business_date()
    return stock._batches(ctx, Q(batch__expires_on__gte=d, batch__expires_on__lte=d + timedelta(days=30))).order_by().values("level__product_id").distinct().count()


@listing("stock", "best", "الأكثر مبيعًا آخر 30 يومًا", "Best sellers, last 30 days", perms=STOCK, to="/products")
def best(ctx):
    sold = sorted(((p, r["sold"]) for p, r in stock.sold(last(ctx, 30)).items() if r["sold"] > 0), key=lambda x: (-x[1], x[0]))
    names = stock.product_names([p for p, _ in sold[:FIRST]])
    return Table([stock.NAME("المنتج", "Product"), stock.SOLD], [names[p] | {"sold": q} for p, q in sold[:FIRST] if p in names])


@listing("stock", "dead", "بضاعة راكدة (لم تُبع منذ 90 يومًا)", "Dead stock (none sold in 90 days)", perms=STOCK, to="/inventory")
def dead(ctx):
    return Table([stock.NAME("المنتج", "Product"), stock.ON_HAND, stock.LAST_SALE, stock.VALUE], stock.dead_rows(last(ctx, 90)))


# ---------- purchases and suppliers ----------
PAGE = "/supplier-accounts"


@figure("buying", "month", "مشتريات الشهر", "Purchases this month", "money", perms=BUY, to="/purchasing")
def purchases(ctx):
    return buying.purchases(month(ctx)).totals["net"]


def _bills(ctx):
    from apps.inventory.services import purchasing
    return once(ctx, "bills", lambda: purchasing.payables(branch_ids=ctx.branch_ids)["suppliers"])


@figure("buying", "owed", "المستحق للموردين", "Owed to suppliers", "money", perms=BUY, to=PAGE)
def owed(ctx):
    return sum((Decimal(s["total"]) for s in _bills(ctx)), ZERO)


@figure("buying", "late", "المتأخر سداده", "Overdue", "money", perms=BUY, to=PAGE)
def late(ctx):
    return sum((Decimal(b["balance"]) for s in _bills(ctx) for b in s["bills"] if b["overdue_days"]), ZERO)


@figure("buying", "orders", "أوامر شراء لم تصل", "Orders not yet received", "int", perms=BUY, to="/purchasing", feature="purchase_orders")
def orders(ctx):
    from apps.inventory.models import PurchaseOrder
    return PurchaseOrder.objects.filter(ctx.branch(), status__in=buying.OPEN).count()


@listing("buying", "due", "أقرب فواتير للسداد", "Bills to pay next", perms=BUY, to=PAGE)
def due(ctx):
    rows = [{"supplier": s["supplier"], "number": b["number"], "due": b["due_date"] or b["bill_date"], "amount": Decimal(b["balance"])} for s in _bills(ctx) for b in s["bills"]]
    return Table([buying.SUPPLIER, Col("number", "text", "الفاتورة", "Bill"), Col("due", "date", "الاستحقاق", "Due"), Col("amount", "money", "المتبقي", "Left to pay")],
                 sorted(rows, key=lambda r: (r["due"], r["number"])))


@listing("buying", "dearer", "منتجات زاد سعر شرائها", "Purchase prices that went up", perms=BUY, to="/purchasing")
def dearer(ctx):
    f = insights.cost_up(ctx)
    keep = ("name", "supplier", "was", "now", "change")
    return Table([c for c in f.cols if c.key in keep], sorted(f.rows, key=lambda r: -r["change"]))


# ---------- customers ----------
@figure("customers", "new", "عملاء جدد هذا الشهر", "New customers this month", "int", perms="customers.view", to="/customers", all_branches=True)
def new(ctx):
    from apps.core.dates import day_bounds
    from apps.customers.models import Customer
    return Customer.objects.filter(merged_into=None, is_active=True, created_at__gte=day_bounds(month(ctx).d_from)[0]).count()


@figure("customers", "again", "عملاء عادوا للشراء هذا الشهر", "Customers who came back this month", "int", perms="customers.view", to="/customers")
def again(ctx):
    """Bought this month, and had bought before that purchase."""
    from apps.pos.models import Invoice
    m = month(ctx)
    before = Invoice.objects.filter(customer_id=OuterRef("customer_id"), id__lt=OuterRef("id"))
    return Invoice.objects.filter(m.branch(), Exists(before), customer__isnull=False, business_date__gte=m.d_from, business_date__lte=m.d_to).order_by().aggregate(n=Count("customer", distinct=True))["n"]


@figure("customers", "offers", "عروض سارية", "Offers running", "int", perms="catalog.view", to="/promotions", feature="promotions")
def offers(ctx):
    from apps.loyalty.models import Promotion
    d = timezone.localdate()
    q = Promotion.objects.filter(is_active=True).filter(Q(valid_from=None) | Q(valid_from__lte=d)).filter(Q(valid_to=None) | Q(valid_to__gte=d))
    return sum(1 for b in q.values_list("branches", flat=True) if ctx.branch_ids is None or not b or set(b) & set(ctx.branch_ids))


@figure("customers", "gifts", "رصيد كروت الهدايا", "Gift card balances", "money", perms="pos.giftcards.manage", to="/gift-cards", feature="gift_cards", all_branches=True)
def gifts(ctx):
    from apps.pos.models import GiftCard
    return GiftCard.objects.aggregate(s=Sum("entries__amount"))["s"] or ZERO


@listing("customers", "top", "الأكثر شراءً هذا الشهر", "Top customers this month", perms="customers.view", to="/customers", look="bars")
def top(ctx):
    from apps.customers.models import Customer
    got = sorted(((k, r) for k, r in sales.figures(month(ctx), "customer").items() if k and r["net"] > 0), key=lambda x: (-x[1]["net"], x[0]))[:FIRST]
    names = {c.id: c.company_name or c.full_name for c in Customer.objects.filter(id__in=[k for k, _ in got])}
    return Table([Col("name", "text", "العميل", "Customer"), sales.NET], [{"name": names.get(k, ""), "net": r["net"]} for k, r in got])


@listing("customers", "ratings", "آخر التقييمات", "Latest ratings", perms="customers.view", to="/feedback")
def ratings(ctx):
    from apps.notifications.models import Feedback
    q = Feedback.objects.filter(ctx.branch(), rating__isnull=False).select_related("customer").order_by("-rated_at")[:FIRST]
    return Table([Col("name", "text", "العميل", "Customer"), Col("rating", "int", "من 5", "Out of 5"), Col("comment", "text", "التعليق", "Comment"), Col("at", "time", "الوقت", "Time")],
                 [{"name": f.customer.full_name, "rating": f.rating, "comment": f.comment, "at": f.rated_at} for f in q])


# ---------- staff ----------
def _staff(ctx):
    from apps.staff.models import StaffBranch, StaffMember
    q = StaffMember.objects.all()
    return q if ctx.branch_ids is None else q.filter(id__in=StaffBranch.objects.filter(branch_id__in=ctx.branch_ids).values("staff_id"))


@figure("staff", "sold", "صافي مبيعات الموظفين هذا الشهر", "Net sales by staff this month", "money", perms=VIEW, to="/reports")
def staff_sold(ctx):
    return sales.sold_figures(month(ctx))["net"]


@figure("staff", "commissions", "عمولات مستحقة", "Commissions owed", "money", perms="commission.view.all", to="/commissions")
def commissions(ctx):
    from apps.staff.models import CommissionEntry
    return CommissionEntry.objects.filter(staff__in=_staff(ctx)).aggregate(s=Sum("amount"))["s"] or ZERO


@figure("staff", "count", "عدد الموظفين", "Employees", "int", perms="staff.view", to="/staff")
def staff_count(ctx):
    return _staff(ctx).filter(is_active=True).count()


@listing("staff", "ranking", "المبيعات بالموظف هذا الشهر", "Sales by employee this month", perms=VIEW, to="/reports", look="bars")
def ranking(ctx):
    from apps.identity.models import User
    got = sorted(((k, r) for k, r in sales.figures(month(ctx), "cashier").items() if k), key=lambda x: (-x[1]["net"], x[0]))
    names = dict(User.objects.filter(id__in=[k for k, _ in got]).values_list("id", "full_name"))
    return Table([Col("name", "text", "الموظف", "Employee"), sales.INVOICES, sales.NET], [{"name": names.get(k, ""), "invoices": r["invoices"], "net": r["net"]} for k, r in got])


# ---------- accounts ----------
@figure("books", "profit", "صافي ربح الشهر", "Net profit this month", "money", perms=COST, to="/accounting/statements")
def profit(ctx):
    from apps.accounting.services.finance import profit_summary
    m = month(ctx)
    return Decimal(profit_summary(m.d_from, m.d_to, m.branch_ids)["profit"]["net"])


def _spent(ctx):
    return once(ctx, "spent", lambda: finance.expenses(month(ctx)))


@figure("books", "expenses", "مصروفات الشهر", "Expenses this month", "money", perms=BOOKS, to="/accounting/expenses")
def spent(ctx):
    return _spent(ctx).totals["amount"]


@figure("books", "cash", "الكاش في الأدراج والخزن", "Cash in drawers and safes", "money", perms=CASH, to="/treasury")
def cash(ctx):
    """As the treasury page adds up: each drawer, each branch's safe and petty cash, and the main safe for those who see the whole company."""
    from apps.accounting.services import treasury
    from apps.tenancy.models import Branch, LegalEntity
    q, t = Branch.objects.filter(ctx.branch("id"), is_active=True), ZERO
    for b, e in q.values_list("id", "legal_entity_id"):
        t += treasury.drawer_holds(b) if not treasury.CashSession.objects.filter(branch_id=b).exists() else sum((treasury.drawer_holds(b, r) for r in treasury.drawers(b)), ZERO)
        t += treasury.balance(e, "safe", b) + treasury.balance(e, "petty", b)
    if ctx.branch_ids is None:
        t += sum((treasury.balance(e, "safe") for e in LegalEntity.objects.values_list("id", flat=True)), ZERO)
    return t


@figure("books", "bank", "رصيد البنك", "Bank balance", "money", perms=CASH, to="/treasury", whole_company=True, all_branches=True)
def bank(ctx):
    from apps.accounting.services import treasury
    from apps.tenancy.models import LegalEntity
    return sum((treasury.balance(e, "bank") for e in LegalEntity.objects.values_list("id", flat=True)), ZERO)


@figure("books", "to_us", "لك عند العملاء", "Customers owe you", "money", perms=REPORTS["receivables"].perms, to="/reports/retail?r=receivables")
def to_us(ctx):
    return _owed(ctx).totals["amount"]


@figure("books", "by_us", "عليك للموردين", "You owe suppliers", "money", perms=REPORTS["payables"].perms, to=PAGE, whole_company=True)
def by_us(ctx):
    return owed(ctx)


@listing("books", "by_kind", "مصروفات الشهر حسب النوع", "This month's expenses by kind", perms=BOOKS, to="/accounting/expenses", look="bars")
def by_kind(ctx):
    t = _spent(ctx)
    return Table([c for c in t.cols if c.key in ("name", "amount")], [r for r in t.rows if r["amount"] > 0])


@listing("books", "checks", "مراجعة قبل إقفال أقدم شهر مفتوح", "To review before closing the oldest open month", perms="accounting.period.close", to="/accounting/periods",
         whole_company=True, all_branches=True, look="checks")
def checks(ctx):
    from apps.accounting.models import FiscalPeriod
    from apps.accounting.services.closing import checklist
    rows, seen = [], set()
    for p in FiscalPeriod.objects.filter(status="open", start_date__lte=business_date()).select_related("legal_entity").order_by("start_date"):
        if p.legal_entity_id not in seen:
            seen.add(p.legal_entity_id)
            rows += [{"month": p.start_date, "code": f["code"], "role": f.get("role", ""), "count": f["count"], "level": f["level"]} for f in checklist(p) if f["level"] != "info"]
    return Table([Col("month", "date", "الشهر", "Month"), Col("code", "text", "", ""), Col("role", "text", "", ""), Col("count", "int", "العدد", "Count"), Col("level", "text", "", "")], rows)


# ---------- the till ----------
@figure("till", "offline", "إيصالات بدون إنترنت تنتظر المراجعة", "Offline receipts to review", "int", perms=VIEW, to="/offline-receipts")
def offline_waiting(ctx):
    from apps.pos.models import OfflineSale
    return OfflineSale.objects.filter(ctx.branch("device__branch"), status__in=("review", "conflict")).count()


@listing("till", "drawers", "الأدراج المفتوحة", "Open drawers", perms=("cash.session.open", "cash.variance.approve", "accounting.journal.post"), to="/cash")
def drawers(ctx):
    """Who has one open and since when. Not what it should hold: the shift is counted without knowing that."""
    from apps.pos.models import CashSession
    q = CashSession.objects.filter(ctx.branch(), status="open").select_related("branch", "register", "opened_by").order_by("opened_at")
    return Table([Col("branch", "name", "الفرع", "Branch"), Col("register", "text", "الكاشير", "Register"), Col("by", "text", "فتحه", "Opened by"), Col("at", "time", "منذ", "Since")],
                 [{"branch": name(s.branch.name_ar, s.branch.name_en), "register": s.register.name if s.register_id else "", "by": s.opened_by.full_name, "at": s.opened_at} for s in q])


# ---------- settings ----------
@figure("setup", "subscription", "نهاية فترة الاشتراك الحالية", "Current subscription period ends", "date", perms="org.manage", to="/subscription", all_branches=True)
def subscription(ctx):
    from apps.platform.models import Subscription
    from apps.tenancy.context import get_tenant_id
    return Subscription.objects.filter(tenant_id=get_tenant_id()).values_list("current_period_end", flat=True).first()


@listing("setup", "todo", "بيانات ناقصة", "Still to complete", perms="org.manage", to="/settings", all_branches=True, look="checks")
def todo(ctx):
    """What nobody has filled in yet. Only what the system can know; an empty list means nothing was found missing."""
    from apps.pos.models import HardwareDevice
    from apps.tenancy.models import Branch, LegalEntity
    empty = defaultdict(int)
    for e in LegalEntity.objects.all():
        empty["registration"] += not e.commercial_registration.strip()
        empty["address"] += not e.address.strip()
    empty["branch_phone"] = Branch.objects.filter(is_active=True, phone="").count()
    if "hardware" in ctx.__dict__.get("_usable", ()):
        with_printer = HardwareDevice.objects.filter(kind="receipt", is_active=True).values("branch_id")
        empty["printer"] = Branch.objects.filter(is_active=True).exclude(id__in=with_printer).count()
    where = {"registration": "/org", "address": "/org", "branch_phone": "/org", "printer": "/devices"}
    return Table([Col("code", "text", "", ""), Col("count", "int", "", ""), Col("to", "text", "", "")], [{"code": k, "count": n, "to": where[k]} for k, n in empty.items() if n])
