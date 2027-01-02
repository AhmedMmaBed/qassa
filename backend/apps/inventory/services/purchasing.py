"""Receive goods → supplier bill → payment (architecture §6.2 example 8). No expense is booked on payment."""
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum

from apps.accounting.services import banks
from apps.accounting.services.posting import Line, post_entry
from apps.audit.services.log import record as audit
from apps.core.dates import accounting_date, business_date
from apps.core.errors import ConflictError, DomainError
from apps.core.money import cost as round_cost
from apps.core.money import money
from apps.core.services.infra import next_number
from apps.features.services import resolve
from apps.finance.services.chart import role_or
from apps.finance.services.tax import check_input
from apps.inventory.models import BuyingSettings, GoodsReceipt, GoodsReceiptLine, Product, PurchaseInvoice, StockLayer, StockMove, Supplier, SupplierBill, SupplierPayment
from apps.inventory.services import layers, products, stock

INV_ROLE = {Product.Kind.RETAIL: "INVENTORY_RETAIL", Product.Kind.SUPPLY: "INVENTORY_SUPPLIES"}


@dataclass
class ReceiptLineIn:
    product_id: int
    qty: Decimal
    unit_cost: Decimal
    batches: list = field(default_factory=list)     # see stock.receive
    serials: list = field(default_factory=list)
    order_line_id: int | None = None
    value: Decimal | None = None                    # what the order says this quantity costs, after discounts
    buy_back: bool = False                          # bought from the customer we sold it to


def receive_goods(*, branch, supplier_id, lines: list[ReceiptLineIn], user, notes="", warehouse=None, order=None) -> GoodsReceipt:
    if not lines:
        raise DomainError(code="receipt_empty")
    if warehouse is not None and (warehouse.branch_id != branch.id or warehouse.kind == "transit" or not warehouse.is_active):
        raise DomainError(code="warehouse_unknown")
    supplier = Supplier.objects.filter(id=supplier_id, is_active=True).first() or _raise("supplier_unknown")
    found = {p.id: p for p in Product.objects.filter(id__in=[ln.product_id for ln in lines], is_active=True)}
    today = accounting_date()   # goods arrive on a calendar date, not a shift
    planned, by_role, total = [], {}, Decimal("0")
    for ln in lines:
        p = found.get(ln.product_id) or _raise("product_unknown")
        if not p.stocked:
            raise DomainError(code="product_not_stocked", details={"product": p.name_ar})
        qty, cost = Decimal(ln.qty), Decimal(ln.unit_cost)
        if qty <= 0 or cost < 0:
            raise DomainError(code="stock_qty_invalid")
        line_total = money(qty * cost) if ln.value is None else money(ln.value)
        planned.append((p, qty, cost, line_total, ln))
        by_role[INV_ROLE[p.kind]] = by_role.get(INV_ROLE[p.kind], Decimal("0")) + line_total
        total += line_total
    with transaction.atomic():
        seq = next_number(branch.tenant_id, f"grn:{today.year}")
        grn = GoodsReceipt.objects.create(number=f"GRN-{today.year}-{seq:06d}", branch=branch, supplier=supplier, warehouse=warehouse, order=order,
                                          received_on=today, total=money(total), notes=notes, created_by=user)
        for p, qty, cost, line_total, ln in planned:
            move = stock.receive(branch_id=branch.id, product_id=p.id, qty=qty, unit_cost=cost, source=("inventory.grn", grn.id), user=user,
                                 warehouse_id=grn.warehouse_id, batches=ln.batches, serials=ln.serials, supplier_id=supplier.id,
                                 value=line_total, buy_back=ln.buy_back)
            GoodsReceiptLine.objects.create(receipt=grn, product=p, qty=qty, unit_cost=cost, line_total=line_total, order_line_id=ln.order_line_id, move=move)
        if grn.total > 0:   # free goods (samples, bonus) are counted on the shelf at no value: nothing to post
            post_entry(legal_entity_id=branch.legal_entity_id, entry_date=today, user=user, kind="auto", branch_id=branch.id,
                       source_type="inventory.grn", source_id=str(grn.id), event_type="goods.received", memo=f"{grn.number} {supplier.name}",
                       lines=[*[Line(role, debit=v, branch_id=branch.id) for role, v in by_role.items() if v > 0],
                              Line("GRNI", credit=money(total), branch_id=branch.id)])
        audit("inventory.goods_received", tenant_id=branch.tenant_id, actor=user, obj=grn, data={"total": str(grn.total)})
    return grn


COST_ROLE = {Product.Kind.RETAIL: "COGS_PRODUCTS", Product.Kind.SUPPLY: "COST_OF_SERVICES_SUPPLIES"}


def returned_qty(lines) -> dict:
    """receipt line id → what went back to the supplier."""
    from apps.inventory.models import SupplierReturnLine
    return dict(SupplierReturnLine.objects.filter(receipt_line__in=lines).values_list("receipt_line_id").annotate(s=Sum("qty")))


def expected_bill(receipt: GoodsReceipt) -> Decimal:
    """What the supplier's invoice should say: the goods received less those sent back before it arrived."""
    return money(receipt.total - (receipt.returns.filter(before_bill=True).aggregate(s=Sum("total"))["s"] or 0))


