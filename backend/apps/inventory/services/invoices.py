"""The supplier's invoice, from the draft to the accountant's approval (docs/retail/PURCHASE_INVOICE_DESIGN.md).

  draft → counting      the writer sends it
  counting → accounting the goods are counted in: the ordinary receipts are made (Dr inventory / Cr goods received not invoiced)
  accounting → approved the ordinary bills are made, for what came (Dr goods received not invoiced / Cr payables)
                        or, up to the company's own limit, they are made and paid in cash when the goods come, and checked afterwards
  partial               some of it has not come: a claim on the supplier, beside the books

Nothing is posted here: receipts, bills, landed costs and payments are those of purchasing.py and payables.py. Each receipt has one bill, and
one invoice may have several of both."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import F, Q, Sum
from django.utils import timezone

from apps.accounting.models import FiscalPeriod
from apps.accounting.services.posting import find_open_period
from apps.audit.models import AuditLog
from apps.audit.services.log import record as audit
from apps.core.dates import accounting_date
from apps.core.errors import ConflictError, DomainError
from apps.core.money import cost, money
from apps.finance.services.tax import check_input
from apps.inventory.models import BuyingSettings, GoodsReceipt, GoodsReceiptLine, InvoiceReceipt, InvoiceReceiptLine, InvoiceReplacement, PurchaseInvoice, PurchaseInvoiceLine, PurchaseOrder, Supplier, SupplierBill, SupplierReturnLine
from apps.inventory.services import papers, payables, procurement, products, purchasing
from apps.inventory.services.duties import second_person
from apps.tenancy.models import Branch

ZERO = Decimal("0")
S = PurchaseInvoice.Status
APPROVE = "inventory.bill.approve"
FAR = Decimal("2")       # a price this many times the last one, or this many times less, is asked about: a misread 50 for 5


def _log(inv, step, user, reason="", **data):
    audit(f"inventory.invoice_{step}", tenant_id=inv.tenant_id, actor=user, obj=inv, reason=reason, data={"number": inv.number, **data})


def _lock(inv, *allowed) -> PurchaseInvoice:
    inv = PurchaseInvoice.objects.select_for_update(of=("self",)).select_related("branch", "supplier", "order", "warehouse").get(id=inv.id)
    if inv.status not in allowed:
        raise ConflictError(code="purchase_wrong_status", details={"status": inv.status})
    return inv


def _switched_on():
    if not BuyingSettings.current().invoice_approval:
        raise DomainError(code="invoice_approval_off")


def _reason(text) -> str:
    if not text.strip():
        raise DomainError(code="reason_required")
    return text.strip()


# ---------- the draft ----------
def ref_key(ref: str) -> str:
    """The invoice number as people mean it: INV 0012 = inv-12 = ٠٠١٢ with the same letters."""
    ref = "".join(str(int(c)) if c.isdecimal() else c for c in ref.casefold() if c.isalnum())
    out, digits = "", ""
    for c in ref + " ":
        if c.isdigit():
            digits += c
            continue
        out += (digits.lstrip("0") or "0") if digits else ""
        digits, out = "", out + c
    return out.strip()


def _duplicate(inv) -> None:
    """The same supplier and number, here or in a bill recorded by any other door. Call it with the supplier locked."""
    key = ref_key(inv.supplier_ref)
    if not key:
        return
    year = inv.invoice_date.year if inv.invoice_date else None
    found = [(i.number, i.supplier_ref, i.invoice_date) for i in PurchaseInvoice.objects.filter(supplier_id=inv.supplier_id).exclude(id=inv.id).exclude(status=S.CANCELLED)]
    bills = SupplierBill.objects.filter(invoice__isnull=True).select_related("receipt")
    for b in [*bills.filter(receipt__supplier_id=inv.supplier_id), *bills.filter(supplier_id=inv.supplier_id)]:
        found.append((b.receipt.number if b.receipt_id else b.supplier_ref, b.supplier_ref, b.bill_date))
    for number, ref, on in found:
        if ref_key(ref) == key:
            if not (year and on and on.year != year):
                raise DomainError(code="invoice_duplicate", details={"number": number})
            if not inv.ref_note.strip():
                raise DomainError(code="invoice_number_other_year", details={"number": number})


def _write(inv, v, user) -> None:
    """Header and lines as they are on the paper. Lines that were counted keep their product and what came."""
    lines = v["lines"]
    priced, goods = procurement._price(lines, v.get("discount") or 0)
    old = {ln.id: ln for ln in inv.lines.all()} if inv.id else {}
    order_lines = {ln.id: ln for ln in inv.order.lines.all()} if inv.order_id else {}
    for name in ("supplier_ref", "ref_note", "note"):
        setattr(inv, name, (v.get(name) or "").strip())
    inv.invoice_date, inv.due_date, inv.warehouse = v.get("invoice_date"), v.get("due_date"), v.get("warehouse")
    inv.discount, inv.goods, inv.delivery = money(v.get("discount") or 0), goods, money(v.get("delivery") or 0)
    inv.tax, inv.total = money(v.get("tax") or 0), money(v.get("total") or 0)
    inv.save()
    keep = set()
    for given, x in zip(lines, priced):
        ln, order_line = old.get(given.get("id")), None
        if given.get("id") and (ln is None or ln.id in keep):
            raise DomainError(code="order_line_unknown")
        if given.get("order_line_id"):
            order_line = order_lines.get(given["order_line_id"])
            if order_line is None or order_line.product_id != x.row["product"].id:
                raise DomainError(code="order_line_unknown")
        ln = ln or PurchaseInvoiceLine(tenant_id=inv.tenant_id, invoice=inv)
        if ln.received and (ln.product_id != x.row["product"].id or x.row["qty"] * x.row["unit_factor"] < ln.received):
            raise DomainError(code="invoice_counted", details={"product": ln.product.name_ar})
        for k, val in x.row.items():
            setattr(ln, k, val)
        ln.net, ln.order_line = money(x.net), order_line
        ln.save()
        keep.add(ln.id)
    for ln in old.values():
        if ln.id not in keep:
            if ln.received:
                raise DomainError(code="invoice_counted", details={"product": ln.product.name_ar})
            ln.delete()
    _duplicate(inv)


def _supplier(supplier_id) -> Supplier:
    """Locked, so that the same number cannot be written twice at once."""
    sup = Supplier.objects.select_for_update().filter(id=supplier_id, is_active=True).first()
    if sup is None:
        raise DomainError(code="supplier_unknown")
    return sup


def create(*, branch, user, supplier_id, lines, order=None, **v) -> PurchaseInvoice:
    _switched_on()
    with transaction.atomic():
        sup = _supplier(supplier_id)
        if order is not None and (order.branch_id != branch.id or order.supplier_id != sup.id or order.status not in (PurchaseOrder.Status.APPROVED, PurchaseOrder.Status.PARTIAL,
                                                                                                                         PurchaseOrder.Status.RECEIVED)):
            raise DomainError(code="order_not_receivable")
        inv = PurchaseInvoice(number=procurement._number(branch, "PI", "purchase_invoice"), branch=branch, supplier=sup, order=order, created_by=user)
        _write(inv, {**v, "lines": lines}, user)
        _log(inv, "created", user, total=str(inv.total))
    return inv


def edit(inv, *, user, supplier_id, lines, **v) -> PurchaseInvoice:
    with transaction.atomic():
        sup = _supplier(supplier_id)
        inv = _lock(inv, S.DRAFT)
        if sup.id != inv.supplier_id and (inv.order_id or inv.links.exists()):
            raise DomainError(code="invoice_supplier_fixed")
        inv.supplier, inv.version = sup, inv.version + 1
        _write(inv, {**v, "lines": lines}, user)
        _log(inv, "edited", user, total=str(inv.total))
    return inv


def last_prices(product_ids) -> dict:
    """product id → what one piece cost the last time it was bought."""
    rows = GoodsReceiptLine.objects.filter(product_id__in=product_ids, unit_cost__gt=0).order_by("product_id", "-id").distinct("product_id")
    return dict(rows.values_list("product_id", "unit_cost"))


def far_prices(inv) -> list[dict]:
    """Lines without an order whose price is nothing like the last one. Their price reaches stock and cost of sales before the accountant sees it."""
    lines = [ln for ln in inv.lines.select_related("product") if ln.order_line_id is None and ln.received == 0]
    last, out = last_prices([ln.product_id for ln in lines]), []
    for ln in lines:
        now, was = ln.net / ln.base_qty, last.get(ln.product_id)
        if was and not was / FAR <= now <= was * FAR:
            out.append({"product": ln.product.name_ar, "price": str(cost(now)), "last": str(was)})
    return out


def send(inv, *, user, confirm_prices=False) -> PurchaseInvoice:
    _switched_on()
    with transaction.atomic():
        _supplier(inv.supplier_id)
        inv = _lock(inv, S.DRAFT)
        if not inv.supplier_ref:
            raise DomainError(code="bill_ref_required")
        if inv.invoice_date is None:
            raise DomainError(code="invoice_date_required")
        if inv.total != inv.goods + inv.delivery + inv.tax:
            raise DomainError(code="invoice_total_mismatch", details={"difference": str(money(inv.total - inv.goods - inv.delivery - inv.tax))})
        if inv.tax and not inv.goods + inv.delivery:       # there would be no bill to carry it
            raise DomainError(code="invoice_tax_alone")
        try:                            # before the goods are in, not at the approval
            check_input(inv.branch.legal_entity_id, max(inv.invoice_date, accounting_date()), inv.total, inv.tax)
        except DomainError as e:
            raise DomainError(code="invoice_tax_unregistered") if e.code == "tax_not_registered" else e
        _duplicate(inv)
        far = far_prices(inv)
        if far and not confirm_prices:
            raise DomainError(code="invoice_price_far", details={"lines": far})
        inv.status = S.ACCOUNTING if inv.links.exists() else S.COUNTING
        inv.sent_by, inv.sent_at, inv.reason = user, timezone.now(), ""
        inv.save()
        _log(inv, "sent", user, total=str(inv.total), **({"far_prices": far} if far else {}))
    return inv


def send_back(inv, *, user, reason) -> PurchaseInvoice:
    """To the writer. What was counted stays received. Once a part is billed the paper no longer changes."""
    reason = _reason(reason)
    with transaction.atomic():
        inv = _lock(inv, S.COUNTING, S.ACCOUNTING)
        if inv.bills.exists():
            raise DomainError(code="invoice_part_billed")
        inv.status, inv.reason, inv.version = S.DRAFT, reason, inv.version + 1
        inv.save()
        _log(inv, "sent_back", user, reason=reason)
    return inv


def cancel(inv, *, user, reason) -> PurchaseInvoice:
    reason = _reason(reason)
    with transaction.atomic():
        inv = _lock(inv, S.DRAFT, S.COUNTING)
        if inv.links.exists():          # the goods leave by a supplier return
            raise DomainError(code="invoice_has_goods")
        inv.status, inv.reason = S.CANCELLED, reason
        inv.save()
        papers.let_go(inv)
        _log(inv, "cancelled", user, reason=reason)
    return inv


# ---------- the stock approval ----------
class _Pieces:
    """What was counted of one product, handed out in parts: each part takes its own batches and serial numbers with it."""
    def __init__(self, x):
        self.left = Decimal(x["qty"])
        if self.left <= 0:
            raise DomainError(code="stock_qty_invalid")
        self.batches, self.serials = [dict(b) for b in x.get("batches") or []], list(x.get("serials") or [])

    def take(self, qty) -> dict:
        last = qty == self.left
        serials, self.serials = (self.serials, []) if last else (self.serials[:int(qty)], self.serials[int(qty):])
        batches, need = [], qty
        for b in self.batches:
            n = b["qty"] if last else min(b["qty"], need)
            if n > 0:
                batches.append({**b, "qty": n})
                b["qty"] -= n
                need -= n
        self.left -= qty
        return {"batches": batches, "serials": serials}


def _value(ln, before, had, qty) -> Decimal:
    """What `qty` pieces are worth on the paper after `before` of them that were worth `had`. Running totals, and the last piece takes what is
    left, so the parts add up to the line."""
    if before + qty == ln.base_qty:
        return ln.net - had
    return min(money(ln.net * (before + qty) / ln.base_qty) - money(ln.net * before / ln.base_qty), ln.net - had)


def count(inv, *, user, lines, extras=(), warehouse=None) -> PurchaseInvoice:
    """What really came. lines: [{line_id, qty, batches, serials}] in the product's own unit; extras: products that are not on the paper, with a price.
    Up to three receipts: at the order's price, at the invoice's price, and what came above the invoice."""
    with transaction.atomic():
        inv = _lock(inv, S.COUNTING, S.ACCOUNTING, S.PARTIAL)
        mine = {ln.id: ln for ln in inv.lines.select_related("product", "order_line")}
        if (not lines and not extras) or len({x["line_id"] for x in lines}) != len(lines) or {x["line_id"] for x in lines} - set(mine):
            raise DomainError(code="order_line_unknown" if lines else "receipt_empty")
        by_order, by_invoice, above, links = [], [], [], {"order": [], "invoice": []}
        so_far = compare(inv)["so_far"]      # valued as the approval will, so that rounding never looks like a price difference
        room = {}                          # two lines of the paper can stand for one line of the order
        if inv.order_id:
            PurchaseOrder.objects.select_for_update().get(id=inv.order_id)
            if inv.order.status in (PurchaseOrder.Status.APPROVED, PurchaseOrder.Status.PARTIAL):
                room = {ln.id: ln.base_qty - ln.received for ln in inv.order.lines.all()}
        for x in lines:
            ln, got = mine[x["line_id"]], _Pieces(x)
            products.whole(ln.product, got.left)
            invoiced = min(got.left, ln.open_qty)
            ordered = min(invoiced, room.get(ln.order_line_id, ZERO))
            n, had = so_far[ln.id]
            if ordered > 0:
                if any(o["line_id"] == ln.order_line_id for o in by_order):
                    raise DomainError(code="invoice_order_line_twice", details={"product": ln.product.name_ar})
                room[ln.order_line_id] -= ordered
                by_order.append({"line_id": ln.order_line_id, "qty": ordered, **got.take(ordered)})
                links["order"].append(ln)
            rest = invoiced - ordered
            if rest > 0:
                had += _value(ln, n, had, ordered) if ordered > 0 else ZERO
                v = _value(ln, n + ordered, had, rest)
                by_invoice.append(purchasing.ReceiptLineIn(product_id=ln.product_id, qty=rest, unit_cost=cost(v / rest), value=v, **got.take(rest)))
                links["invoice"].append(ln)
            ln.received += invoiced
            ln.save(update_fields=["received"])
            if got.left > 0:
                more, each = got.left, cost(ln.net / ln.base_qty)
                above.append(purchasing.ReceiptLineIn(product_id=ln.product_id, qty=more, unit_cost=each, **got.take(more)))
        for x in extras:
            if not x.get("unit_cost") or Decimal(x["unit_cost"]) <= 0:
                raise DomainError(code="invoice_extra_price")
            above.append(purchasing.ReceiptLineIn(product_id=x["product_id"], qty=Decimal(x["qty"]), unit_cost=cost(x["unit_cost"]), batches=x.get("batches") or [],
                                                  serials=x.get("serials") or []))
        place = {"user": user, "warehouse": warehouse or inv.warehouse}
        if by_order:
            _link(inv, procurement.receive(inv.order, lines=by_order, **place), links["order"])
        if by_invoice:
            _link(inv, purchasing.receive_goods(branch=inv.branch, supplier_id=inv.supplier_id, lines=by_invoice, **place), links["invoice"], own_price=True)
        if above:
            _link(inv, purchasing.receive_goods(branch=inv.branch, supplier_id=inv.supplier_id, lines=above, **place), extra=True)
        inv.status, inv.counted_by, inv.counted_at, inv.version = S.ACCOUNTING, user, timezone.now(), inv.version + 1
        inv.save()
        _log(inv, "counted", user, receipts=list(inv.links.order_by("receipt_id").values_list("receipt__number", flat=True)))
    return inv


def _link(inv, grn, lines=(), extra=False, own_price=False):
    InvoiceReceipt.objects.create(invoice=inv, receipt=grn, extra=extra)
    for got, ln in zip(grn.lines.order_by("id"), lines):
        InvoiceReceiptLine.objects.create(receipt_line=got, invoice_line=ln, **({"paper_net": ln.net, "paper_qty": ln.base_qty} if own_price else {}))


def take_receipt(inv, receipt, *, user) -> PurchaseInvoice:
    """Goods that are already in stock and had no invoice until now: nothing is counted or received again."""
    with transaction.atomic():
        inv = _lock(inv, S.COUNTING, S.ACCOUNTING, S.PARTIAL)
        grn = GoodsReceipt.objects.select_for_update().get(id=receipt.id)
        if hasattr(grn, "paper") or hasattr(grn, "bill") or grn.branch_id != inv.branch_id or grn.supplier_id != inv.supplier_id:
            raise DomainError(code="invoice_receipt_taken")
        mine = list(inv.lines.select_related("product"))
        came = list(grn.lines.select_related("product").order_by("id"))
        gone = purchasing.returned_qty(came)
        for got in came:
            kept = got.qty - gone.get(got.id, ZERO)
            if kept <= 0:
                continue
            ln = next((x for x in mine if x.product_id == got.product_id and x.open_qty >= kept), None)
            if ln is None:
                raise DomainError(code="invoice_receipt_differs", details={"product": got.product.name_ar})
            ln.received += kept
            ln.save(update_fields=["received"])
            InvoiceReceiptLine.objects.create(receipt_line=got, invoice_line=ln)
        if expected_nothing(grn):
            raise DomainError(code="receipt_all_returned")
        InvoiceReceipt.objects.create(invoice=inv, receipt=grn)
        inv.status, inv.version = S.ACCOUNTING, inv.version + 1
        inv.save()
        _log(inv, "receipt_taken", user, receipt=grn.number)
    return inv


def expected_nothing(grn) -> bool:
    lines = list(grn.lines.all())
    gone = purchasing.returned_qty(lines)
    return all(ln.qty <= gone.get(ln.id, ZERO) for ln in lines)


# ---------- the accounting approval ----------
def waiting(inv):
    return GoodsReceipt.objects.select_related("paper").filter(paper__invoice=inv, bill__isnull=True).order_by("id")


def compare(inv) -> dict:
    """What the approval would record now: per receipt, and per line in quantity and price. The same figures are used to record it."""
    lines = {ln.id: ln for ln in inv.lines.select_related("product")}
    billed = {i: (ln.billed, ln.billed_value) for i, ln in lines.items()}
    receipts, goods, diff = [], ZERO, ZERO
    for grn in waiting(inv):
        rows = list(grn.lines.select_related("product", "paper").order_by("id"))
        gone = purchasing.returned_qty(rows)
        back = defaultdict(lambda: ZERO)
        for r in SupplierReturnLine.objects.filter(receipt_line__in=rows, supplier_return__before_bill=True):
            back[r.receipt_line_id] += r.amount
        out = {"receipt": grn, "extra": grn.paper.extra, "lines": [], "kept": ZERO, "expected": purchasing.expected_bill(grn), "goods": ZERO}
        for got in rows:
            kept, was = got.qty - gone.get(got.id, ZERO), money(got.line_total - back[got.id])
            out["kept"] += kept
            row = {"line": got, "kept": kept, "received_value": was, "invoiced_value": None, "difference": ZERO, "rounding": False}
            if not grn.paper.extra and hasattr(got, "paper"):       # without one, all of it had gone back before the invoice came
                ln = lines[got.paper.invoice_line_id]
                n, had = billed[ln.id]
                v = _value(ln, n, had, kept)
                billed[ln.id] = n + kept, had + v
                row |= {"invoiced_value": v, "difference": v - was, "invoice_line": ln.id,
                        # received at this line's price, and the line has not changed: what differs is how the parts were rounded
                        "rounding": (got.paper.paper_net, got.paper.paper_qty) == (ln.net, ln.base_qty)}
                out["goods"] += v
            out["lines"].append(row)
        receipts.append(out)
        goods += out["goods"]
        diff += sum((abs(x["difference"]) for x in out["lines"] if not x["rounding"]), ZERO)
    live = [r for r in receipts if r["kept"] > 0 and not r["extra"]]
    delivery = inv.delivery if live and not inv.bills.exists() else ZERO
    base = inv.goods + inv.delivery
    tax = money(inv.tax * (inv.taxed + goods + delivery) / base) - inv.tax_billed if base and live else ZERO
    claim = [(ln, money(ln.net - ln.net * (ln.base_qty - ln.open_qty) / ln.base_qty)) for ln in lines.values() if ln.open_qty > 0]
    return {"receipts": receipts, "goods": goods, "delivery": delivery, "tax": tax, "amount": goods + delivery + tax, "difference": diff, "claim": claim, "so_far": billed,
            "revalues": bool(delivery or any(x["difference"] for r in receipts for x in r["lines"])),        # calling extras free does so too
            "extras": [r for r in receipts if r["extra"] and r["kept"] > 0]}


def posting_date(inv, chosen=None, *, revalues):
    """In the books on the later of the invoice and its goods; in the first open period after, when that one is closed.
    revalues: the approval changes what stock is worth. That is shared over what is left and what was sold by now, so it belongs to today: dated
    back, a month would get a cost of sales for pieces it did not sell."""
    today = accounting_date()
    first = max([inv.invoice_date, *waiting(inv).values_list("received_on", flat=True)])
    if first > today:
        raise DomainError(code="invoice_in_future")
    if revalues:
        first = chosen = chosen or today
        if chosen != today:
            raise DomainError(code="invoice_revalued_today")
    entity = inv.branch.legal_entity_id
    if chosen is not None:
        if not first <= chosen <= today:
            raise DomainError(code="invoice_posting_date", details={"from": str(first), "to": str(today)})
        find_open_period(entity, chosen)
        return chosen
    try:
        find_open_period(entity, first)
        return first
    except DomainError as e:
        if e.code != "period_closed":
            raise
    later = FiscalPeriod.objects.filter(legal_entity_id=entity, start_date__gt=first, start_date__lte=today, status=FiscalPeriod.Status.OPEN).order_by("start_date").first()
    if later is None:
        find_open_period(entity, today)     # opens the year when it is a new one, or says that it is closed
        return today
    return later.start_date


def approve(inv, *, user, version, amount, may_accept, reason="", posted_on=None, extras=None) -> PurchaseInvoice:
    """version and amount: what the approver had on the screen. may_accept: they may accept a difference, which needs a reason.
    extras: receipt id → "free" or "later", for what came above the invoice."""
    extras, reason = extras or {}, reason.strip()
    with transaction.atomic():
        inv = _lock(inv, S.ACCOUNTING)
        list(GoodsReceipt.objects.select_for_update(of=("self",)).filter(paper__invoice=inv).order_by("id"))       # a supplier return waits, or is seen here
        plan = compare(inv)
        if version != inv.version or money(amount) != plan["amount"]:
            raise ConflictError(code="invoice_changed", details={"amount": str(plan["amount"])})
        alone = second_person(inv.tenant_id, user, _hands(inv), APPROVE, places=[(inv.branch_id, inv.warehouse_id)])
        undecided = [r["receipt"].number for r in plan["extras"] if extras.get(r["receipt"].id) not in ("free", "later")]
        if undecided:
            raise DomainError(code="invoice_extra_undecided", details={"receipts": undecided})
        free = any(extras[r["receipt"].id] == "free" for r in plan["extras"])
        if plan["difference"] or free:
            if not may_accept:
                raise DomainError(code="invoice_difference_right")
            _reason(reason)
        on = _book(inv, plan, user=user, extras=extras, reason=reason, posted_on=posted_on)
        inv.approved_by, inv.approved_at, inv.alone = user, timezone.now(), inv.alone or alone
        inv.save()
        _log(inv, "approved", user, reason=reason, amount=str(plan["amount"]), difference=str(plan["difference"]), claim=str(sum((v for _, v in plan["claim"]), ZERO)), alone=alone,
             posted_on=str(on), extras={r["receipt"].number: extras[r["receipt"].id] for r in plan["extras"]})
    return inv


def _book(inv, plan, *, user, extras, reason, posted_on):
    """The bills of what came, as `plan` says. The caller has locked the invoice and decided that they may be made."""
    free = any(extras[r["receipt"].id] == "free" for r in plan["extras"])
    live = [r for r in plan["receipts"] if r["kept"] > 0 and not r["extra"]]
    if not live and inv.delivery and not inv.bills.exists():
        raise DomainError(code="invoice_delivery_alone")       # owed or not, it would be a cost of the period: there are no goods to carry it
    paper = {"supplier_ref": inv.supplier_ref, "bill_date": inv.invoice_date, "user": user, "invoice": inv, "due_date": _due(inv)}
    revalues = free or plan["revalues"]
    on = posting_date(inv, posted_on, revalues=revalues) if live or plan["extras"] else None
    taxed, worth = inv.taxed, {}
    base = inv.goods + inv.delivery
    for r in live:
        taxed += r["goods"]
        tax = money(inv.tax * taxed / base) - inv.tax_billed if base else ZERO
        shares = {x["line"].id: x["difference"] for x in r["lines"]}
        differs = any(shares.values())
        purchasing.record_bill(receipt=r["receipt"], amount=r["goods"] + tax, tax=tax, accept_difference=differs, note=reason or ("فرق تقريب / Rounding" if differs else ""), posted_on=on,
                               shares=shares if differs else None, **paper)
        inv.tax_billed += tax
        worth |= {x["line"].id: x["invoiced_value"] or ZERO for x in r["lines"]}
        for x in r["lines"]:
            if "invoice_line" in x:
                PurchaseInvoiceLine.objects.filter(id=x["invoice_line"]).update(billed=F("billed") + x["kept"], billed_value=F("billed_value") + x["invoiced_value"])
                InvoiceReceiptLine.objects.filter(receipt_line=x["line"]).update(value=x["invoiced_value"], qty=x["kept"])
    if plan["delivery"]:
        taxed += plan["delivery"]
        tax = money(inv.tax * taxed / base) - inv.tax_billed
        payables.add_landed_cost(receipts=[r["receipt"] for r in live], supplier_id=inv.supplier_id, kind="freight", amount=plan["delivery"] + tax, tax=tax,
                                 method="value" if any(worth.values()) else "qty", worth=worth, posted_on=on, note=inv.number, **paper)
        inv.tax_billed += tax
    for r in plan["extras"]:
        if extras[r["receipt"].id] == "free":
            purchasing.record_bill(receipt=r["receipt"], amount=ZERO, accept_difference=True, note=reason, posted_on=on, **paper)
        else:                                                   # its own invoice takes it later
            InvoiceReceipt.objects.filter(receipt=r["receipt"]).delete()
    _settle_replaced(inv, user)
    inv.taxed = taxed
    inv.status = S.PARTIAL if plan["claim"] else S.APPROVED if inv.bills.exists() else S.CLOSED
    inv.version += 1
    inv.save()
    return on


def _settle_replaced(inv, user) -> None:
    """Goods that went back after their bill was paid left a credit with the supplier. The bill of the goods that replaced them is its other side:
    without this the paper would show as owed again, and could be paid twice."""
    for x in inv.replacements.select_related("supplier_return").order_by("id"):
        for b in inv.bills.order_by("id"):
            use = min(payables.open_credit(x.supplier_return), purchasing.bill_balance(b))
            if use > 0:
                payables.use_credit(doc=x.supplier_return, bill=b, amount=use, user=user)


def _hands(inv) -> set:
    """Everybody who wrote it, changed it, sent it or brought its goods in."""
    edited = AuditLog.objects.filter(tenant_id=inv.tenant_id, object_type="PurchaseInvoice", object_id=str(inv.id),
                                     action__in=["inventory.invoice_edited", "inventory.invoice_sent", "inventory.invoice_counted", "inventory.invoice_receipt_taken"])
    return {inv.created_by_id, *edited.values_list("actor_id", flat=True), *inv.links.values_list("receipt__created_by_id", flat=True)}


def _due(inv):
    if inv.due_date is None and inv.supplier.credit_days is not None:
        return inv.invoice_date + timedelta(days=inv.supplier.credit_days)
    return inv.due_date


def drop_claim(inv, *, user, line_id, reason) -> PurchaseInvoice:
    """The missing pieces will not come and are no longer asked for: a credit note arrived, or it is given up. They were never owed, so nothing is posted."""
    reason = _reason(reason)
    with transaction.atomic():
        inv = _lock(inv, S.PARTIAL)
        ln = inv.lines.filter(id=line_id).first()
        if ln is None or ln.open_qty <= 0:
            raise DomainError(code="order_line_unknown")
        gone = ln.open_qty
        ln.dropped += gone
        ln.save(update_fields=["dropped"])
        if not any(x.open_qty > 0 for x in inv.lines.all()):
            inv.status = S.APPROVED if inv.bills.exists() else S.CLOSED
        inv.version += 1
        inv.save()
        _log(inv, "claim_dropped", user, reason=reason, product=ln.product_id, qty=str(gone))
    return inv


def expect_replacement(inv, doc, *, user) -> PurchaseInvoice:
    """The supplier replaces what went back instead of crediting it: those pieces are open again on their lines. Nothing is posted: the return
    did that, and the new pieces are counted, approved and billed like any that were missing."""
    with transaction.atomic():
        inv = _lock(inv, S.ACCOUNTING, S.PARTIAL, S.APPROVED, S.CLOSED)
        link = InvoiceReceipt.objects.filter(invoice=inv, receipt_id=doc.receipt_id, extra=False, created_at__lte=doc.created_at).first()
        if link is None or InvoiceReplacement.objects.filter(supplier_return=doc).exists():
            raise DomainError(code="invoice_not_replaced")
        InvoiceReplacement.objects.create(invoice=inv, supplier_return=doc, created_by=user)
        for back in doc.lines.select_related("receipt_line__paper"):
            ln = PurchaseInvoiceLine.objects.get(id=back.receipt_line.paper.invoice_line_id)
            ln.received -= back.qty
            if not doc.before_bill:              # billed, and credited since
                ln.billed -= back.qty
                ln.billed_value -= back.amount
                inv.taxed -= back.amount
            ln.save()
        if not doc.before_bill:
            inv.tax_billed -= doc.tax
        if inv.status != S.ACCOUNTING:
            inv.status = S.PARTIAL
        inv.version += 1
        inv.save()
        _log(inv, "replacement", user, supplier_return=doc.number)
    return inv


# ---------- payment ----------
def balance(inv) -> Decimal:
    return sum((purchasing.bill_balance(b) for b in inv.bills.all()), ZERO)


def pay(inv, *, user, amount, method="transfer", reference="", bank_id=None) -> PurchaseInvoice:
    """One payment of the paper, shared over its bills in the order they were recorded."""
    with transaction.atomic():
        inv = _lock(inv, S.PARTIAL, S.APPROVED, S.ACCOUNTING, S.COUNTING)
        left, owed = money(amount), balance(inv)
        if left <= 0 or left > owed:
            raise DomainError(code="overpayment", details={"balance": str(owed)})
        first = None
        for b in inv.bills.order_by("id"):
            part = min(left, purchasing.bill_balance(b))
            if part > 0:
                paid = purchasing.pay_bill(bill=b, amount=part, reference=reference, user=user, method=method, bank_id=bank_id, part_of=first)
                first = first or paid
                left -= part
        _log(inv, "paid", user, amount=str(money(amount)), method=method)
    return inv


# ---------- cash when the goods come ----------
def cash_left(inv) -> Decimal:
    """What may still be handed to this supplier today without an approval, in the whole company."""
    used = PurchaseInvoice.objects.filter(supplier_id=inv.supplier_id, cash_on=accounting_date()).aggregate(s=Sum("cash_paid"))["s"] or ZERO
    return max(ZERO, (BuyingSettings.current().cash_limit or ZERO) - used)


def branch_cash_left(inv) -> Decimal:
    """What may still leave this branch's drawers today for all suppliers together: a limit for each supplier alone is passed by inventing suppliers."""
    used = PurchaseInvoice.objects.filter(branch_id=inv.branch_id, cash_on=accounting_date()).aggregate(s=Sum("cash_paid"))["s"] or ZERO
    return max(ZERO, (BuyingSettings.current().cash_day_limit or ZERO) - used)


