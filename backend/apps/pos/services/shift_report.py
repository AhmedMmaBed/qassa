"""End-of-shift report (printed when the drawer is closed): the shift's sales, how they were paid, returns, the drawer
count, and what each staff member did. A shift's invoices are those issued while its drawer was open (Invoice.cash_session)."""
from decimal import Decimal

from django.db.models import Count, Q, Sum

from apps.core.money import money, qty_number
from apps.pos.models import CashSession, CreditNote, Invoice, InvoiceLine, Payment

ZERO = Decimal("0")


def _s(v) -> str:
    return str(money(v or ZERO))


def method_names(p) -> dict:
    """Display names of a payment's method ("" for the built-in ones, which every screen translates itself)."""
    if p.method == "custom" and p.custom_method_id:
        return {"name_ar": p.custom_method.name_ar, "name_en": p.custom_method.name_en or p.custom_method.name_ar}
    return {"name_ar": "", "name_en": ""}


def shift_report(session: CashSession) -> dict:
    invoices = Invoice.objects.filter(cash_session=session)
    agg = invoices.aggregate(n=Count("id"), total=Sum("total"), disc=Sum("discount_total"), tip=Sum("tip"),
                             credit=Count("id", filter=Q(is_credit=True)))
    prepaid = InvoiceLine.objects.filter(invoice__cash_session=session, redeemed_package__isnull=False).aggregate(s=Sum("discount"))["s"] or ZERO
    pays = Payment.objects.filter(Q(cash_session=session) | Q(invoice__cash_session=session)).distinct().select_related("custom_method")
    methods = {}
    for p in pays:
        m = methods.setdefault(p.method_key, {"method": p.method_key, "in": ZERO, "out": ZERO, "count": 0, **method_names(p)})
        m["in" if p.direction == "in" else "out"] += p.amount
        m["count"] += 1
    # what the drawer holds over (+) or under (-) the invoices because cash is taken to the nearest 5 fils
    rounded = sum((p.rounding if p.direction == "in" else -p.rounding for p in pays if p.cash_session_id == session.id), ZERO)
    window = Q(issued_at__gte=session.opened_at) & (Q(issued_at__lte=session.closed_at) if session.closed_at else Q())
    returns = CreditNote.objects.filter(Q(cash_session=session) | (window & Q(cash_session__isnull=True)), invoice__branch_id=session.branch_id).aggregate(n=Count("id"), total=Sum("total"))
    staff = (InvoiceLine.objects.filter(invoice__cash_session=session, staff__isnull=False)
             .values("staff_id", "staff__full_name_ar", "staff__full_name_en")
             .annotate(invoices=Count("invoice", distinct=True), services=Sum("qty"), sales=Sum("line_total"))
             .order_by("-sales"))
    detail = _staff_detail(session)
    late = session.late_cash.aggregate(s=Sum("amount"))["s"] or ZERO
    from apps.pos.services.sales import drawer_movements
    return {
        # expected cash = opening float + these; and how the float compares with what the drawer held before
        "drawer": {k: _s(v) for k, v in drawer_movements(session).items()},
        # offline sales received after the count, and what they leave of the difference
        "late_cash": _s(late), "late_cash_waiting": session.late_cash.filter(status="pending").exists(),
        "difference_left": _s(session.variance - late) if session.variance is not None else None,
        "opening_held": _s(session.opening_float - session.opening_variance), "opening_variance": _s(session.opening_variance),
        "opening_status": session.opening_status, "float_source": session.float_source,
        "staff_detail": detail,
        "kind": "X" if session.status == CashSession.Status.OPEN else "Z", "z_number": session.z_number,
        "register": session.register.name if session.register_id else "",
        "cash_movements": _moves(session),
        "session_id": session.id, "branch": session.branch.name_ar, "branch_en": session.branch.name_en or session.branch.name_ar,
        "status": session.status, "opened_at": session.opened_at.isoformat(),
        "closed_at": session.closed_at.isoformat() if session.closed_at else None,
        "opened_by": session.opened_by.full_name or session.opened_by.email,
        "closed_by": (session.closed_by.full_name or session.closed_by.email) if session.closed_by_id else "",
        "approved_by": (session.close_approved_by.full_name or session.close_approved_by.email) if session.close_approved_by_id else "",
        "invoices": agg["n"] or 0, "credit_invoices": agg["credit"] or 0,
        "sales_total": _s(agg["total"]), "discounts": _s((agg["disc"] or ZERO) - prepaid), "tips": _s(agg["tip"]),
        "gift_cards": _s(InvoiceLine.objects.filter(invoice__cash_session=session, kind="giftcard").aggregate(s=Sum("line_total"))["s"]),   # inside sales_total
        "returns_count": returns["n"] or 0, "returns_total": _s(returns["total"]),
        "cash_rounding": _s(rounded),
        "transactions": sum(m["count"] for m in methods.values()),
        "payments": [{"method": m["method"], "name_ar": m["name_ar"], "name_en": m["name_en"],
                      "in": _s(m["in"]), "out": _s(m["out"]), "net": _s(m["in"] - m["out"]), "count": m["count"]}
                     for m in sorted(methods.values(), key=lambda x: x["method"])],
        "opening_float": _s(session.opening_float), "expected_cash": _s(session.expected_cash) if session.expected_cash is not None else None,
        "counted_cash": _s(session.counted_cash) if session.counted_cash is not None else None,
        "variance": _s(session.variance) if session.variance is not None else None, "variance_status": session.variance_status,
        "staff": [{"staff_id": r["staff_id"], "name_ar": r["staff__full_name_ar"], "name_en": r["staff__full_name_en"] or r["staff__full_name_ar"],
                   "invoices": r["invoices"], "services": qty_number(r["services"]), "sales": _s(r["sales"])} for r in staff],
    }