def _places(receipt, product_ids) -> dict:
    """product id → stock levels where this receipt's pieces can be, each with how many at most: where they were received, the
    branch's other places, then the branches they were sent on to since."""
    from django.db.models import F

    from apps.inventory.models import StockLevel, StockTransferLine
    out = {pid: [] for pid in product_ids}
    here = StockLevel.objects.select_for_update().filter(branch_id=receipt.branch_id, product_id__in=product_ids).order_by("id")
    for lvl in sorted(here, key=lambda x: (x.warehouse_id != receipt.warehouse_id, x.id)):
        out[lvl.product_id].append([lvl, max(lvl.qty, Decimal("0"))])
    sent = (StockTransferLine.objects.filter(transfer__from_branch_id=receipt.branch_id, transfer__sent_at__gte=receipt.created_at, product_id__in=product_ids)
            .exclude(transfer__to_branch_id=receipt.branch_id).order_by().values("product_id", "transfer__to_branch_id", "transfer__to_warehouse_id")
            .annotate(n=Sum(F("received"))).order_by("transfer__to_branch_id"))
    for r in sent:
        lvl = StockLevel.objects.select_for_update().filter(branch_id=r["transfer__to_branch_id"], product_id=r["product_id"],
                                                            warehouse_id=r["transfer__to_warehouse_id"]).first()
        if lvl and r["n"]:
            out[r["product_id"]].append([lvl, min(max(lvl.qty - _came_later(receipt, lvl).get(lvl.warehouse_id, Decimal("0")), Decimal("0")), r["n"])])
    for pid, places in out.items():
        mine = [x for x in places if x[0].branch_id == receipt.branch_id]
        if mine:
            later = _came_later(receipt, mine[0][0])
            extra = Decimal("0")
            for place in mine:                          # goods that came in after this receipt are not its own
                came = later.pop(place[0].warehouse_id, Decimal("0"))
                extra += came - min(place[1], came)
                place[1] -= min(place[1], came)
            extra += sum(later.values(), Decimal("0"))
            for place in mine:                          # they have been moved inside the branch since, or sold before these
                take = min(place[1], extra)
                place[1] -= take
                extra -= take
    return out


def _came_later(receipt, lvl) -> dict:
    """warehouse id → pieces of the product that reached the branch from outside after this receipt (less those sent back to their
    supplier). What is sold is taken to be the oldest, so a late cost never lands on newer goods."""
    from apps.inventory.models import SupplierReturnLine
    last = StockMove.objects.filter(source_type="inventory.grn", source_id=str(receipt.id)).order_by("-id").values_list("id", flat=True).first() or 0
    out = {r["warehouse_id"]: r["n"] for r in StockMove.objects.filter(
        branch_id=lvl.branch_id, product_id=lvl.product_id, id__gt=last, qty__gt=0, kind=StockMove.Kind.RECEIPT).order_by().values("warehouse_id").annotate(n=Sum("qty"))}
    back = SupplierReturnLine.objects.filter(receipt_line__product_id=lvl.product_id, receipt_line__receipt__branch_id=lvl.branch_id, receipt_line__receipt_id__gt=receipt.id)
    for r in back.order_by().values("supplier_return__warehouse_id").annotate(n=Sum("qty")):
        out[r["supplier_return__warehouse_id"]] = max(out.get(r["supplier_return__warehouse_id"], Decimal("0")) - r["n"], Decimal("0"))
    return out


def spread_cost(receipt: GoodsReceipt, shares: dict, *, whole=False) -> list[dict]:
    """An amount per receipt line (id → amount, may be negative), split between the pieces still in stock, wherever they are now, and
    those already sold or used. Returns {line, to_stock: [(level, amount)], to_cost}. whole: see layers.spread_pieces."""
    lines = [ln for ln in receipt.lines.select_related("product") if ln.id in shares]
    if by_layer := [ln for ln in lines if layers.used(receipt.branch.legal_entity, ln.product)]:
        rest = [ln for ln in lines if ln not in by_layer]
        return _spread_layers(receipt, by_layer, shares, whole) + (spread_cost(receipt, {ln.id: shares[ln.id] for ln in rest}) if rest else [])
    gone, places = returned_qty(lines), _places(receipt, {ln.product_id for ln in lines})
    worth = {lvl.id: lvl.value for rows in places.values() for lvl, _ in rows}
    out = []
    for ln in lines:
        share, qty = money(shares[ln.id]), ln.qty - gone.get(ln.id, Decimal("0"))
        need, left, parts, done = qty, share, [], Decimal("0")
        for place in places[ln.product_id]:         # the same product on two lines shares one shelf
            lvl, room = place
            n = min(room, need)
            if n <= 0:
                continue
            place[1] -= n
            need -= n
            v = money(share * (done + n) / qty) - money(share * done / qty)      # running totals: the parts never add up to more than the whole
            done += n
            v = max(v, -worth[lvl.id])               # a discount never takes a shelf below nothing
            if v:
                worth[lvl.id] += v
                parts.append((lvl, v))
                left -= v
        out.append({"line": ln, "to_stock": parts, "to_cost": money(left)})
    return out