def known_supplier(inv) -> bool:
    """Somebody of the accounts has accepted an invoice of this supplier before, or found its cash right."""
    return PurchaseInvoice.objects.filter(supplier_id=inv.supplier_id).exclude(id=inv.id).filter(
        Q(approved_by__isnull=False) | Q(checked_by__isnull=False, cash_problem=False)).exists()


def cash_allowed(inv, plan, user) -> bool:
    """The money leaves before anybody has approved, so nothing may be left to decide: the whole first delivery, received today, at the prices it was
    received at, with its paper attached and inside the day's limit. The whole bill, because a part would put a debt in the books that nobody approved.
    And never by one person from the first line to the drawer, as long as somebody else could do a part of it. True: nobody else could."""
    live = [r for r in plan["receipts"] if r["kept"] > 0]
    if inv.status != S.ACCOUNTING or inv.bills.exists() or not live or plan["amount"] <= 0:
        raise DomainError(code="invoice_cash_first_only")
    if not known_supplier(inv):
        raise DomainError(code="invoice_cash_new_supplier")
    if problems().filter(supplier_id=inv.supplier_id).exists():
        raise DomainError(code="invoice_cash_problem_first")
    if plan["extras"] or plan["difference"]:
        raise DomainError(code="invoice_cash_undecided")
    if any(r["receipt"].received_on != accounting_date() for r in live):
        raise DomainError(code="invoice_cash_today")
    if not inv.files.exists():
        raise DomainError(code="invoice_cash_paper")
    if plan["amount"] > (left := cash_left(inv)):
        raise DomainError(code="invoice_cash_limit", details={"left": str(left)})
    if plan["amount"] > (left := branch_cash_left(inv)):
        raise DomainError(code="invoice_cash_day_limit", details={"left": str(left)})
    if _hands(inv) - {user.id}:
        return False
    try:
        return second_person(inv.tenant_id, user, {user.id}, "inventory.purchase", places=[(inv.branch_id, inv.warehouse_id)])
    except DomainError as e:
        raise DomainError(code="invoice_cash_alone") from e


