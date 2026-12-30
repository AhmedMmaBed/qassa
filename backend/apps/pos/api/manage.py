"""The manager's phone: one picture of the day and everything that waits for a decision. Each part appears only to members who may
see it on its own screen; decisions go through the same endpoints as on the web."""
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.response import Response

from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.features.services import resolve
from apps.inventory.api.stock import my_places
from apps.inventory.models import BatchLevel, PurchaseOrder, PurchaseRequest, StockCount, StockTransfer
from apps.pos.api.report_views import _scope
from apps.pos.models import CashSession, CreditNote, CreditNoteLine, Invoice, InvoiceLine
from apps.pos.services import reports, sales, shift_rules
from apps.pos.services.stock_levels import low_stock
from apps.tenancy.api.base import TenantAPIView
from apps.tenancy.models import Branch

ZERO = Decimal("0.000")
_s = reports._s


def net_by_branch(d_from: date, d_to: date, branch_ids) -> dict[int, dict]:
    """Net sales and invoices of these business days per branch, the way the sales report counts them (a gift card sold is not a sale)."""
    out = {}

    def add(rows, sign):
        for b, total in rows:
            out.setdefault(b, {"net": ZERO, "invoices": 0})["net"] += sign * (total or ZERO)

    def mine(qs, field):
        return qs if branch_ids is None else qs.filter(**{f"{field}__in": branch_ids})
    inv = mine(Invoice.objects.filter(business_date__range=(d_from, d_to)), "branch_id")
    for b, total, n in inv.values_list("branch_id").annotate(t=Sum("total"), n=Count("id")):
        out[b] = {"net": total or ZERO, "invoices": n}
    add(mine(CreditNote.objects.filter(business_date__range=(d_from, d_to)), "invoice__branch_id").values_list("invoice__branch_id").annotate(t=Sum("total")), -1)
    add(mine(InvoiceLine.objects.filter(kind="giftcard", invoice__business_date__range=(d_from, d_to)), "invoice__branch_id").values_list("invoice__branch_id").annotate(t=Sum("line_total")), -1)
    add(mine(CreditNoteLine.objects.filter(invoice_line__kind="giftcard", credit_note__business_date__range=(d_from, d_to)), "invoice_line__invoice__branch_id")
        .values_list("invoice_line__invoice__branch_id").annotate(t=Sum("amount")), 1)
    return out


def stock_alerts(request, branch_ids, usable) -> dict:
    today, out = business_date(), {}
    if "batches" in usable:
        at = Q() if branch_ids is None else Q(level__branch__in=branch_ids)
        left = BatchLevel.objects.filter(at, my_places(request, "level__warehouse"), qty__gt=0)
        out["expired"] = left.filter(batch__expires_on__lt=today).values("batch").distinct().count()
        out["near"] = left.filter(batch__expires_on__gte=today, batch__expires_on__lte=today + timedelta(days=30)).values("batch").distinct().count()
    return {**out, **low_stock(branch_ids)}


class SummaryView(TenantAPIView):
    """One business day, or `days` of them ending with it: sales against the day before and the same weekday (a longer period: against the
    one of the same length before it), per branch, how it was paid, open drawers, stock that needs
    attention, customers and debts."""
    required_feature = "management_app"
    required_permissions = {"GET": "pos.invoices.view"}

    @extend_schema(parameters=[OpenApiParameter("date", str), OpenApiParameter("days", int), OpenApiParameter("branch_id", int)], responses=dict)
    def get(self, request):
        try:
            day = date.fromisoformat(request.query_params.get("date") or business_date().isoformat())
        except ValueError:
            raise DomainError(code="bad_dates")
        n = request.query_params.get("days", "1")
        if not (n.isascii() and n.isdigit() and len(n) < 4 and 1 <= int(n) <= 92):
            raise DomainError(code="bad_dates")
        n = int(n)
        first = day - timedelta(days=n - 1)
        scope, me, usable = _scope(request), request.membership, resolve.anywhere(request.tenant_id)
        shift = {"today": 0, "before": n, **({"week_ago": 7} if n == 1 else {})}
        nets = {k: net_by_branch(first - timedelta(days=s), day - timedelta(days=s), scope) for k, s in shift.items()}
        full = reports.sales(d_from=first, d_to=day, branch_ids=scope, show_cost=me.has_perm("report.view.cost_profit"))
        branches = Branch.objects.filter(is_active=True, **({} if scope is None else {"id__in": scope})).order_by("id")
        out = {"date": day, "from": first, "days": n, "as_of": timezone.now(), "sales": full["stats"], "methods": full["methods"], "items": full["items"][:5], "hours": full["hours"],
               "compare": {k: _s(sum((r["net"] for r in v.values()), ZERO)) for k, v in nets.items()},
               "branches": [{"id": b.id, "name_ar": b.name_ar, "name_en": b.name_en, "invoices": nets["today"].get(b.id, {}).get("invoices", 0),
                             **{k: _s(v.get(b.id, {}).get("net")) for k, v in nets.items()}} for b in branches]}
        if "profit" in full:
            out["profit"] = full["profit"]
        if me.has_perm("cash.session.open") or me.has_perm("cash.variance.approve"):
            ss = CashSession.objects.filter(status="open", branch__in=branches).select_related("branch", "register", "opened_by").order_by("opened_at")
            hidden = {b.id for b in branches if shift_rules.hidden_from(me, b.id)}
            out["shifts"] = [{"id": s.id, "branch_name": s.branch.name_ar, "branch_name_en": s.branch.name_en, "register": s.register.name if s.register_id else "",
                              "cashier": s.opened_by.full_name, "opened_at": s.opened_at, "cash": None if s.branch_id in hidden else str(sales.expected_cash(s))} for s in ss[:100]]
        if me.has_perm("inventory.view") and "product_catalogue" in usable:
            out["stock"] = stock_alerts(request, scope, usable)
        if me.has_perm("customers.view"):
            from apps.customers.models import Customer
            bought = Invoice.objects.filter(business_date__range=(first, day), customer__isnull=False, **({} if scope is None else {"branch_id__in": scope}))
            out["customers"] = {"bought": bought.values("customer").distinct().count(), "new": Customer.objects.filter(created_at__date__range=(first, day)).count(),
                                "total": Customer.objects.count()}
        if me.has_perm("report.view.cost_profit") and "purchasing" in usable:
            from apps.inventory.services import purchasing
            p = purchasing.payables(branch_ids=scope)
            out["suppliers_owed"] = {"total": p["grand_total"], "overdue": _s(sum((Decimal(p["totals"][k]) for k in p["totals"] if k != "not_due"), ZERO))}
        if me.has_perm("customers.credit") and "credit_limits" in usable:
            from apps.pos.services import receivables
            owed = receivables.with_balance(Invoice.objects.filter(is_credit=True, customer__isnull=False, **({} if scope is None else {"branch_id__in": scope}))).filter(due__gt=0)
            out["customers_owe"] = _s(owed.aggregate(s=Sum("due"))["s"])
        return Response(out)