def _spread_layers(receipt, lines, shares, whole) -> list[dict]:
    """The same, first in, first out: the layers know which pieces of the receipt are left, so nothing is estimated. to_stock: [(layer, amount)]."""
    stock.lock_everywhere({ln.product_id for ln in lines}, receipt.branch.legal_entity_id)
    gone, out = returned_qty(lines), []
    for ln in lines:
        share = money(shares[ln.id])
        if not share:
            parts = []
        elif ln.product.actual_cost:
            parts = layers.spread_pieces(ln, share, whole=whole)
        else:
            parts = layers.spread(ln, share, ln.qty - gone.get(ln.id, Decimal("0")))
        out.append({"line": ln, "to_stock": parts, "to_cost": money(share - sum(v for _, v in parts))})
    return out


def spread_lines(receipt, parts, memo, *, kind, user) -> list:
    """Ledger lines for spread_cost, and the stock cards updated to match them. Goods written down since they came do not become worth
    more: what lands on them is a loss (and part["lost"] says how much)."""
    from apps.inventory.services import carrying
    out, downs = [], {}
    for part in parts:
        p, rows = part["line"].product, []
        fifo = layers.used(receipt.branch.legal_entity, p)
        goods, text, part["lost"] = p.kind, f"{memo} {p.sku}", Decimal("0")
        if part["to_stock"] and p.id not in downs and not fifo:
            downs[p.id] = carrying.written_down(receipt, p.id)
        for lvl, v in part["to_stock"]:              # keep the stock card = ledger
            if fifo:
                loss, lvl = stock.revalue_layer(lvl, v, kind=kind, user=user, source=receipt.number, reason=memo), lvl.level
            else:
                loss = carrying.change(lvl, v, downs[p.id][lvl.branch_id, lvl.warehouse_id], kind=kind, user=user, source=receipt.number, reason=memo)
            part["lost"] += loss
            rows += [(INV_ROLE[goods], v - loss, lvl.branch_id), ("INVENTORY_LOSSES", loss, lvl.branch_id)]
        for role, v, branch_id in [*rows, (COST_ROLE[goods], part["to_cost"], receipt.branch_id)]:
            if v:
                out.append(Line(role, branch_id=branch_id, description=text, **({"debit": v} if v > 0 else {"credit": -v})))
    return out


def bill_difference(receipt: GoodsReceipt, diff: Decimal, user=None, shares=None) -> list:
    """Where a bill/receipt price difference goes (accountant's review): per receipt line in proportion to its value; the part
    matching what is still in stock goes to inventory (and its average cost), the part already sold or used to cost of sales.
    shares: each line's own difference, when the invoice is known line by line."""
    from apps.core.money import allocate
    if shares is not None:
        return spread_lines(receipt, spread_cost(receipt, {i: v for i, v in shares.items() if v}), "price difference", kind="bill", user=user)
    lines = list(receipt.lines.all())
    gone = returned_qty(lines)
    # goods received free and billed after all: shared by quantity, there is no value to go by
    weights = [(ln.line_total if receipt.total > 0 else ln.qty) * (ln.qty - gone.get(ln.id, Decimal("0"))) / ln.qty for ln in lines]
    shares = {ln.id: v for ln, v in zip(lines, allocate(diff, weights))}
    return spread_lines(receipt, spread_cost(receipt, shares), "price difference", kind="bill", user=user)


def needs_invoice(invoice, branch, receipt=None) -> None:
    """One place for the rule, whatever door is used: a company that approves its supplier invoices records no bill without one.
    A branch without the purchasing screens has no invoices to approve, so its bills stay as they were."""
    if invoice is None and ((receipt is not None and hasattr(receipt, "paper"))
                            or (BuyingSettings.current().invoice_approval and resolve.has(branch.tenant_id, "purchase_orders", branch.id))):
        raise DomainError(code="bill_needs_approval")


