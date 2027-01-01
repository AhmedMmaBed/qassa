"""Profit, costs and balances. These come from the ledger or from the services behind the accounting screens, so a report and its screen
always agree. The accountant's statements stay the income statement and the balance sheet; these are for running the shop."""
from collections import defaultdict
from datetime import timedelta

from django.db.models import Q, Sum
from django.db.models.functions import TruncMonth

from apps.core.dates import business_date
from apps.reporting.core import BUY, COST, FINANCE, ZERO, Col, Ctx, Table, change, name, percent, report, total
from apps.reporting.sales import BEFORE, CHANGE, NAME

BOOKS = "accounting.view"
LEDGER_NOTE = ("من القيود المرحّلة بتاريخ القيد.", "From posted entries, by entry date.")
REVENUE = Col("revenue", "money", "الإيرادات", "Revenue")
AMOUNT = Col("amount", "money", "القيمة", "Amount")
SHARE = Col("share", "percent", "من الإجمالي", "Share")
AGES = [("current", "لم يستحق", "Not due"), ("d30", "1–30", "1–30"), ("d60", "31–60", "31–60"), ("d90", "61–90", "61–90"), ("older", "أكثر من 90", "Over 90")]


def _entries(ctx: Ctx):
    from apps.accounting.models import JournalEntry, JournalLine
    from apps.accounting.services.finance import CLOSING
    return (JournalLine.objects.filter(ctx.branch(), entry__status=JournalEntry.Status.POSTED, entry__entry_date__gte=ctx.d_from, entry__entry_date__lte=ctx.d_to)
            .exclude(entry__source_type=CLOSING).exclude(entry__reversal_of__source_type=CLOSING))


def _direct(ctx: Ctx) -> set[int]:
    """Cost of sales as the income statement of this period shows it; the period it is compared with is shown the same way."""
    from apps.accounting.services.finance import direct_accounts
    from apps.tenancy.models import LegalEntity
    return {a for e in LegalEntity.objects.values_list("id", flat=True) for a in direct_accounts(e, ctx.d_to)}


@report("profit_net", FINANCE, "صافي الربح", "Net profit", perms=COST, filters=("period", "compare", "branch"),
        note=("نفس أرقام قائمة الدخل، موزعة على الفروع. «الشركة» قيود بدون فرع.", "The income statement's figures, by branch. “Company” holds entries without a branch."))
def profit_net(ctx, compare=""):
    from decimal import Decimal

    from apps.accounting.models import AccountRoleMapping
    from apps.accounting.services.finance import profit_summary
    from apps.tenancy.models import Branch
    keys = ("revenue", "cogs", "gross", "commissions", "expenses", "net")

    def get(c, branches):
        p = profit_summary(c.d_from, c.d_to, branches)["profit"]
        return {k: Decimal(p[k]) for k in keys}
    direct = _direct(ctx)
    pay = set(AccountRoleMapping.objects.filter(role="COMMISSION_EXPENSE").values_list("account_id", flat=True))
    per = defaultdict(lambda: dict.fromkeys(keys, ZERO))
    for b, kind, acc, d, c in (_entries(ctx).filter(account__type__in=["revenue", "expense"]).order_by().values_list("branch_id", "account__type", "account_id")
                               .annotate(d=Sum("debit"), c=Sum("credit"))):      # all branches at once; the total below is the income statement's own
        if kind == "revenue":
            per[b]["revenue"] += c - d
        else:
            per[b]["cogs" if acc in direct else "commissions" if acc in pay else "expenses"] += d - c
    for r in per.values():
        r["gross"] = r["revenue"] - r["cogs"]
        r["net"] = r["gross"] - r["commissions"] - r["expenses"]
    rows = []
    q = Branch.objects.order_by("id") if ctx.branch_ids is None else Branch.objects.filter(id__in=ctx.branch_ids).order_by("id")
    for b in q:
        r = per[b.id]
        if b.is_active or any(r.values()):
            rows.append({"name": name(b.name_ar, b.name_en)} | r)
    t = get(ctx, ctx.branch_ids)
    rest = {k: t[k] - sum((r[k] for r in rows), ZERO) for k in keys}
    if any(rest.values()):
        rows.append({"name": ("الشركة", "Company")} | rest)
    for r in (*rows, t):
        r["margin"] = percent(r["net"], r["revenue"]) if r["revenue"] > 0 else None
    facts = []
    if compare:
        then = get(ctx.before(compare), ctx.branch_ids)["net"]
        facts = [(BEFORE, then), (CHANGE, change(t["net"], then))]
    return Table([NAME("الفرع", "Branch"), REVENUE, Col("cogs", "money", "تكلفة المبيعات", "Cost of sales"), Col("gross", "money", "مجمل الربح", "Gross profit"),
                  Col("commissions", "money", "العمولات", "Commissions"), Col("expenses", "money", "المصروفات", "Expenses"), Col("net", "money", "صافي الربح", "Net profit"),
                  Col("margin", "percent", "هامش الربح", "Margin")], rows, t, facts)


