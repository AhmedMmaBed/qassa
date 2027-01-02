"""Costs of bringing goods in, goods sent back, and what is owed to each supplier.

  landed cost      Dr inventory (pieces still in stock) / cost of sales (pieces sold)    Cr payables of the carrier, customs agent …
  return           Dr payables (or goods-received-not-invoiced, before the invoice)      Cr inventory at average cost; the difference: see _send_line
  refund           Dr cash or bank                                                       Cr payables
A debit note used on another bill moves nothing between accounts: both sides are payables of the same supplier."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum

from apps.accounting.services import banks
from apps.accounting.services.posting import Line, post_entry
from apps.audit.services.log import record as audit
from apps.core.dates import accounting_date
from apps.core.errors import DomainError
from apps.core.money import allocate, money
from apps.core.services.infra import next_number
from apps.finance.services.tax import check_input
from apps.inventory.models import (BatchLevel, GoodsReceipt, GoodsReceiptLine, InvoiceReceiptLine, LandedCost, LandedCostLine, PurchaseOrder, StockLevel, StockMove, StockMoveBatch, StockMoveSerial, Supplier, SupplierBill, SupplierPayment,
                                   SupplierRefund, SupplierReturn, SupplierReturnLine)
from apps.inventory.services import carrying, layers, purchasing, stock

ZERO = Decimal("0.000")


def _raise(code):
    raise DomainError(code=code)


def _sum(qs, f="amount") -> Decimal:
    return qs.aggregate(s=Sum(f))["s"] or ZERO


# ---------- landed cost ----------
def landed_shares(receipts, amount, method, worth=None) -> dict:
    """receipt line id → its part of the cost, by value or by quantity, counting only what was not sent back.
    Goods at actual cost count whole: it is known which piece went back, and its part is a cost in either order.
    worth: receipt line id → what the supplier's invoice says it is worth, when that is known."""
    lines = list(GoodsReceiptLine.objects.filter(receipt__in=receipts).select_related("product").order_by("id"))
    gone = purchasing.returned_qty(lines)
    kept = {ln.id: ln.qty if ln.product.actual_cost else ln.qty - gone.get(ln.id, ZERO) for ln in lines}
    weights = [kept[ln.id] if method == LandedCost.Method.QTY else worth[ln.id] if worth is not None else ln.line_total * kept[ln.id] / ln.qty for ln in lines]
    if sum(weights, ZERO) <= 0:
        raise DomainError(code="landed_nothing_to_carry")
    return {ln.id: v for ln, v in zip(lines, allocate(amount, weights)) if v}


def add_landed_cost(*, receipts: list[GoodsReceipt], supplier_id, kind, amount, method, supplier_ref, user, note="", due_date=None, tax=0,
                    invoice=None, bill_date=None, posted_on=None, worth=None) -> LandedCost:
    """amount: the whole bill. The tax inside it is claimed back, so only the rest is carried by the goods.
    invoice, bill_date, posted_on, worth: given when it is the delivery on a purchase invoice."""
    amount, tax = money(amount), money(tax or 0)
    if amount <= 0 or kind not in LandedCost.Kind.values or method not in LandedCost.Method.values:
        raise DomainError(code="amount_invalid")
    if not receipts or len({r.branch.legal_entity_id for r in receipts}) != 1:
        raise DomainError(code="landed_one_company")
    for branch in {r.branch for r in receipts}:
        purchasing.needs_invoice(invoice, branch)
    supplier = Supplier.objects.filter(id=supplier_id, is_active=True).first() or _raise("supplier_unknown")
    if not supplier_ref.strip():
        raise DomainError(code="bill_ref_required")
    today = accounting_date()
    bill_date, posted_on = bill_date or today, posted_on or today
    check_input(receipts[0].branch.legal_entity_id, posted_on, amount, tax)
    if due_date is None and supplier.credit_days is not None:
        due_date = bill_date + timedelta(days=supplier.credit_days)
    with transaction.atomic():
        receipts = list(GoodsReceipt.objects.select_for_update(of=("self",)).select_related("branch").filter(id__in=[r.id for r in receipts]).order_by("id"))
        branch, shares = receipts[0].branch, landed_shares(receipts, amount - tax, method, worth)
        bill = SupplierBill.objects.create(supplier=supplier, branch=branch, invoice=invoice, supplier_ref=supplier_ref.strip(), amount=amount, tax=tax, bill_date=bill_date, due_date=due_date,
                                           created_by=user)
        doc = LandedCost.objects.create(number=f"LC-{today.year}-{next_number(branch.tenant_id, f'landed:{today.year}'):06d}", kind=kind, method=method, bill=bill,
                                        note=note.strip(), created_by=user)
        lines = []
        for r in receipts:
            mine = {i: v for i, v in shares.items() if i in set(r.lines.values_list("id", flat=True))}
            parts = purchasing.spread_cost(r, mine, whole=True) if mine else []
            lines += purchasing.spread_lines(r, parts, f"{kind} {doc.number}", kind="landed", user=user)
            for p in parts:
                LandedCostLine.objects.create(landed_cost=doc, receipt_line=p["line"], amount=mine[p["line"].id], to_stock=sum((v for _, v in p["to_stock"]), ZERO) - p["lost"])
        if tax:
            lines.append(Line("TAX_INPUT", debit=tax, branch_id=branch.id))
        lines.append(Line("AP_SUPPLIERS", credit=amount, branch_id=branch.id))
        post_entry(legal_entity_id=branch.legal_entity_id, entry_date=posted_on, user=user, kind="auto", branch_id=branch.id, source_type="inventory.bill",
                   source_id=str(bill.id), event_type="bill.recorded", memo=f"{doc.number} {supplier.name} {bill.supplier_ref}", lines=lines)
        audit("inventory.landed_cost", tenant_id=branch.tenant_id, actor=user, obj=doc, data={"amount": str(amount), "receipts": [r.number for r in receipts]})
    return doc