def record_bill(*, receipt: GoodsReceipt, supplier_ref, amount, bill_date=None, due_date=None, user,
                accept_difference=False, note="", tax=0, invoice=None, posted_on=None, shares=None) -> SupplierBill:
    """Supplier bill against a receipt. A different amount is refused unless the accountant accepts the difference
    (with a note): it is then split between stock still on hand and cost of what was already sold or used.
    tax: the sales tax inside `amount`; it is claimed back, so it is no part of what the goods cost.
    invoice, posted_on, shares: given by the approval of a purchase invoice: the paper, the date in the books, each line's own difference."""
    needs_invoice(invoice, receipt.branch, receipt)
    amount, tax = money(amount), money(tax or 0)
    if hasattr(receipt, "bill"):
        raise DomainError(code="bill_exists")
    expected = expected_bill(receipt)
    if expected <= 0 < receipt.total:
        raise DomainError(code="receipt_all_returned")
    diff = money(amount - tax - expected)
    if diff and not accept_difference:
        raise DomainError(code="bill_amount_mismatch", message="Bill differs from the received value — refer to the accountant",
                          details={"received": str(expected + tax), "difference": str(diff)})
    differs = diff or any((shares or {}).values())        # +5 on one line and -5 on another are two differences, not none
    if differs and not note.strip():
        raise DomainError(code="reason_required")
    bill_date = bill_date or accounting_date()
    posted_on = posted_on or bill_date
    check_input(receipt.branch.legal_entity_id, posted_on, amount, tax)
    if due_date is None and receipt.supplier.credit_days is not None:
        due_date = bill_date + timedelta(days=receipt.supplier.credit_days)
    with transaction.atomic():
        GoodsReceipt.objects.select_for_update().get(id=receipt.id)       # a return of these goods waits, and sees the bill
        if expected_bill(receipt) != expected:
            raise ConflictError(code="receipt_changed")
        bill = SupplierBill.objects.create(receipt=receipt, invoice=invoice, supplier_ref=supplier_ref.strip(), amount=amount, tax=tax,
                                           bill_date=bill_date, due_date=due_date, created_by=user)
        br = receipt.branch_id
        lines = [Line("GRNI", debit=expected, branch_id=br)] if expected > 0 else []
        if differs:
            lines += bill_difference(receipt, diff, user, shares)
        if tax:
            lines.append(Line("TAX_INPUT", debit=tax, branch_id=br))
        if amount > 0:
            lines.append(Line("AP_SUPPLIERS", credit=amount, branch_id=br))
        if lines:
            post_entry(legal_entity_id=receipt.branch.legal_entity_id, entry_date=posted_on, user=user, kind="auto",
                       branch_id=br, source_type="inventory.bill", source_id=str(bill.id), event_type="bill.recorded",
                       memo=f"{receipt.supplier.name} {bill.supplier_ref}" + (f" — difference {diff}: {note.strip()}" if diff else ""), lines=lines)
        if differs:
            audit("inventory.bill_difference", tenant_id=receipt.tenant_id, actor=user, obj=bill, reason=note.strip(),
                  data={"received": str(expected), "billed": str(amount), "difference": str(diff)})
    return bill


def bill_balance(bill) -> Decimal:
    return money(bill.amount - (bill.payments.aggregate(s=Sum("amount"))["s"] or 0))


def one_paper(bills) -> list[list[SupplierBill]]:
    """A supplier's invoice may be billed in several parts (goods, later goods, delivery); it is one line wherever people read it."""
    out = {}
    for b in bills:
        out.setdefault(("invoice", b.invoice_id, b.bill_date, b.due_date) if b.invoice_id else ("bill", b.id), []).append(b)
    return list(out.values())


def paper_number(bill) -> str:
    return bill.invoice.number if bill.invoice_id else bill.receipt.number if bill.receipt_id else bill.landed_cost.number


def payables(as_of=None, branch_ids=None) -> dict:
    """Accounts-payable aging: what the salon still owes each supplier, bucketed by how overdue each open
    bill is. A bill's age is measured from its due_date (or its bill_date when no due date is set) relative
    to `as_of` (today by default). Tenant-scoped through the default managers; `branch_ids` limits it to goods those branches received."""
    from collections import defaultdict
    today = as_of or business_date()
    paid = dict(SupplierPayment.objects.values_list("bill_id").annotate(s=Sum("amount")).values_list("bill_id", "s"))
    bills = sorted(SupplierBill.objects.select_related("receipt__supplier", "supplier", "branch", "landed_cost", "invoice"), key=lambda b: (b.party.name, b.bill_date))
    if branch_ids is not None:
        bills = [b for b in bills if b.place.id in branch_ids]
    BUCKETS = ("not_due", "d0_30", "d31_60", "d61_90", "d90_plus")
    by_sup = {}
    totals = {b: Decimal("0") for b in BUCKETS}
    grand = Decimal("0")
    for same in one_paper(bills):
        open_ = [(b, left) for b in same if (left := money(b.amount - (paid.get(b.id) or 0))) > 0]
        if not open_:
            continue
        bill, bal = open_[0][0], sum((left for _, left in open_), Decimal("0"))
        due = bill.due_date or bill.bill_date
        overdue = (today - due).days          # >0 = overdue, <=0 = not yet due
        if overdue <= 0:
            bucket = "not_due"
        elif overdue <= 30:
            bucket = "d0_30"
        elif overdue <= 60:
            bucket = "d31_60"
        elif overdue <= 90:
            bucket = "d61_90"
        else:
            bucket = "d90_plus"
        sup = bill.party
        row = by_sup.get(sup.id)
        if row is None:
            row = by_sup[sup.id] = {"supplier_id": sup.id, "supplier": sup.name, "phone": sup.phone,
                                    "total": Decimal("0"), "buckets": {b: Decimal("0") for b in BUCKETS}, "bills": []}
        row["total"] += bal
        row["buckets"][bucket] += bal
        row["bills"].append({"bill_id": bill.id, "receipt_id": bill.receipt_id,
                             "number": paper_number(bill), "invoice_id": bill.invoice_id,
                             "supplier_ref": bill.supplier_ref, "bill_date": bill.bill_date.isoformat(),
                             "due_date": bill.due_date.isoformat() if bill.due_date else None,
                             "amount": str(sum((b.amount for b in same), Decimal("0"))), "balance": str(bal),
                             "overdue_days": overdue if overdue > 0 else 0, "bucket": bucket})
        totals[bucket] += bal
        grand += bal
    suppliers = sorted(by_sup.values(), key=lambda r: r["total"], reverse=True)
    for r in suppliers:
        r["total"] = str(money(r["total"]))
        r["buckets"] = {b: str(money(v)) for b, v in r["buckets"].items()}
    return {"as_of": today.isoformat(), "suppliers": suppliers,
            "totals": {b: str(money(v)) for b, v in totals.items()}, "grand_total": str(money(grand))}