def pay_on_arrival(inv, *, user, version, amount) -> PurchaseInvoice:
    """Cash from the open drawer for goods that have just been counted in. In the books at once, because the money has left; it then waits for the
    accountant's check, which changes no entry."""
    from apps.pos.services.sales import expected_cash, open_session_for
    _switched_on()
    with transaction.atomic():
        inv = _lock(inv, S.ACCOUNTING)
        Supplier.objects.select_for_update().get(id=inv.supplier_id)            # two at once would both see the same limit
        Branch.objects.select_for_update(no_key=True).get(id=inv.branch_id)     # and two suppliers the same total of the branch
        list(GoodsReceipt.objects.select_for_update(of=("self",)).filter(paper__invoice=inv).order_by("id"))
        plan = compare(inv)
        if version != inv.version or money(amount) != plan["amount"]:
            raise ConflictError(code="invoice_changed", details={"amount": str(plan["amount"])})
        alone = cash_allowed(inv, plan, user)
        _duplicate(inv)
        _book(inv, plan, user=user, extras={}, reason="", posted_on=None)
        if balance(inv) != plan["amount"]:                   # a credit of this supplier covered some of it
            raise DomainError(code="invoice_cash_undecided")
        session = open_session_for(inv.branch_id, lock=True)
        if session is None:
            raise DomainError(code="no_open_session")
        if plan["amount"] > expected_cash(session):          # no amount in the answer: whoever counts the drawer blind may be the one who pays
            raise DomainError(code="invoice_cash_drawer")
        inv.cash_paid, inv.cash_on, inv.cash_by, inv.alone = plan["amount"], accounting_date(), user, inv.alone or alone
        inv.save()
        _log(inv, "cash_on_arrival", user, amount=str(plan["amount"]), alone=alone)
        return pay(inv, user=user, amount=plan["amount"], method="cash")