@report("cogs", FINANCE, "تكلفة البضاعة المباعة", "Cost of goods sold", perms=COST, filters=("period", "branch"),
        note=("كل ما قُيّد على حسابات تكلفة المبيعات: تكلفة المبيع ناقص المرتجع، ونصيب ما بيع من الشحن والجمارك، وفروق الجرد، وباقي خسائر المخزون إن اختارت الشركة ذلك في سياساتها المحاسبية.",
              "Everything posted to the cost of sales accounts: goods sold less goods returned, the sold share of freight and customs, count differences, and the other stock losses if the company chose so in its accounting policies."))
def cogs(ctx, compare=""):
    direct, out = _direct(ctx), defaultdict(lambda: {"cost": ZERO, "revenue": ZERO})
    q = _entries(ctx).filter(Q(account_id__in=direct) | Q(account__type="revenue")).order_by().annotate(m=TruncMonth("entry__entry_date"))
    for m, kind, d, c in q.values_list("m", "account__type").annotate(d=Sum("debit"), c=Sum("credit")):
        out[m]["revenue" if kind == "revenue" else "cost"] += c - d if kind == "revenue" else d - c
    rows = [{"month": m.strftime("%Y-%m")} | r for m, r in sorted(out.items())]
    t = total(rows, "cost", "revenue")
    for r in (*rows, t):
        r["share"] = percent(r["cost"], r["revenue"]) if r["revenue"] > 0 else None
    return Table([Col("month", "text", "الشهر", "Month"), Col("cost", "money", "التكلفة", "Cost"), REVENUE, Col("share", "percent", "من الإيرادات", "Of revenue")], rows, t)


@report("expenses", FINANCE, "المصروفات", "Expenses", perms=BOOKS, filters=("period", "compare", "branch"), note=LEDGER_NOTE)
def expenses(ctx, compare=""):
    direct = _direct(ctx)

    def get(c):
        q = _entries(c).filter(account__type="expense").exclude(account_id__in=direct).order_by().values("account_id", "account__code", "account__name_ar", "account__name_en")
        return {r["account_id"]: r | {"amount": r["d"] - r["c"]} for r in q.annotate(d=Sum("debit"), c=Sum("credit"))}
    now, then = get(ctx), get(ctx.before(compare)) if compare else {}
    rows = []
    for k in {**now, **then}:
        r, was = now.get(k) or then[k], then[k]["amount"] if k in then else ZERO
        a = now[k]["amount"] if k in now else ZERO
        rows.append({"code": r["account__code"], "name": name(r["account__name_ar"], r["account__name_en"]), "amount": a, "net_before": was, "change": change(a, was)})
    rows = sorted((r for r in rows if r["amount"] or (compare and r["net_before"])), key=lambda r: -r["amount"])
    t = total(rows, "amount", "net_before")
    for r in rows:
        r["share"] = percent(r["amount"], t["amount"]) if t["amount"] > 0 else None
    t["change"] = change(t["amount"], t["net_before"])
    return Table([Col("code", "text", "رقم الحساب", "Account no."), NAME("الحساب", "Account"), AMOUNT, SHARE, *([BEFORE, CHANGE] if compare else [])], rows, t)


SECTIONS = {"operating": ("التشغيل", "Operating"), "investing": ("الاستثمار", "Investing"), "financing": ("التمويل", "Financing")}
FLOWS = {"customers": ("العملاء والمبيعات", "Customers and sales"), "suppliers": ("الموردون والبضاعة", "Suppliers and goods"), "staff": ("الموظفون", "Staff"), "tax": ("الضريبة", "Tax"),
         "expenses": ("المصروفات", "Expenses"), "assets": ("الأصول الثابتة", "Fixed assets"), "owners": ("الملاك والقروض", "Owners and loans"), "other": ("أخرى", "Other")}


@report("cash_flow", FINANCE, "التدفق النقدي", "Cash flow", perms=BOOKS, filters=("period",), feature="retail_accounting", whole_company=True,
        note=("ما دخل الصندوق والبنك وما خرج منهما. مبالغ كي نت وبوابات الدفع تُحسب يوم وصولها للبنك.", "What came into the drawer and the bank and what left them. KNET and gateway money counts when it reaches the bank."))