def pay_bill(*, bill: SupplierBill, amount, reference="", user, method="transfer", bank_id=None, part_of=None) -> SupplierPayment:
    """Pay a supplier bill: by transfer (with a reference) or in cash from the branch's open drawer
    (the drawer's expected cash goes down by the same amount, so the count still balances)."""
    from apps.pos.services.sales import open_session_for
    amount = money(amount)
    if method not in ("transfer", "cash"):
        raise DomainError(code="payment_method_unknown")
    if method == "transfer" and not reference.strip():
        raise DomainError(code="payment_reference_required")
    with transaction.atomic():
        if bill.invoice_id:      # two payments on two bills of one paper wait for each other: the cash law adds them up
            PurchaseInvoice.objects.select_for_update().get(id=bill.invoice_id)
        bill = SupplierBill.objects.select_for_update(of=("self",)).select_related("receipt__branch", "receipt__supplier", "branch", "supplier", "invoice").get(id=bill.id)
        if amount <= 0 or amount > bill_balance(bill):
            raise DomainError(code="overpayment", details={"balance": str(bill_balance(bill))})
        br = bill.place
        if method == "cash":
            from apps.features.services import cash as law
            whole = SupplierBill.objects.filter(invoice_id=bill.invoice_id) if bill.invoice_id else SupplierBill.objects.filter(id=bill.id)
            paid = SupplierPayment.objects.filter(bill__in=whole, method="cash").aggregate(s=Sum("amount"))["s"] or Decimal("0")
            # the law looks at the paper, not at the parts it is billed in
            if bad := law.broken(law.rules(br, buying=True), bill.invoice.total if bill.invoice_id else bill.amount, amount + paid):
                raise DomainError(code=bad[0], details=bad[1])
        session = None
        if method == "cash":
            session = open_session_for(br.id, lock=True) or _raise("no_open_session")
        pay = SupplierPayment.objects.create(bill=bill, amount=amount, paid_on=accounting_date(), method=method, cash_session=session,
                                             reference=reference.strip(), part_of=part_of, created_by=user)
        post_entry(legal_entity_id=br.legal_entity_id, entry_date=pay.paid_on, user=user, kind="auto", branch_id=br.id,
                   source_type="inventory.supplier_payment", source_id=str(pay.id), event_type="supplier.paid",
                   memo=f"{bill.party.name} {reference or 'cash'}",
                   lines=[Line("AP_SUPPLIERS", debit=amount, branch_id=br.id),
                          Line("CASH_DRAWER" if method == "cash" else banks.account(br.legal_entity_id, bank_id), credit=amount, branch_id=br.id)])
    return pay


@dataclass
class PurchaseLineIn:
    qty: Decimal
    unit_cost: Decimal
    product_id: int | None = None
    batches: list = field(default_factory=list)
    serials: list = field(default_factory=list)
    new_product: dict | None = None    # {name_ar, name_en?, kind, sale_price?, barcode?}: added to the catalogue on the way
    unit_id: int | None = None         # bought by this ProductUnit (a carton): qty and unit_cost are of it. Batches stay in base units
    buy_back: bool = False


def _received(pid, ln: PurchaseLineIn) -> ReceiptLineIn:
    """Cartons become base units. The value stays what was typed (cartons x price), so the bill matches the supplier's paper."""
    if not ln.unit_id:
        return ReceiptLineIn(product_id=pid, qty=ln.qty, unit_cost=ln.unit_cost, batches=ln.batches, serials=ln.serials, buy_back=ln.buy_back)
    p = Product.objects.select_related("base_unit").prefetch_related("units__unit").filter(id=pid, is_active=True).first() or _raise("product_unknown")
    _name, _factor, base = products.bought_in(p, ln.unit_id, Decimal(ln.qty))
    if base <= 0:
        raise DomainError(code="stock_qty_invalid")
    value = money(Decimal(ln.qty) * Decimal(ln.unit_cost))
    return ReceiptLineIn(product_id=pid, qty=base, unit_cost=round_cost(value / base), value=value, batches=ln.batches, serials=ln.serials, buy_back=ln.buy_back)


