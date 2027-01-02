"""One supplier's account: what came from them, what was paid to them, what went back, and what is left.
Read only, from the same documents the books are posted from (services/payables). Goods that came without an invoice are not yet a
debt in the account, so they are told apart, and nobody is cleared while there are any."""
from collections import defaultdict
from datetime import date
from decimal import Decimal

from django.db.models import Q, Sum
from django.utils import timezone

from apps.accounting.models import JournalEntry
from apps.core.dates import accounting_date
from apps.core.money import money, qty_text
from apps.inventory.models import (GoodsReceipt, GoodsReceiptLine, PurchaseInvoice, PurchaseInvoiceLine, Supplier, SupplierBill, SupplierPayment, SupplierRefund, SupplierReturn, SupplierReturnLine)
from apps.inventory.services import purchasing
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
        self.invoices = PurchaseInvoice.objects.filter(among("branch"), **one)
        self.waiting = self.receipts.filter(bill__isnull=True)          # goods here, invoice not

    @staticmethod
    def paid(payments) -> list[list]:
        """One payment of an invoice with several bills is one payment."""
        out = {}
        for x in payments.order_by("id"):
            out.setdefault(x.part_of_id or x.id, []).append(x)
        return list(out.values())

    def claims(self) -> list[dict]:
        """Invoiced and never came. The supplier owes it to us in goods or a credit note, and it is in no balance: only what came is billed."""
        rows = (PurchaseInvoiceLine.objects.filter(invoice__in=self.invoices.filter(status__in=["partial", "accounting"])).select_related("invoice", "product").order_by("id"))
        return [{"number": x.invoice.number, "reference": x.invoice.supplier_ref, "date": x.invoice.invoice_date.isoformat(), "name_ar": x.product.name_ar, "name_en": x.product.name_en,
                 "qty": qty_text(x.open_qty), "value": str(x.claim)} for x in rows if x.open_qty > 0]

    def sent(self) -> list[tuple]:
        """(invoice, its day): invoices whose goods nobody has counted yet. One that was sent back to its writer is among them: the supplier's paper is still here."""
        rows = self.invoices.filter(Q(status="counting") | Q(status="draft", sent_at__isnull=False, links__isnull=True)).order_by("id")
        return [(i, i.invoice_date or timezone.localdate(i.sent_at)) for i in rows]         # a draft may have lost its date again

    def uncounted(self) -> list[dict]:
        """Sent and not counted: the goods may be in the shop already, and they are in no books."""
        return [{"number": i.number, "reference": i.supplier_ref, "date": day.isoformat(), "value": str(i.total)} for i, day in self.sent()]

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
    bills = list(p.bills.select_related("receipt__branch", "branch", "landed_cost", "invoice", "created_by").order_by("id"))
    for same in purchasing.one_paper(bills):
        b = same[0]
        row(b.bill_date, b.created_at, "goods" if any(x.receipt_id for x in same) else "cost", purchasing.paper_number(b), sum((x.amount for x in same), ZERO), b.place, b.created_by,
            reference=b.supplier_ref, due=b.due_date)
    for same in p.paid(p.payments.select_related("bill__receipt__branch", "bill__branch", "created_by")):
        x = same[0]
        row(x.paid_on, x.created_at, "payment", "", -sum((y.amount for y in same), ZERO), x.bill.place, x.created_by, reference=x.reference, method=x.method, note=x.bill.supplier_ref)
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
            if data["kind"] not in ("goods", "cost"):
                sums[data["kind"]] += abs(amount)
            if data["kind"] == "payment":
                sums["paid_" + data["method"]] += abs(amount)
            out.append({**data, "amount": str(money(amount)), "balance": str(money(balance))})
    for b in bills:                 # what came and what bringing it cost, also where one invoice has both
        if d_from <= b.bill_date <= d_to:
            sums["goods" if b.receipt_id else "cost"] += b.amount
    # the supplier's own date is on the line; an invoice approved later is in the books from that day, so payables on `d_to` were lower by this
    entries = dict(JournalEntry.objects.filter(source_type="inventory.bill", source_id__in=[str(b.id) for b in bills if b.invoice_id and b.bill_date <= d_to]).values_list("source_id", "entry_date"))
    later = sum((b.amount for b in bills if b.bill_date <= d_to < entries.get(str(b.id), date.min)), ZERO)
    early = p.early.select_related("receipt").order_by("returned_on", "id").filter(returned_on__range=(d_from, d_to))
    keys = ("goods", "cost", "return", "payment", "paid_cash", "paid_transfer", "refund")
    return {"from": d_from.isoformat(), "to": d_to.isoformat(), "opening": str(money(opening)), "closing": str(money(balance)), "recorded_later": str(money(later)), "rows": out,
            "totals": {k: str(money(sums[k])) for k in keys}, "goods": _goods(p, d_from, d_to), "claims": p.claims(), "uncounted": p.uncounted(),
            # went back before its invoice was recorded: the invoice was lower by it, so it is no movement of the account
            "returned_early": [{"number": n.number, "date": n.returned_on.isoformat(), "reference": n.receipt.number, "value": str(n.total)} for n in early],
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
    why: `partial` the reader does not see every branch of the entity · `unbilled` goods still wait for an invoice · `counting` an invoice of theirs waits for its goods to be counted · `claim` goods they invoiced never came ·
    `owed` / `credit` money is still due to them / to us · `nothing` no dealings at all."""
    mine = set(Branch.objects.filter(legal_entity=entity).values_list("id", flat=True))
    today = accounting_date()
    a = account(supplier, date.min, date.max, branches=mine if branches is None else mine & branches)
    t, balance = a["totals"], Decimal(a["closing"])
    waiting = sum((Decimal(x["value"]) for x in a["unbilled"]), ZERO)
    why = ("partial" if branches is not None and mine - branches else "nothing" if not a["rows"] and not a["unbilled"] and not a["claims"] and not a["uncounted"] else "unbilled" if waiting
           else "counting" if a["uncounted"] else "claim" if a["claims"]
           else "owed" if balance > 0 else "credit" if balance < 0 else "")
    return {"clear": not why, "why": why, "as_of": today.isoformat(), "bought": str(money(Decimal(t["goods"]) + Decimal(t["cost"]))), "returned": t["return"], "paid": t["payment"],
            "refunded": t["refund"], "balance": a["closing"], "unbilled": str(money(waiting)),
            "claimed": str(money(sum((Decimal(x["value"]) for x in a["claims"]), ZERO))), "uncounted": str(money(sum((Decimal(x["value"]) for x in a["uncounted"]), ZERO))),
            "entity": {"id": entity.id, "name_ar": entity.name_ar, "name_en": entity.name_en, "registration": entity.commercial_registration, "address": entity.address}}