def cash_flow(ctx, compare=""):
    from decimal import Decimal

    from apps.finance.services import reports
    from apps.tenancy.models import LegalEntity
    entities, rows, t = list(LegalEntity.objects.order_by("id")), [], defaultdict(lambda: ZERO)
    for e in entities:
        r = reports.cash_flow(e, ctx.d_from, ctx.d_to)
        t["opening"] += Decimal(r["opening"])
        t["closing"] += Decimal(r["closing"])
        for g in r["groups"]:
            for a in g["accounts"]:
                rows.append({"section": SECTIONS[g["section"]], "flow": FLOWS[g["key"]], "code": a["code"], "name": name(a["name_ar"], a["name_en"]), "amount": Decimal(a["amount"]),
                             "company": name(e.name_ar, e.name_en)})
    return Table([Col("section", "name", "النشاط", "Activity"), Col("flow", "name", "البند", "Heading"), Col("code", "text", "رقم الحساب", "Account no."), NAME("الحساب", "Account"),
                  *([Col("company", "name", "الشركة", "Company")] if len(entities) > 1 else []), AMOUNT], rows, total(rows, "amount"),
                 [(Col("opening", "money", "رصيد أول المدة", "Opening cash"), t["opening"]), (Col("closing", "money", "رصيد آخر المدة", "Closing cash"), t["closing"])])


@report("receivables", FINANCE, "المستحق على العملاء", "Customer receivables", perms=("customers.credit", BOOKS), filters=("branch",),
        note=("المتبقي من الفواتير الآجلة اليوم، حسب التأخير عن موعد السداد المتفق عليه.", "What is still owed on credit invoices today, by how late it is against the agreed terms."))
def receivables(ctx, compare=""):
    from apps.pos.models import Invoice
    from apps.pos.services import receivables as owed
    today, out = business_date(), {}
    for inv in owed.with_balance(Invoice.objects.filter(ctx.branch(), is_credit=True, customer__isnull=False)).filter(due__gt=0).select_related("customer__group", "customer__merged_into__group").order_by("business_date"):
        c = inv.customer.merged_into or inv.customer
        r = out.setdefault(c.id, {"customer": c.company_name or c.full_name, "phone": c.phone, "invoices": 0, "amount": ZERO, "oldest": inv.business_date, "limit": owed.terms(c)["limit"]}
                           | {k: ZERO for k, *_ in AGES})
        late = (today - inv.business_date - timedelta(days=owed.terms(c)["days"])).days
        r["invoices"] += 1
        r["amount"] += inv.due
        r["current" if late <= 0 else "d30" if late <= 30 else "d60" if late <= 60 else "d90" if late <= 90 else "older"] += inv.due
    rows = sorted(out.values(), key=lambda r: -r["amount"])
    return Table([Col("customer", "text", "العميل", "Customer"), Col("phone", "text", "الهاتف", "Phone"), Col("invoices", "int", "الفواتير", "Invoices"), *[Col(k, "money", ar, en) for k, ar, en in AGES],
                  Col("amount", "money", "المستحق", "Owed"), Col("limit", "money", "حد الائتمان", "Credit limit"), Col("oldest", "date", "أقدم فاتورة", "Oldest invoice")],
                 rows, total(rows, "invoices", "amount", *(k for k, *_ in AGES)))


BACK = {"recovered": ("تحصيل دين معدوم", "Recovered"), "returned": ("مرتجع", "Goods returned"), "cancelled": ("إلغاء إعدام", "Write-off cancelled")}


@report("bad_debts", FINANCE, "الديون المعدومة", "Bad debts", perms=("customers.writeoff", BOOKS), filters=("period", "branch"), feature="bad_debts",
        note=("ما أُعدم من ديون العملاء في الفترة، وما رجع منه بتاريخ رجوعه.", "Customers' debts written off in the period, and what came back, by the date it came back."))
def bad_debts(ctx, compare=""):
    from apps.pos.models import BadDebt, BadDebtBack
    span = {"business_date__gte": ctx.d_from, "business_date__lte": ctx.d_to}
    rows = []

    def add(doc, day, at, kind, lost, back, reason):
        c = doc.invoice.customer.merged_into or doc.invoice.customer
        rows.append({"at": at, "day": day, "number": doc.number, "invoice": doc.invoice.number, "customer": c.company_name or c.full_name, "kind": kind, "lost": lost, "back": back, "reason": reason})
    for d in BadDebt.objects.filter(ctx.branch("invoice__branch"), **span).select_related("invoice__customer__merged_into"):
        add(d, d.business_date, d.created_at, ("إعدام دين", "Written off"), d.amount, ZERO, d.reason)
    for b in BadDebtBack.objects.filter(ctx.branch("bad_debt__invoice__branch"), **span).select_related("bad_debt__invoice__customer__merged_into"):
        add(b.bad_debt, b.business_date, b.created_at, BACK[b.kind], ZERO, b.amount, b.reason)
    rows.sort(key=lambda r: (r["day"], r["at"]))
    t = total(rows, "lost", "back")
    return Table([Col("day", "date", "التاريخ", "Date"), Col("number", "text", "المستند", "Document"), Col("invoice", "text", "الفاتورة", "Invoice"), Col("customer", "text", "العميل", "Customer"),
                  Col("kind", "name", "الحركة", "Movement"), Col("lost", "money", "أُعدم", "Written off"), Col("back", "money", "رجع", "Came back"), Col("reason", "text", "السبب", "Reason")],
                 [{k: v for k, v in r.items() if k != "at"} for r in rows], t, [(Col("net", "money", "الصافي", "Net"), t["lost"] - t["back"])])