def purchase(*, branch, lines: list[PurchaseLineIn], user, supplier_id=None, supplier_name="", supplier_ref="",
             pay="later", paid_amount=None, reference="", notes="", warehouse=None, tax=0, bank_id=None) -> GoodsReceipt:
    """Everything a salon does when stock arrives, in one step: the goods go on the shelf, the supplier's invoice is
    recorded at the same amount, and (optionally) it is paid now in cash from the drawer or by transfer.
    pay: later | cash | transfer. Same entries as receiving, billing and paying one after the other."""
    if pay not in ("later", "cash", "transfer"):
        raise DomainError(code="payment_method_unknown")
    if not supplier_ref.strip() and BuyingSettings.current().ref_required:
        raise DomainError(code="bill_ref_required")
    with transaction.atomic():
        if not supplier_id:
            name = supplier_name.strip() or _raise("supplier_unknown")
            sup = Supplier.objects.filter(name__iexact=name).first() or Supplier.objects.create(name=name)
            supplier_id = sup.id
        else:
            sup = Supplier.objects.filter(id=supplier_id).first() or _raise("supplier_unknown")
        shop = products.by_supplier(branch.tenant_id)
        ins = []
        for ln in lines:
            pid = ln.product_id
            if not pid:
                np = ln.new_product or {}
                name = (np.get("name_ar") or "").strip() or _raise("product_unknown")
                kind = np.get("kind") if np.get("kind") in Product.Kind.values else Product.Kind.RETAIL
                p, code = Product.objects.filter(name_ar=name, is_active=True).first(), (np.get("barcode") or "").strip()
                if p is not None and code:             # an unknown code must not end up on a product that is already there
                    raise DomainError(code="name_exists", details={"product": name})
                if p is None:
                    products.check_limit(branch.tenant_id)
                    price = np.get("sale_price")
                    p = Product.objects.create(sku=products.next_sku(sup), default_supplier=sup if shop else None, name_ar=name, name_en=(np.get("name_en") or "").strip(), kind=kind,
                                               sale_price=money(price) if price not in (None, "") and kind == Product.Kind.RETAIL else None,
                                               **(BuyingSettings.current().new_product() if shop else {}))
                    if code:
                        resolve.require(branch.tenant_id, "barcode", branch_id=branch.id)
                        products.add_barcode(p, code)
                pid = p.id
            ins.append(_received(pid, ln))
        grn = receive_goods(branch=branch, supplier_id=supplier_id, lines=ins, user=user, notes=notes, warehouse=warehouse)
        bill = record_bill(receipt=grn, supplier_ref=supplier_ref.strip() or grn.number, amount=grn.total + money(tax or 0), tax=tax, user=user)
        if pay != "later" and bill.amount > 0:
            amount = money(paid_amount) if paid_amount not in (None, "") else bill.amount
            if amount > 0:
                pay_bill(bill=bill, amount=amount, reference=reference, user=user, method=pay, bank_id=bank_id)
        audit("inventory.purchase", tenant_id=branch.tenant_id, actor=user, obj=grn, data={"total": str(grn.total), "pay": pay})
    return grn


ADJUST_ROLE = {  # accountant's review: supplies are not cost of products sold; losses get their own account
    "count": {Product.Kind.RETAIL: "COGS_PRODUCTS", Product.Kind.SUPPLY: "COST_OF_SERVICES_SUPPLIES"},
    "consumed": {Product.Kind.RETAIL: "COGS_PRODUCTS", Product.Kind.SUPPLY: "COST_OF_SERVICES_SUPPLIES"},
    "damaged": {Product.Kind.RETAIL: "INVENTORY_LOSSES", Product.Kind.SUPPLY: "INVENTORY_LOSSES"},
    "shrinkage": {Product.Kind.RETAIL: "INVENTORY_LOSSES", Product.Kind.SUPPLY: "INVENTORY_LOSSES"},
    "expired": {Product.Kind.RETAIL: "INVENTORY_LOSSES", Product.Kind.SUPPLY: "INVENTORY_LOSSES"},
}
WARRANTY = "inventory.warranty"       # where a piece given in place of a broken one comes from: see warranty.py
OWN_ROLE = {"expired": "EXPIRY_LOSSES", "count": "COUNT_DIFFERENCES"}
MOVE_KIND = {"damaged": StockMove.Kind.DAMAGE, "expired": StockMove.Kind.EXPIRY}


def charged_to(move, inv, cost):
    """The account an older movement was charged to: cost of sales, or where its own entry says."""
    if move.kind == StockMove.Kind.SALE:
        return cost
    from apps.accounting.models import JournalLine
    from apps.accounting.services.posting import resolve_role
    line = (JournalLine.objects.select_related("account").filter(entry__source_type="inventory.adjust", entry__source_id=str(move.id), debit__gt=0)
            .exclude(account=resolve_role(move.branch.legal_entity_id, inv)).first())
    if line is None:
        return cost                                       # worth nothing then, so it had no entry
    if line.account.is_active and line.account.is_postable:
        return line.account
    return "INVENTORY_LOSSES" if move.kind in (StockMove.Kind.DAMAGE, StockMove.Kind.EXPIRY) else cost     # the company stopped that account since