# ---------- returns ----------
def _own_batches(receipt, line, qty, warehouse) -> list | None:
    """The batches this receipt brought, as far as they are still in this place. None: it came without batches."""
    if not line.product.track_batch:
        return None
    came = list(dict.fromkeys(StockMoveBatch.objects.filter(move__source_type="inventory.grn", move__source_id=str(receipt.id), move__product_id=line.product_id)
                              .order_by("id").values_list("batch_id", flat=True)))
    if not came:
        return None
    here = {x.batch_id: x for x in BatchLevel.objects.select_related("batch").filter(batch_id__in=came, qty__gt=0, level__branch_id=receipt.branch_id, level__warehouse=warehouse)}
    out, left = [], qty
    for x in (here[b] for b in came if b in here):
        if left > 0:
            out.append({"batch": x.batch, "qty": min(left, x.qty)})
            left -= out[-1]["qty"]
    if left > 0:
        raise DomainError(code="return_batch_gone", details={"product": line.product.name_ar, "available": str(qty - left)})
    return out


def _own_serials(receipt, line, serials):
    if not line.product.track_serial or not serials:
        return
    for text in serials:
        s = stock.find_serial(text)
        if s and not StockMoveSerial.objects.filter(serial=s, move__source_type="inventory.grn", move__source_id=str(receipt.id)).exists():
            raise DomainError(code="serial_other_receipt", details={"serial": s.serial})


def _billed_back(receipt, bill, gone, rows) -> tuple[list, Decimal]:
    """(value of each line, tax) of goods sent back after the invoice, at what the invoice charged for them, which may differ from
    the receipt. Running totals: when everything is back, the whole invoice is."""
    papers = {x.receipt_line_id: x for x in InvoiceReceiptLine.objects.filter(receipt_line__receipt=receipt, value__isnull=False)}
    if papers:                       # the invoice is known line by line: each piece goes back at its own price
        charged, values, before = bill.amount - bill.tax, [], ZERO
        early = dict(SupplierReturnLine.objects.filter(receipt_line__receipt=receipt, supplier_return__before_bill=True).values_list("receipt_line_id").annotate(s=Sum("qty")))

        def worth(i, qty):
            x = papers.get(i)
            return money(x.value * (qty - early.get(i, ZERO)) / x.qty) if x and x.qty else ZERO
        for i in papers:
            before += worth(i, gone.get(i, ZERO)) if gone.get(i) else ZERO
        for ln, qty, _, _ in rows:
            was = gone.get(ln.id, ZERO)
            values.append(worth(ln.id, was + qty) - (worth(ln.id, was) if was else ZERO))
        ours = sum(values, ZERO)
        return values, money(bill.tax * (before + ours) / charged) - money(bill.tax * before / charged) if charged else ZERO
    asked, ours = purchasing.expected_bill(receipt), sum((v for _, _, v, _ in rows), ZERO)
    if not asked:
        return [v for _, _, v, _ in rows], ZERO
    charged = bill.amount - bill.tax
    before = sum((money(ln.line_total * gone.get(ln.id, ZERO) / ln.qty) for ln in receipt.lines.all()), ZERO) - (receipt.total - asked)

    def part(whole):
        return money(whole * (before + ours) / asked) - money(whole * before / asked)
    net = part(charged)
    return allocate(net, [v for _, _, v, _ in rows]) if ours else [ZERO for _ in rows], part(bill.tax)