class ApprovalsView(TenantAPIView):
    """Everything the caller may decide on now, oldest first. `own` marks what they wrote themselves: most of those need another person."""
    required_feature = "management_app"
    required_permissions = {"GET": ("inventory.order.approve", "inventory.transfer.approve", "inventory.count.approve", "cash.variance.approve")}

    @extend_schema(responses=dict)
    def get(self, request):
        me, usable, scope, uid = request.membership, resolve.anywhere(request.tenant_id), _scope(request), request.user.id
        here = {} if scope is None else {"branch__in": scope}
        out = []

        def add(kind, obj, branch, who, at, number, own=False, **more):
            out.append({"kind": kind, "id": obj.id, "number": number, "branch_name": branch.name_ar, "branch_name_en": branch.name_en,
                        "by": who.full_name if who else "", "at": at, "own": own or bool(who and who.id == uid), **more})
        if "purchase_orders" in usable and me.has_perm("inventory.order.approve"):
            for r in PurchaseRequest.objects.filter(status="requested", **here).select_related("branch", "created_by").annotate(n=Count("lines")).order_by("id")[:100]:
                add("request", r, r.branch, r.created_by, r.created_at, r.number, lines=r.n, note=r.note)
            for o in PurchaseOrder.objects.filter(status="submitted", **here).select_related("branch", "created_by", "submitted_by", "supplier").annotate(n=Count("lines")).order_by("id")[:100]:
                add("order", o, o.branch, o.submitted_by or o.created_by, o.submitted_at or o.created_at, o.number, lines=o.n, total=str(o.total), party=o.supplier.name)
        if "stock_transfers" in usable and me.has_perm("inventory.transfer.approve"):
            ends = {} if scope is None else {"from_branch__in": scope}
            for t in (StockTransfer.objects.filter(my_places(request, "from_warehouse"), status="requested", **ends).select_related("from_branch", "to_branch", "from_warehouse", "to_warehouse", "requested_by")
                      .annotate(n=Count("lines")).order_by("id")[:100]):
                add("transfer", t, t.from_branch, t.requested_by, t.requested_at, t.number, lines=t.n, note=t.note,
                    to={"branch_name": t.to_branch.name_ar, "branch_name_en": t.to_branch.name_en, "place": t.to_warehouse.name if t.to_warehouse_id else ""})
        if "stocktaking" in usable and me.has_perm("inventory.count.approve"):
            for c in (StockCount.objects.filter(my_places(request), status="review", **here).select_related("branch", "warehouse", "submitted_by")
                      .annotate(n=Count("lines")).order_by("id")[:100]):
                add("count", c, c.branch, c.submitted_by, c.submitted_at, c.number, lines=c.n, note=c.note, place=c.warehouse.name if c.warehouse_id else "")
        if me.has_perm("cash.variance.approve"):
            for s in CashSession.objects.filter(variance_status="pending", **here).select_related("branch", "register", "closed_by").order_by("id")[:100]:
                add("drawer", s, s.branch, s.closed_by, s.closed_at, f"#{s.z_number or s.id}", total=str(s.variance), own=uid in (s.opened_by_id, s.closed_by_id))
        return Response(sorted(out, key=lambda x: (x["at"] is None, x["at"])))
