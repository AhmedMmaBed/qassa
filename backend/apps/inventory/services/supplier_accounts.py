"""One supplier's account: what came from them, what was paid to them, what went back, and what is left.
Read only, from the same documents the books are posted from (services/payables). Goods that came without an invoice are not yet a
debt in the account, so they are told apart, and nobody is cleared while there are any."""
from collections import defaultdict
from datetime import date
from decimal import Decimal

from django.db.models import Q, Sum

from apps.core.dates import accounting_date
from apps.core.money import money, qty_text
from apps.inventory.models import (GoodsReceipt, GoodsReceiptLine, Supplier, SupplierBill, SupplierPayment, SupplierRefund, SupplierReturn, SupplierReturnLine)
from apps.tenancy.models import Branch

ZERO = Decimal("0.000")


class Papers:
    """The documents of the branches the reader may see. branches: a set of ids, or None for all of them."""
    def __init__(self, branches=None, supplier=None):
        def among(path):
            return Q() if branches is None else Q(**{f"{path}__in": branches})
        one = {} if supplier is None else {"supplier": supplier}
        self.receipts = GoodsReceipt.objects.filter(among("branch"), **one)
        whose = Q() if supplier is None else Q(receipt__supplier=supplier) | Q(supplier=supplier)
        where = Q() if branches is None else Q(receipt__branch__in=branches) | Q(branch__in=branches)
        self.bills = SupplierBill.objects.filter(whose, where)
        self.payments = SupplierPayment.objects.filter(bill__in=self.bills).exclude(method="debit")      # a debit note on a bill moves no money
        every = SupplierReturn.objects.filter(among("receipt__branch"), **({} if supplier is None else {"receipt__supplier": supplier}))
        self.returns, self.early = every.filter(before_bill=False), every.filter(before_bill=True)
        self.refunds = SupplierRefund.objects.filter(supplier_return__in=self.returns)
        self.waiting = self.receipts.filter(bill__isnull=True)          # goods here, invoice not

    def unbilled(self) -> list[tuple]:
        """(receipt, value still waiting for an invoice): what went back before the invoice is not waited for."""
        back = dict(self.early.filter(receipt__in=self.waiting).values_list("receipt_id").annotate(s=Sum("total")).values_list("receipt_id", "s"))
        rows = ((g, money(g.total - back.get(g.id, ZERO))) for g in self.waiting.select_related("branch").order_by("received_on", "id"))
        return [(g, left) for g, left in rows if left > 0]


def balances(branches=None) -> list[dict]:
    """Every supplier and what is owed to each, for choosing one."""
    p, owed, waiting = Papers(branches), defaultdict(lambda: ZERO), defaultdict(lambda: ZERO)

    def add(qs, path, field, sign):
        for sid, s in qs.order_by().values_list(path).annotate(s=Sum(field)).values_list(path, "s"):
            if sid:
                owed[sid] += sign * s
    for path in ("receipt__supplier", "supplier"):
        add(p.bills, path, "amount", 1)
        add(p.payments, f"bill__{path}", "amount", -1)
    add(p.returns, "receipt__supplier", "total", -1)
    add(p.refunds, "supplier_return__receipt__supplier", "amount", 1)
    for g, left in p.unbilled():
        waiting[g.supplier_id] += left
    return [{"id": s.id, "code": s.code, "name": s.name, "phone": s.phone, "is_active": s.is_active, "balance": str(money(owed[s.id])), "unbilled": str(money(waiting[s.id]))}
            for s in Supplier.objects.order_by("name", "id")]