def _freight(line, qty) -> Decimal:
    """The landed cost these pieces carry."""
    out = ZERO
    for x in line.landed.select_related("landed_cost"):
        had = line.qty - (_sum(line.returns.filter(supplier_return__created_at__lt=x.landed_cost.created_at), "qty"))
        if had > 0:
            out += x.amount * qty / had
    return out


def _send_line(receipt, ln, qty, value, place, ledger, doc, *, reason, user, batches, serials) -> None:
    """One product out of stock. `value` comes back from the supplier; the pieces leave at the average cost of the place, and the
    difference is put right where the goods that shared that average are now:
      written down since they came   their share of that loss is given back
      still in stock                 it is corrected in their value, in every place they were moved to
      sold or used                   cost of sales
    Freight and customs paid on the returned pieces are lost, so that part is a cost whatever is left."""
    inv, cost, br = purchasing.INV_ROLE[ln.product.kind], purchasing.COST_ROLE[ln.product.kind], receipt.branch_id
    freight, downs = _freight(ln, qty), carrying.written_down(receipt, ln.product_id)
    down, note = downs[place], dict(user=user, source=doc.number, reason=reason)
    back = rest = ZERO
    here = StockLevel.objects.filter(branch_id=place[0], warehouse_id=place[1], product_id=ln.product_id).first()     # None: never held here, refused below
    if down.active:
        back = max(money(min(value + freight - down.floor * qty, down.lost)), ZERO)
        if back:
            stock.revalue(here, back, kind="writedown", **note)
            down.lost -= back
            ledger[inv, br] += back
            ledger["INVENTORY_LOSSES", br] -= back
    move = stock.issue(branch_id=place[0], warehouse_id=place[1], product_id=ln.product_id, qty=qty, kind=StockMove.Kind.SUPPLIER,
                       source=("inventory.supplier_return", doc.id), user=user, reason=reason, batches=batches, serials=serials)
    ledger[inv, br] += move.value                         # negative: a credit
    left = value + move.value
    if back and here.qty > qty:                           # it goes with these pieces alone; the average left part of it behind
        rest = money(back * (here.qty - qty) / here.qty)
        if rest:
            stock.revalue(StockLevel.objects.get(id=here.id), -rest, kind="return", **note)
            ledger[inv, br] -= rest
            left -= rest
    wrong = left + freight
    # the pieces were carried at what they were written down to. What the average took above that came from newer goods on the same shelf, and goes back to them
    newer = max(rest - back - move.value - down.floor * qty, ZERO) if down.active or back else ZERO
    places, sold = carrying.reach(receipt, ln.product_id, place, move)
    pieces = sum((n for _, n in places), ZERO) + sold
    for lvl, n in places:
        v = money(max(-wrong * n / pieces, -lvl.value))      # + the pieces left are worth more than they are carried at
        if not v:
            continue
        loss = ZERO
        if v > 0:
            loss = carrying.change(lvl, v, downs[lvl.branch_id, lvl.warehouse_id], kind="return", free=money(newer * n / pieces), **note)
        else:
            stock.revalue(lvl, v, kind="return", **note)
        ledger[inv, lvl.branch_id] += v - loss
        ledger["INVENTORY_LOSSES", lvl.branch_id] += loss
        left += v
    ledger[cost, br] -= left