@report("payables", FINANCE, "المستحق للموردين", "Supplier payables", perms=(BOOKS, *BUY), whole_company=True,
        note=("المتبقي من فواتير الموردين اليوم، حسب التأخير عن تاريخ الاستحقاق.", "What is still owed on supplier bills today, by how late it is against the due date."))
def payables(ctx, compare=""):
    from decimal import Decimal

    from apps.inventory.services import purchasing
    keys = {"current": "not_due", "d30": "d0_30", "d60": "d31_60", "d90": "d61_90", "older": "d90_plus"}
    rows = [{"supplier": s["supplier"], "bills": len(s["bills"]), "amount": Decimal(s["total"])} | {k: Decimal(s["buckets"][b]) for k, b in keys.items()} for s in purchasing.payables()["suppliers"]]
    return Table([Col("supplier", "text", "المورد", "Supplier"), Col("bills", "int", "الفواتير", "Bills"), *[Col(k, "money", ar, en) for k, ar, en in AGES], Col("amount", "money", "المستحق", "Owed")],
                 rows, total(rows, "bills", "amount", *keys))


@report("settlements", FINANCE, "تسويات وسائل الدفع", "Payment settlements", perms=BOOKS, filters=("period",), whole_company=True,
        note=("ما وصل البنك من كي نت وبوابات الدفع ووسائل الدفع الخاصة بك، والرسوم التي خُصمت. الأرصدة أعلاه لم تصل بعد.",
              "What reached the bank from KNET, payment gateways and your own methods, and the fees taken. The balances above have not arrived yet."))
def settlements(ctx, compare=""):
    from decimal import Decimal

    from apps.accounting.models import ClearingSettlement
    from apps.accounting.services.finance import balance_of, cancelled
    from apps.accounting.services.posting import resolve_role
    from apps.finance.services import settlements as own
    from apps.pos.models import PaymentMethod
    from apps.tenancy.models import LegalEntity
    channels = {"knet": ("كي نت", "KNET"), "gateway": ("بوابة الدفع", "Payment gateway")}
    span = {"settled_on__gte": ctx.d_from, "settled_on__lte": ctx.d_to}
    rows, waiting = [], defaultdict(lambda: ZERO)
    methods = {m.id: name(m.name_ar, m.name_en) for m in PaymentMethod.objects.all()}
    for e in LegalEntity.objects.all():
        for s in ClearingSettlement.objects.filter(legal_entity=e, **span).exclude(id__in=cancelled("settlement", "settled")):
            rows.append((s, channels[s.channel]))
        for s in own.in_force(e).filter(**span):
            rows.append((s, methods[s.method_id]))
        for ch, role in (("knet", "KNET_CLEARING"), ("gateway", "GATEWAY_CLEARING")):
            waiting[channels[ch]] += balance_of(e.id, resolve_role(e.id, role))
        for m, r in own.owed(e).items():
            waiting[methods[m]] += Decimal(r["open"])
    rows = sorted(({"day": s.settled_on, "name": label, "gross": s.gross, "fees": s.fees, "net": s.gross - s.fees, "rate": percent(s.fees, s.gross), "reference": s.reference} for s, label in rows),
                  key=lambda r: r["day"], reverse=True)
    t = total(rows, "gross", "fees", "net")
    return Table([Col("day", "date", "اليوم", "Day"), NAME("الوسيلة", "Method"), Col("gross", "money", "قبل الرسوم", "Gross"), Col("fees", "money", "الرسوم", "Fees"), Col("net", "money", "وصل البنك", "Banked"),
                  Col("rate", "percent", "نسبة الرسوم", "Fee rate"), Col("reference", "text", "المرجع", "Reference")], rows, t | {"rate": percent(t["fees"], t["gross"])},
                 [(Col(f"open_{i}", "money", f"لم يصل بعد: {ar}", f"Not arrived: {en}"), v) for i, ((ar, en), v) in enumerate(waiting.items()) if v])