def _pieces_in(p, branch, wh, serials, unit_cost) -> tuple[list, list]:
    """Actual cost: what each piece that turned up is worth, [layers.New], and who gives it: [(account or None for the usual one, branch, amount)]. One that was
    written off comes back at what it left with, from the account charged then, and with its later costs, from cost of sales. One the program never had needs a cost from whoever enters it."""
    stock.lock_levels({p.id}, (branch.id, wh))
    rows, given = [], []
    for x in serials or ():
        text = x.get("serial") if isinstance(x, dict) else x
        s = stock.find_serial(text)
        u = layers.last_use(s) if s is not None else None
        if u is not None and s.status == s.Status.OUT:
            if (u.move.kind in (StockMove.Kind.SALE, StockMove.Kind.SUPPLIER) or u.move.source_type == WARRANTY or u.move.branch.legal_entity_id != branch.legal_entity_id):
                raise DomainError(code="piece_left_for_good", details={"serial": s.serial})
            row, late, loss = layers.came_from(u)
            rows.append(row)
            given += [(charged_to(u.move, INV_ROLE[p.kind], COST_ROLE[p.kind]), u.move.branch_id, u.value), (COST_ROLE[p.kind], u.layer.root.branch_id, late), ("INVENTORY_LOSSES", branch.id, -loss)]
        elif unit_cost is None:
            raise DomainError(code="piece_cost_needed", details={"serial": str(text)[:60]})
        else:
            rows.append(layers.New(Decimal("1"), money(unit_cost)))
            given.append((None, branch.id, money(unit_cost)))
    return rows, given


def adjust(*, branch, product_id, qty_delta, reason, user, cause="count", warehouse=None, batches=None, serials=None,
           source=("inventory.adjust", ""), role=None, only=None, unit_cost=None) -> StockMove:
    """Stock correction. cause: count (stock-take difference), consumed (supplies used in services), damaged,
    shrinkage (missing), expired. The other side follows the item's kind and the cause (ADJUST_ROLE),
    unless the company gave that kind of loss an account of its own (OWN_ROLE, or `role` from the caller).
    unit_cost: for pieces at actual cost that the program never had, what the evidence says they cost."""
    if cause not in ADJUST_ROLE:
        raise DomainError(code="adjust_cause_unknown")
    if not reason.strip():
        raise DomainError(code="reason_required")
    p = Product.objects.filter(id=product_id).first() or _raise("product_unknown")
    if not p.stocked:
        raise DomainError(code="product_not_stocked", details={"product": p.name_ar})
    qty = Decimal(qty_delta)
    wh = warehouse.id if warehouse else None
    if warehouse is not None and warehouse.branch_id != branch.id:
        raise DomainError(code="warehouse_unknown")
    kind = MOVE_KIND.get(cause, StockMove.Kind.ADJUST) if qty < 0 else StockMove.Kind.ADJUST
    with transaction.atomic():
        given = None
        if qty > 0 and p.actual_cost:
            rows, given = _pieces_in(p, branch, wh, serials, unit_cost)
            total = sum((r.value for r in rows), Decimal("0"))
            move = stock.receive(branch_id=branch.id, product_id=p.id, qty=qty, unit_cost=round_cost(total / qty), value=total, rows=rows,
                                 kind=kind, source=source, user=user, reason=reason, warehouse_id=wh, batches=batches, serials=serials)
        elif qty > 0:
            from apps.inventory.models import StockLevel
            lvl = StockLevel.objects.filter(branch=branch, product=p, warehouse=warehouse).first()
            move = stock.receive(branch_id=branch.id, product_id=p.id, qty=qty, unit_cost=lvl.avg_cost if lvl else 0,
                                 kind=kind, source=source, user=user, reason=reason, warehouse_id=wh, batches=batches, serials=serials)
        else:
            move = stock.issue(branch_id=branch.id, product_id=p.id, qty=-qty, kind=kind, source=source, user=user, reason=reason,
                               warehouse_id=wh, batches=batches, serials=serials, only=only)
        value = abs(move.value)
        if value > 0 or any(v for *_, v in given or ()):
            inv, gain = INV_ROLE[p.kind], qty > 0
            usual = role_or(branch.legal_entity_id, role or OWN_ROLE.get(cause), ADJUST_ROLE[cause][p.kind])
            others = [(a or usual, b, v) for a, b, v in given or [(None, branch.id, value)] if v]
            post_entry(legal_entity_id=branch.legal_entity_id, entry_date=accounting_date(), user=user, kind="auto", branch_id=branch.id,
                       source_type="inventory.adjust", source_id=str(move.id), event_type="stock.adjusted", memo=reason,
                       lines=[Line(a, branch_id=b, **({"debit": v} if v > 0 else {"credit": -v}))
                              for a, b, v in [(inv, branch.id, value if gain else -value), *((a, b, -v if gain else v) for a, b, v in others)] if v])
        audit("inventory.adjusted", tenant_id=branch.tenant_id, actor=user, obj=move, reason=reason, data={"qty": str(qty), "cause": cause})
    return move


def _by_piece(job, branch, product_id, warehouse, reason, serials, **kw) -> Decimal | None:
    """Goods at actual cost are valued piece by piece (IAS 2.29): one piece's gain never hides another's loss. None: the goods are not such goods."""
    p = Product.objects.filter(id=product_id).first() or _raise("product_unknown")
    if not p.actual_cost:
        return None
    if not serials:
        raise DomainError(code="serials_required", details={"product": p.name_ar, "qty": "1", "given": 0})
    with transaction.atomic():
        lvl, total = _valued(branch, product_id, warehouse, reason), Decimal("0")
        for text in dict.fromkeys(map(stock.clean_serial, serials)):
            s = stock.find_serial(text)
            x = StockLayer.objects.filter(level=lvl, serial=s, qty__gt=0).first() if lvl and s else None
            if x is None:
                raise DomainError(code="serial_not_here", details={"serial": text})
            total += job(lvl, x, reason=f"{s.serial}: {reason.strip()}", **kw)
    return total