def _send_layers(receipt, ln, qty, value, place, ledger, doc, *, reason, user, batches, serials) -> None:
    """The same, first in, first out (FIFO_COSTING_DESIGN.md, section 5): the receipt's own pieces leave. Shelves and older sales that held them on
    paper get other pieces for them, and the difference in value goes to the place or the account of whoever held them."""
    inv, cost, br = purchasing.INV_ROLE[ln.product.kind], purchasing.COST_ROLE[ln.product.kind], receipt.branch_id
    move = stock.issue(branch_id=place[0], warehouse_id=place[1], product_id=ln.product_id, qty=qty, kind=StockMove.Kind.SUPPLIER, root=layers.root(ln),
                       source=("inventory.supplier_return", doc.id), user=user, reason=reason, batches=batches, serials=serials)
    down = sum((u.written_down for u in move.took_layers), ZERO)
    ledger[inv, br] += move.value
    ledger["INVENTORY_LOSSES", br] -= down                # booked when they were written down; the supplier pays for them after all
    ledger[cost, br] += down - move.value - value         # lost freight, or a price difference
    for s in move.swaps:
        ledger[inv, br] -= s.change
        if s.held_by is None:
            ledger[inv, s.gives.layer.level.branch_id] += s.change
        else:
            ledger[purchasing.charged_to(s.held_by.move, inv, cost), s.held_by.move.branch_id] += s.change


def send_back(*, receipt: GoodsReceipt, lines, reason, user, warehouse=None) -> SupplierReturn:
    """lines: [{line_id, qty, batches, serials}]. The debit note is at the price paid (the invoice's, once there is one); stock leaves at its average cost."""
    if not reason.strip():
        raise DomainError(code="reason_required")
    if not lines or len({x["line_id"] for x in lines}) != len(lines):
        raise DomainError(code="receipt_empty")
    if warehouse is not None and warehouse.branch_id != receipt.branch_id:
        raise DomainError(code="warehouse_unknown")
    today = accounting_date()
    with transaction.atomic():
        receipt = GoodsReceipt.objects.select_for_update(of=("self",)).select_related("branch", "supplier").get(id=receipt.id)
        mine = {ln.id: ln for ln in receipt.lines.select_related("product")}
        if {x["line_id"] for x in lines} - set(mine):
            raise DomainError(code="order_line_unknown")
        gone, rows = purchasing.returned_qty(mine.values()), []
        for x in lines:
            ln, qty = mine[x["line_id"]], Decimal(x["qty"])
            before = gone.get(ln.id, ZERO)
            if qty <= 0 or before + qty > ln.qty:
                raise DomainError(code="return_too_much", details={"product": ln.product.name_ar, "left": str(ln.qty - before)})
            rows.append((ln, qty, money(ln.line_total * (before + qty) / ln.qty) - money(ln.line_total * before / ln.qty), x))
        bill = SupplierBill.objects.select_for_update().filter(receipt=receipt).first()       # before the stock and the period, like a payment does
        place = (receipt.branch_id, warehouse.id if warehouse else None)
        goods = {ln.product_id for ln, *_ in rows}           # wherever they are: the difference may have to be corrected there too
        stock.lock_everywhere(goods, receipt.branch.legal_entity_id)
        values, tax = _billed_back(receipt, bill, gone, rows) if bill else ([v for _, _, v, _ in rows], ZERO)
        net = money(sum(values, ZERO))
        total = net + tax
        doc = SupplierReturn.objects.create(number=f"DN-{today.year}-{next_number(receipt.tenant_id, f'debit_note:{today.year}'):06d}", receipt=receipt,
                                            warehouse=warehouse, before_bill=bill is None, returned_on=today, total=total, tax=tax, reason=reason.strip(), created_by=user)
        ledger = defaultdict(lambda: ZERO)
        for (ln, qty, _, x), value in zip(rows, values):
            SupplierReturnLine.objects.create(supplier_return=doc, receipt_line=ln, qty=qty, amount=value)
            _own_serials(receipt, ln, x.get("serials"))
            batches = x.get("batches") or _own_batches(receipt, ln, qty, warehouse)
            leave = _send_layers if layers.used(receipt.branch.legal_entity, ln.product) else _send_line
            leave(receipt, ln, qty, value, place, ledger, doc, reason=reason.strip(), user=user, batches=batches, serials=x.get("serials") or [])
            stock.cancel_buy_back([stock.find_serial(text) for text in x.get("serials") or ()], source=("inventory.grn", receipt.id), user=user)
        br = receipt.branch_id
        out = [Line("GRNI" if bill is None else "AP_SUPPLIERS", debit=total, branch_id=br)] if total else []
        if tax:
            out.append(Line("TAX_INPUT", credit=tax, branch_id=br))
        out += [Line(role, branch_id=at, **({"debit": v} if v > 0 else {"credit": -v})) for (role, at), v in ledger.items() if v]
        if out:
            post_entry(legal_entity_id=receipt.branch.legal_entity_id, entry_date=today, user=user, kind="auto", branch_id=br, source_type="inventory.supplier_return",
                       source_id=str(doc.id), event_type="goods.returned", memo=f"{doc.number} {receipt.supplier.name} {receipt.number}", lines=out)
        if bill is not None and total:           # first against the bill it came with
            use = min(total, purchasing.bill_balance(bill))
            if use > 0:
                _apply(doc, bill, use, user)
        audit("inventory.goods_sent_back", tenant_id=receipt.tenant_id, actor=user, obj=doc, reason=reason, data={"total": str(total), "receipt": receipt.number})
    return doc