def _moves(session) -> list[dict]:
    """Each move of cash between this drawer and another place; `movements` were recorded before the treasury."""
    from apps.accounting.services.treasury import POSTED
    rows = [(m.created_at, m.kind, m.amount, m.note, m.user) for m in session.movements.select_related("user")]
    for kind, moves in (("add", session.transfers_in), ("drop", session.transfers_out)):
        rows += [(t.posted_at, kind, t.amount, t.note, t.created_by) for t in moves.filter(status__in=POSTED).select_related("created_by")]
    return [{"kind": k, "amount": _s(a), "note": n, "by": u.full_name or u.email, "at": at.isoformat()} for at, k, a, n, u in sorted(rows, key=lambda r: r[0])]


def _staff_detail(session: CashSession) -> list[dict]:
    """Every sale of the shift, per staff member: the invoice, what they did on it and its amount, and how the invoice
    was paid. A staff member's share of an invoice paid partly cash and partly KNET cannot be split honestly by method,
    so such invoices are counted as 'split' in the totals, not guessed."""
    pay = {}
    for p in Payment.objects.filter(invoice__cash_session=session, direction="in").select_related("custom_method").order_by("id"):
        pay.setdefault(p.invoice_id, {}).setdefault(p.method_key, ZERO)
        pay[p.invoice_id][p.method_key] += p.amount
    out = {}
    lines = (InvoiceLine.objects.filter(invoice__cash_session=session, staff__isnull=False)
             .select_related("invoice", "staff").order_by("invoice__issued_at", "id"))
    for ln in lines:
        st = out.setdefault(ln.staff_id, {"staff_id": ln.staff_id, "name_ar": ln.staff.full_name_ar,
                                         "name_en": ln.staff.full_name_en or ln.staff.full_name_ar, "sales": {}, "totals": {}})
        sale = st["sales"].setdefault(ln.invoice_id, {"invoice": ln.invoice.number, "at": ln.invoice.issued_at.isoformat(),
                                                      "items": [], "amount": ZERO})
        sale["items"].append(ln.name_ar)
        sale["amount"] += ln.line_total
    for st in out.values():
        tot = {}
        rows = []
        for inv_id, sale in st["sales"].items():
            methods = pay.get(inv_id, {})
            key = next(iter(methods)) if len(methods) == 1 else ("split" if methods else "credit")
            tot[key] = tot.get(key, ZERO) + sale["amount"]
            rows.append({**sale, "amount": _s(sale["amount"]), "method": key,
                         "payments": [{"method": m, "amount": _s(a)} for m, a in methods.items()]})
        st["sales"] = rows
        st["count"] = len(rows)
        st["total"] = _s(sum((money(r["amount"]) for r in rows), ZERO))
        st["totals"] = [{"method": m, "amount": _s(a)} for m, a in sorted(tot.items())]
    return sorted(out.values(), key=lambda x: -money(x["total"]))