def unchecked():
    return PurchaseInvoice.objects.filter(cash_on__isnull=False, checked_by__isnull=True)


def check_cash(inv, *, user, problem, note="") -> PurchaseInvoice:
    """Looked at by somebody who neither wrote, counted nor paid it. A problem is put right by a supplier return and a refund, not here."""
    note = _reason(note) if problem else note.strip()
    with transaction.atomic():
        inv = _lock(inv, S.PARTIAL, S.APPROVED, S.ACCOUNTING, S.CLOSED)
        if inv.cash_on is None or inv.checked_by_id:
            raise DomainError(code="invoice_cash_checked")
        alone = second_person(inv.tenant_id, user, _hands(inv) | {inv.cash_by_id}, APPROVE, places=[(inv.branch_id, inv.warehouse_id)])
        inv.checked_by, inv.checked_at, inv.cash_problem, inv.check_note, inv.alone = user, timezone.now(), problem, note, inv.alone or alone
        inv.version += 1
        inv.save()
        _log(inv, "cash_checked", user, reason=note, problem=problem, alone=alone)
    return inv


def problems():
    """Found at the check and not put right yet."""
    return PurchaseInvoice.objects.filter(cash_problem=True, settled_by__isnull=True)


def settle_cash(inv, *, user, note) -> PurchaseInvoice:
    """What was done about the problem, in words. The return and the refund are documents of their own; this posts nothing."""
    note = _reason(note)
    with transaction.atomic():
        inv = _lock(inv, S.PARTIAL, S.APPROVED, S.ACCOUNTING, S.CLOSED)
        if not inv.cash_problem or inv.settled_by_id:
            raise DomainError(code="invoice_cash_no_problem")
        alone = second_person(inv.tenant_id, user, _hands(inv) | {inv.cash_by_id}, APPROVE, places=[(inv.branch_id, inv.warehouse_id)])
        inv.settled_by, inv.settled_at, inv.settled_note, inv.alone = user, timezone.now(), note, inv.alone or alone
        inv.version += 1
        inv.save()
        _log(inv, "cash_settled", user, reason=note, alone=alone)
    return inv


def may_switch_off() -> None:
    """Nothing may be left half way: with the switch off, nobody could finish it."""
    n = PurchaseInvoice.objects.filter(status__in=[S.DRAFT, S.COUNTING, S.ACCOUNTING, S.PARTIAL]).count() + (unchecked() | problems()).exclude(status__in=[S.ACCOUNTING, S.PARTIAL]).count()
    if n:
        raise DomainError(code="invoice_approval_waiting", details={"count": n})