def _apply(doc, bill, amount, user) -> SupplierPayment:
    return SupplierPayment.objects.create(bill=bill, amount=amount, paid_on=accounting_date(), method=SupplierPayment.Method.DEBIT, reference=doc.number,
                                          supplier_return=doc, created_by=user)


def open_credit(doc: SupplierReturn) -> Decimal:
    """What is left of a debit note. One written before the invoice has nothing to use: the invoice is lower instead."""
    return ZERO if doc.before_bill else money(doc.total - _sum(doc.applied.all()) - _sum(doc.refunds.all()))


def use_credit(*, doc: SupplierReturn, bill: SupplierBill, amount, user) -> SupplierPayment:
    amount = money(amount)
    with transaction.atomic():
        doc = SupplierReturn.objects.select_for_update(of=("self",)).select_related("receipt__branch").get(id=doc.id)
        bill = SupplierBill.objects.select_for_update(of=("self",)).select_related("receipt__branch", "receipt__supplier", "branch", "supplier").get(id=bill.id)
        if bill.party.id != doc.receipt.supplier_id or bill.place.legal_entity_id != doc.receipt.branch.legal_entity_id:
            raise DomainError(code="debit_other_supplier")
        room = min(open_credit(doc), purchasing.bill_balance(bill))
        if amount <= 0 or amount > room:
            raise DomainError(code="overpayment", details={"balance": str(room)})
        pay = _apply(doc, bill, amount, user)
        audit("inventory.debit_note_used", tenant_id=doc.tenant_id, actor=user, obj=doc, data={"bill": bill.supplier_ref, "amount": str(amount)})
    return pay


def refund(*, doc: SupplierReturn, amount, method, user, reference="", bank_id=None) -> SupplierRefund:
    from apps.pos.services.sales import open_session_for
    amount = money(amount)
    if method not in SupplierRefund.Method.values:
        raise DomainError(code="payment_method_unknown")
    if method == "transfer" and not reference.strip():
        raise DomainError(code="payment_reference_required")
    with transaction.atomic():
        doc = SupplierReturn.objects.select_for_update(of=("self",)).select_related("receipt__branch", "receipt__supplier").get(id=doc.id)
        if amount <= 0 or amount > open_credit(doc):
            raise DomainError(code="overpayment", details={"balance": str(open_credit(doc))})
        br = doc.receipt.branch
        session = (open_session_for(br.id, lock=True) or _raise("no_open_session")) if method == "cash" else None
        r = SupplierRefund.objects.create(supplier_return=doc, amount=amount, received_on=accounting_date(), method=method, cash_session=session,
                                          reference=reference.strip(), created_by=user)
        post_entry(legal_entity_id=br.legal_entity_id, entry_date=r.received_on, user=user, kind="auto", branch_id=br.id, source_type="inventory.supplier_refund",
                   source_id=str(r.id), event_type="supplier.refunded", memo=f"{doc.number} {doc.receipt.supplier.name} {reference or 'cash'}",
                   lines=[Line("CASH_DRAWER" if method == "cash" else banks.account(br.legal_entity_id, bank_id), debit=amount, branch_id=br.id), Line("AP_SUPPLIERS", credit=amount, branch_id=br.id)])
        audit("inventory.supplier_refund", tenant_id=doc.tenant_id, actor=user, obj=doc, data={"amount": str(amount), "method": method})
    return r