def _piece_down(lvl, x, *, unit_value, reason, user) -> Decimal:
    loss = x.value - money(unit_value)
    if unit_value < 0 or loss <= 0:
        raise DomainError(code="write_down_not_lower")
    stock.write_down(lvl, unit_value, loss, user=user, reason=reason, piece=x)
    _book_value(lvl, -loss, unit_value, reason, user, event="stock.written_down", note="inventory.written_down")
    return loss


def _piece_back(lvl, x, *, unit_value, reason, user) -> Decimal:
    if x.written_down <= 0:
        raise DomainError(code="write_back_nothing")
    gain = min(money(unit_value) - x.value, x.written_down)
    if gain <= 0:
        raise DomainError(code="write_back_not_higher")
    stock.write_back(lvl, unit_value, gain, user=user, reason=reason, piece=x)
    _book_value(lvl, gain, unit_value, reason, user, event="stock.written_back", note="inventory.written_back")
    return gain


def write_down(*, branch, product_id, unit_value, reason, user, warehouse=None, serials=None) -> Decimal:
    """Goods worth less than they cost (damaged, out of season) are carried at what they can be sold for, less the cost of selling
    them; the loss is booked now, not when they are sold. The pieces stay in stock. Returns the loss."""
    unit_value = Decimal(unit_value)
    if (pieces := _by_piece(_piece_down, branch, product_id, warehouse, reason, serials, unit_value=unit_value, user=user)) is not None:
        return pieces
    with transaction.atomic():
        lvl = _valued(branch, product_id, warehouse, reason)
        loss = lvl.value - money(lvl.qty * unit_value) if lvl else Decimal("0")
        if unit_value < 0 or loss <= 0:
            raise DomainError(code="write_down_not_lower")
        stock.write_down(lvl, unit_value, loss, user=user, reason=reason.strip())
        _book_value(lvl, -loss, unit_value, reason, user, event="stock.written_down", note="inventory.written_down")
    return loss


def write_back(*, branch, product_id, unit_value, reason, user, warehouse=None, serials=None) -> Decimal:
    """Written-down goods can be sold for more again: the loss is given back, never past what they cost and only for the pieces still
    there (IAS 2.33). It belongs to today, also when the loss was booked in an earlier year. Returns the amount given back."""
    from apps.inventory.services import carrying
    unit_value = Decimal(unit_value)
    if (pieces := _by_piece(_piece_back, branch, product_id, warehouse, reason, serials, unit_value=unit_value, user=user)) is not None:
        return pieces
    with transaction.atomic():
        lvl = _valued(branch, product_id, warehouse, reason)
        down = carrying.standing([lvl]).get(lvl.id) if lvl else None
        lost = money(down.lost) if down else Decimal("0")
        if lost <= 0:
            raise DomainError(code="write_back_nothing")
        gain = min(money(lvl.qty * unit_value) - lvl.value, lost)
        if gain <= 0:
            raise DomainError(code="write_back_not_higher")
        stock.write_back(lvl, unit_value, gain, user=user, reason=reason.strip())
        _book_value(lvl, gain, unit_value, reason, user, event="stock.written_back", note="inventory.written_back")
    return gain


def _valued(branch, product_id, warehouse, reason):
    """The place whose goods are valued anew, locked; None when nothing is there."""
    from apps.inventory.models import StockLevel
    if not reason.strip():
        raise DomainError(code="reason_required")
    if warehouse is not None and warehouse.branch_id != branch.id:
        raise DomainError(code="warehouse_unknown")
    lvl = StockLevel.objects.select_for_update(of=("self",)).select_related("product").filter(branch=branch, product_id=product_id, warehouse=warehouse).first()
    return lvl if lvl and lvl.qty > 0 else None


def _book_value(lvl, amount, unit_value, reason, user, *, event, note) -> None:
    """The entry of a write-down (amount below nothing) or of its recovery, and its line in the log."""
    branch, change, size = lvl.branch, lvl.product.value_changes.filter(kind="writedown").order_by("-id").first(), abs(amount)
    debit, credit = ("INVENTORY_LOSSES", INV_ROLE[lvl.product.kind]) if amount < 0 else (INV_ROLE[lvl.product.kind], "INVENTORY_LOSSES")
    post_entry(legal_entity_id=branch.legal_entity_id, entry_date=accounting_date(), user=user, kind="auto", branch_id=branch.id,
               source_type="inventory.write_down", source_id=str(change.id), event_type=event, memo=reason.strip(),
               lines=[Line(debit, debit=size, branch_id=branch.id, description=lvl.product.sku), Line(credit, credit=size, branch_id=branch.id, description=lvl.product.sku)])
    audit(note, tenant_id=branch.tenant_id, actor=user, obj=lvl.product, reason=reason,
          data={"gain" if amount > 0 else "loss": str(size), "unit_value": str(unit_value), "qty": str(lvl.qty)})


def _raise(code):
    raise DomainError(code=code)