def account(supplier: Supplier, d_from: date, d_to: date, *, branches=None) -> dict:
    """The movements of a period with the balance after each. Positive = owed to the supplier."""
    p, rows = Papers(branches, supplier), []

    def row(day, made, kind, number, amount, branch, by, *, reference="", method="", due=None, note=""):
        rows.append((day, made, {"date": day.isoformat(), "kind": kind, "number": number, "reference": reference, "method": method, "due_date": due.isoformat() if due else None,
                                 "note": note, "branch": branch.name_ar, "branch_en": branch.name_en, "by": by.full_name or by.email}, amount))
    for b in p.bills.select_related("receipt__branch", "branch", "landed_cost", "created_by"):
        row(b.bill_date, b.created_at, "goods" if b.receipt_id else "cost", b.receipt.number if b.receipt_id else b.landed_cost.number, b.amount, b.place, b.created_by,
            reference=b.supplier_ref, due=b.due_date)
    for x in p.payments.select_related("bill__receipt__branch", "bill__branch", "created_by"):
        row(x.paid_on, x.created_at, "payment", "", -x.amount, x.bill.place, x.created_by, reference=x.reference, method=x.method, note=x.bill.supplier_ref)
    for n in p.returns.select_related("receipt__branch", "created_by"):
        row(n.returned_on, n.created_at, "return", n.number, -n.total, n.receipt.branch, n.created_by, reference=n.receipt.number, note=n.reason)
    for r in p.refunds.select_related("supplier_return__receipt__branch", "created_by"):
        row(r.received_on, r.created_at, "refund", r.supplier_return.number, r.amount, r.supplier_return.receipt.branch, r.created_by, reference=r.reference, method=r.method)
    rows.sort(key=lambda x: (x[0], x[1]))
    opening = balance = sum((amount for day, _, _, amount in rows if day < d_from), ZERO)
    out, sums = [], defaultdict(lambda: ZERO)
    for day, _, data, amount in rows:
        if d_from <= day <= d_to:
            balance += amount
            sums[data["kind"]] += abs(amount)
            if data["kind"] == "payment":
                sums["paid_" + data["method"]] += abs(amount)
            out.append({**data, "amount": str(money(amount)), "balance": str(money(balance))})
    keys = ("goods", "cost", "return", "payment", "paid_cash", "paid_transfer", "refund")
    return {"from": d_from.isoformat(), "to": d_to.isoformat(), "opening": str(money(opening)), "closing": str(money(balance)), "rows": out,
            "totals": {k: str(money(sums[k])) for k in keys}, "goods": _goods(p, d_from, d_to),
            "unbilled": [{"number": g.number, "date": g.received_on.isoformat(), "branch": g.branch.name_ar, "branch_en": g.branch.name_en, "value": str(v)} for g, v in p.unbilled()]}


def _goods(p: Papers, d_from, d_to) -> list[dict]:
    """What came from them in the period, product by product, with or without an invoice."""
    came = (GoodsReceiptLine.objects.filter(receipt__in=p.receipts, receipt__received_on__range=(d_from, d_to)).order_by()
            .values("product_id", "product__sku", "product__name_ar", "product__name_en").annotate(q=Sum("qty"), v=Sum("line_total")))
    every = p.returns | p.early
    back = dict(SupplierReturnLine.objects.filter(supplier_return__in=every, supplier_return__returned_on__range=(d_from, d_to)).order_by()
                .values_list("receipt_line__product_id").annotate(q=Sum("qty")).values_list("receipt_line__product_id", "q"))
    return [{"product_id": x["product_id"], "sku": x["product__sku"], "name_ar": x["product__name_ar"], "name_en": x["product__name_en"], "qty": qty_text(x["q"]),
             "returned": qty_text(back.get(x["product_id"], ZERO)), "value": str(money(x["v"]))} for x in sorted(came, key=lambda x: -x["v"])]


def clearance(supplier: Supplier, entity, *, branches=None) -> dict:
    """Whether the supplier can sign that nothing is left between them and this legal entity, as of today and since the first day.
    why: `partial` the reader does not see every branch of the entity · `unbilled` goods still wait for an invoice ·
    `owed` / `credit` money is still due to them / to us · `nothing` no dealings at all."""
    mine = set(Branch.objects.filter(legal_entity=entity).values_list("id", flat=True))
    today = accounting_date()
    a = account(supplier, date.min, date.max, branches=mine if branches is None else mine & branches)
    t, balance = a["totals"], Decimal(a["closing"])
    waiting = sum((Decimal(x["value"]) for x in a["unbilled"]), ZERO)
    why = ("partial" if branches is not None and mine - branches else "nothing" if not a["rows"] and not a["unbilled"] else "unbilled" if waiting
           else "owed" if balance > 0 else "credit" if balance < 0 else "")
    return {"clear": not why, "why": why, "as_of": today.isoformat(), "bought": str(money(Decimal(t["goods"]) + Decimal(t["cost"]))), "returned": t["return"], "paid": t["payment"],
            "refunded": t["refund"], "balance": a["closing"], "unbilled": str(money(waiting)),
            "entity": {"id": entity.id, "name_ar": entity.name_ar, "name_en": entity.name_en, "registration": entity.commercial_registration, "address": entity.address}}