# ---------- one supplier ----------
def statement(papers, d_from: date, d_to: date) -> dict:
    """papers: supplier_accounts.Papers, the documents the reader may see. Bills raise what is owed; payments and debit notes lower it; money given back raises it again."""
    rows = [(b[0].bill_date, b[0].created_at, "bill", b[0].supplier_ref, sum((x.amount for x in b), ZERO)) for b in purchasing.one_paper(papers.bills.order_by("id"))]
    rows += [(p[0].paid_on, p[0].created_at, "payment", p[0].reference, -sum((x.amount for x in p), ZERO)) for p in papers.paid(papers.payments)]
    rows += [(n.returned_on, n.created_at, "debit_note", n.number, -n.total) for n in papers.returns]
    rows += [(r.received_on, r.created_at, "refund", r.reference or r.supplier_return.number, r.amount)
             for r in papers.refunds.select_related("supplier_return")]
    rows.sort(key=lambda x: (x[0], x[1]))
    opening = balance = sum((r[4] for r in rows if r[0] < d_from), ZERO)
    out = []
    for day, _, kind, ref, amount in rows:
        if d_from <= day <= d_to:
            balance += amount
            out.append({"date": day.isoformat(), "kind": kind, "reference": ref, "amount": str(money(amount)), "balance": str(money(balance))})
    return {"from": d_from.isoformat(), "to": d_to.isoformat(), "opening": str(money(opening)), "rows": out, "closing": str(money(balance))}


def owed(papers) -> Decimal:
    return money(_sum(papers.bills) - _sum(papers.payments) - _sum(papers.returns, "total") + _sum(papers.refunds))


def performance(d_from: date, d_to: date, branch_ids=None) -> list[dict]:
    """Per supplier: value received and returned, how much of what was ordered came, how often it came by the promised day."""
    receipts = GoodsReceipt.objects.filter(received_on__gte=d_from, received_on__lte=d_to)
    orders = PurchaseOrder.objects.filter(approved_at__date__gte=d_from, approved_at__date__lte=d_to).exclude(status__in=["draft", "submitted", "cancelled"])
    returns = SupplierReturn.objects.filter(returned_on__gte=d_from, returned_on__lte=d_to)
    if branch_ids is not None:
        receipts, orders, returns = receipts.filter(branch__in=branch_ids), orders.filter(branch__in=branch_ids), returns.filter(receipt__branch__in=branch_ids)
    rows = defaultdict(lambda: {"received": ZERO, "receipts": 0, "returned": ZERO, "orders": 0, "asked": ZERO, "came": ZERO, "dated": 0, "on_time": 0, "days": []})
    for sid, total in receipts.values_list("supplier_id", "total"):
        rows[sid]["received"] += total
        rows[sid]["receipts"] += 1
    for sid, total in returns.values_list("receipt__supplier_id", "total"):
        rows[sid]["returned"] += total
    today = accounting_date()
    for o in orders.prefetch_related("lines", "receipts"):
        r, got = rows[o.supplier_id], [g.received_on for g in o.receipts.all()]
        r["orders"] += 1
        done = o.status in ("received", "closed")
        if done or got:        # quantity: by value, so a pallet of water does not outweigh ten phones
            r["asked"] += sum((ln.net for ln in o.lines.all()), ZERO)
            r["came"] += sum((ln.net * ln.received / ln.base_qty for ln in o.lines.all()), ZERO)
        if got:
            r["days"].append((min(got) - o.approved_at.date()).days)
        if o.expected_on and (o.status == "received" or o.expected_on < today):
            r["dated"] += 1
            r["on_time"] += o.status == "received" and max(got) <= o.expected_on
    names = {s.id: s for s in Supplier.objects.filter(id__in=rows)}

    def pct(a, b):
        return str((a * 100 / b).quantize(Decimal("0.1"))) if b else None
    return [{"supplier_id": sid, "supplier": names[sid].name, "received": str(money(r["received"])), "receipts": r["receipts"], "returned": str(money(r["returned"])),
             "return_rate": pct(r["returned"], r["received"]), "orders": r["orders"], "fill_rate": pct(r["came"], r["asked"]),
             "on_time": pct(Decimal(r["on_time"]), Decimal(r["dated"])), "lead_days": round(sum(r["days"]) / len(r["days"]), 1) if r["days"] else None}
            for sid, r in sorted(rows.items(), key=lambda x: -x[1]["received"])]
