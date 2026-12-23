"""Receive goods → supplier bill → payment (architecture §6.2 example 8). No expense is booked on payment."""
from dataclasses import dataclass, field
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum

from apps.accounting.services.posting import Line, post_entry
from apps.audit.services.log import record as audit
from apps.core.dates import accounting_date, business_date
from apps.core.errors import DomainError
from apps.core.money import money
from apps.core.services.infra import next_number
from apps.inventory.models import GoodsReceipt, GoodsReceiptLine, Product, StockMove, Supplier, SupplierBill, SupplierPayment
from apps.inventory.services import products, stock

INV_ROLE = {Product.Kind.RETAIL: "INVENTORY_RETAIL", Product.Kind.SUPPLY: "INVENTORY_SUPPLIES"}


@dataclass
class ReceiptLineIn:
    product_id: int
    qty: Decimal
    unit_cost: Decimal
    batches: list = field(default_factory=list)     # see stock.receive
    serials: list = field(default_factory=list)


def receive_goods(*, branch, supplier_id, lines: list[ReceiptLineIn], user, notes="", warehouse=None) -> GoodsReceipt:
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
        line_total = money(qty * cost)
        planned.append((p, qty, cost, line_total, ln))
        by_role[INV_ROLE[p.kind]] = by_role.get(INV_ROLE[p.kind], Decimal("0")) + line_total
        total += line_total
    with transaction.atomic():
        seq = next_number(branch.tenant_id, f"grn:{today.year}")
        grn = GoodsReceipt.objects.create(number=f"GRN-{today.year}-{seq:06d}", branch=branch, supplier=supplier, warehouse=warehouse,
                                          received_on=today, total=money(total), notes=notes, created_by=user)
        for p, qty, cost, line_total, ln in planned:
            GoodsReceiptLine.objects.create(receipt=grn, product=p, qty=qty, unit_cost=cost, line_total=line_total)
            stock.receive(branch_id=branch.id, product_id=p.id, qty=qty, unit_cost=cost, source=("inventory.grn", grn.id), user=user,
                          warehouse_id=grn.warehouse_id, batches=ln.batches, serials=ln.serials, supplier_id=supplier.id)
        if grn.total > 0:   # free goods (samples, bonus) are counted on the shelf at no value: nothing to post
            post_entry(legal_entity_id=branch.legal_entity_id, entry_date=today, user=user, kind="auto", branch_id=branch.id,
                       source_type="inventory.grn", source_id=str(grn.id), event_type="goods.received", memo=f"{grn.number} {supplier.name}",
                       lines=[*[Line(role, debit=v, branch_id=branch.id) for role, v in by_role.items() if v > 0],
                              Line("GRNI", credit=money(total), branch_id=branch.id)])
        audit("inventory.goods_received", tenant_id=branch.tenant_id, actor=user, obj=grn, data={"total": str(grn.total)})
    return grn


COST_ROLE = {Product.Kind.RETAIL: "COGS_PRODUCTS", Product.Kind.SUPPLY: "COST_OF_SERVICES_SUPPLIES"}


def bill_difference_split(receipt: GoodsReceipt, diff: Decimal) -> list[dict]:
    """Where a bill/receipt price difference goes (accountant's review): per receipt line in proportion to its value;
    the part matching what is still on the shelf goes to inventory (and its average cost), the part already sold or used
    to cost of sales / supplies consumed."""
    from apps.core.money import allocate
    from apps.inventory.models import StockLevel
    lines = list(receipt.lines.select_related("product"))
    # goods received free and billed after all: shared by quantity, there is no value to go by
    weights = [ln.line_total if receipt.total > 0 else ln.qty for ln in lines]
    levels = {lvl.product_id: lvl for lvl in StockLevel.objects.filter(
        branch_id=receipt.branch_id, warehouse_id=receipt.warehouse_id, product_id__in=[ln.product_id for ln in lines])}
    shelf = {pid: max(lvl.qty, Decimal("0")) for pid, lvl in levels.items()}   # the same product on two lines shares one shelf
    shares = allocate(diff, weights) if diff else [Decimal("0")] * len(lines)
    out = []
    for ln, share in zip(lines, shares):
        lvl = levels.get(ln.product_id)
        on_hand = min(shelf.get(ln.product_id, Decimal("0")), ln.qty)
        if lvl:
            shelf[ln.product_id] -= on_hand
        to_stock = money(share * on_hand / ln.qty) if ln.qty else Decimal("0")
        out.append({"product": ln.product, "level": lvl, "on_hand": on_hand, "to_stock": to_stock, "to_cost": money(share - to_stock)})
    return out


def record_bill(*, receipt: GoodsReceipt, supplier_ref, amount, bill_date=None, due_date=None, user,
                accept_difference=False, note="") -> SupplierBill:
    """Supplier bill against a receipt. A different amount is refused unless the accountant accepts the difference
    (with a note): it is then split between stock still on hand and cost of what was already sold or used."""
    amount = money(amount)
    if hasattr(receipt, "bill"):
        raise DomainError(code="bill_exists")
    diff = money(amount - receipt.total)
    if diff and not accept_difference:
        raise DomainError(code="bill_amount_mismatch", message="Bill differs from the received value — refer to the accountant",
                          details={"received": str(receipt.total), "difference": str(diff)})
    if diff and not note.strip():
        raise DomainError(code="reason_required")
    with transaction.atomic():
        bill = SupplierBill.objects.create(receipt=receipt, supplier_ref=supplier_ref.strip(), amount=amount,
                                           bill_date=bill_date or accounting_date(), due_date=due_date, created_by=user)
        br = receipt.branch_id
        lines = [Line("GRNI", debit=receipt.total, branch_id=br)] if receipt.total > 0 else []
        for part in bill_difference_split(receipt, diff) if diff else []:
            kind = part["product"].kind
            for role, v in ((INV_ROLE[kind], part["to_stock"]), (COST_ROLE[kind], part["to_cost"])):
                if v:
                    lines.append(Line(role, branch_id=br, description=f"price difference {part['product'].sku}",
                                      **({"debit": v} if v > 0 else {"credit": -v})))
            if part["to_stock"] and part["level"] is not None and part["level"].qty > 0:   # keep the stock card = ledger
                lvl = part["level"]
                lvl.avg_cost = (lvl.qty * lvl.avg_cost + part["to_stock"]) / lvl.qty
                lvl.save(update_fields=["avg_cost"])
        if amount > 0:
            lines.append(Line("AP_SUPPLIERS", credit=amount, branch_id=br))
        if lines:
            post_entry(legal_entity_id=receipt.branch.legal_entity_id, entry_date=bill.bill_date, user=user, kind="auto",
                       branch_id=br, source_type="inventory.bill", source_id=str(bill.id), event_type="bill.recorded",
                       memo=f"{receipt.supplier.name} {bill.supplier_ref}" + (f" — difference {diff}: {note.strip()}" if diff else ""), lines=lines)
        if diff:
            audit("inventory.bill_difference", tenant_id=receipt.tenant_id, actor=user, obj=bill, reason=note.strip(),
                  data={"received": str(receipt.total), "billed": str(amount), "difference": str(diff)})
    return bill


def bill_balance(bill) -> Decimal:
    return money(bill.amount - (bill.payments.aggregate(s=Sum("amount"))["s"] or 0))


def payables(as_of=None) -> dict:
    """Accounts-payable aging: what the salon still owes each supplier, bucketed by how overdue each open
    bill is. A bill's age is measured from its due_date (or its bill_date when no due date is set) relative
    to `as_of` (today by default). Tenant-scoped through the default managers."""
    from collections import defaultdict
    today = as_of or business_date()
    paid = dict(SupplierPayment.objects.values_list("bill_id").annotate(s=Sum("amount")).values_list("bill_id", "s"))
    bills = (SupplierBill.objects.select_related("receipt__supplier")
             .order_by("receipt__supplier__name", "bill_date"))
    BUCKETS = ("not_due", "d0_30", "d31_60", "d61_90", "d90_plus")
    by_sup = {}
    totals = {b: Decimal("0") for b in BUCKETS}
    grand = Decimal("0")
    for bill in bills:
        bal = money(bill.amount - (paid.get(bill.id) or 0))
        if bal <= 0:
            continue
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
        sup = bill.receipt.supplier
        row = by_sup.get(sup.id)
        if row is None:
            row = by_sup[sup.id] = {"supplier_id": sup.id, "supplier": sup.name, "phone": sup.phone,
                                    "total": Decimal("0"), "buckets": {b: Decimal("0") for b in BUCKETS}, "bills": []}
        row["total"] += bal
        row["buckets"][bucket] += bal
        row["bills"].append({"bill_id": bill.id, "receipt_id": bill.receipt_id, "number": bill.receipt.number,
                             "supplier_ref": bill.supplier_ref, "bill_date": bill.bill_date.isoformat(),
                             "due_date": bill.due_date.isoformat() if bill.due_date else None,
                             "amount": str(bill.amount), "balance": str(bal),
                             "overdue_days": overdue if overdue > 0 else 0, "bucket": bucket})
        totals[bucket] += bal
        grand += bal
    suppliers = sorted(by_sup.values(), key=lambda r: r["total"], reverse=True)
    for r in suppliers:
        r["total"] = str(money(r["total"]))
        r["buckets"] = {b: str(money(v)) for b, v in r["buckets"].items()}
    return {"as_of": today.isoformat(), "suppliers": suppliers,
            "totals": {b: str(money(v)) for b, v in totals.items()}, "grand_total": str(money(grand))}


def pay_bill(*, bill: SupplierBill, amount, reference="", user, method="transfer") -> SupplierPayment:
    """Pay a supplier bill: by transfer (with a reference) or in cash from the branch's open drawer
    (the drawer's expected cash goes down by the same amount, so the count still balances)."""
    from apps.pos.services.sales import open_session_for
    amount = money(amount)
    if method not in SupplierPayment.Method.values:
        raise DomainError(code="payment_method_unknown")
    if method == "transfer" and not reference.strip():
        raise DomainError(code="payment_reference_required")
    with transaction.atomic():
        bill = SupplierBill.objects.select_for_update().select_related("receipt__branch", "receipt__supplier").get(id=bill.id)
        if amount <= 0 or amount > bill_balance(bill):
            raise DomainError(code="overpayment", details={"balance": str(bill_balance(bill))})
        br = bill.receipt.branch
        session = None
        if method == "cash":
            session = open_session_for(br.id) or _raise("no_open_session")
        pay = SupplierPayment.objects.create(bill=bill, amount=amount, paid_on=accounting_date(), method=method, cash_session=session,
                                             reference=reference.strip(), created_by=user)
        post_entry(legal_entity_id=br.legal_entity_id, entry_date=pay.paid_on, user=user, kind="auto", branch_id=br.id,
                   source_type="inventory.supplier_payment", source_id=str(pay.id), event_type="supplier.paid",
                   memo=f"{bill.receipt.supplier.name} {reference or 'cash'}",
                   lines=[Line("AP_SUPPLIERS", debit=amount, branch_id=br.id),
                          Line("CASH_DRAWER" if method == "cash" else "BANK", credit=amount, branch_id=br.id)])
    return pay


@dataclass
class PurchaseLineIn:
    qty: Decimal
    unit_cost: Decimal
    product_id: int | None = None
    batches: list = field(default_factory=list)
    serials: list = field(default_factory=list)
    new_product: dict | None = None    # {name_ar, name_en?, kind, sale_price?}: added to the catalogue on the way


def purchase(*, branch, lines: list[PurchaseLineIn], user, supplier_id=None, supplier_name="", supplier_ref="",
             pay="later", paid_amount=None, reference="", notes="", warehouse=None) -> GoodsReceipt:
    """Everything a salon does when stock arrives, in one step: the goods go on the shelf, the supplier's invoice is
    recorded at the same amount, and (optionally) it is paid now in cash from the drawer or by transfer.
    pay: later | cash | transfer. Same entries as receiving, billing and paying one after the other."""
    if pay not in ("later", "cash", "transfer"):
        raise DomainError(code="payment_method_unknown")
    with transaction.atomic():
        if not supplier_id:
            name = supplier_name.strip() or _raise("supplier_unknown")
            sup = Supplier.objects.filter(name__iexact=name).first() or Supplier.objects.create(name=name)
            supplier_id = sup.id
        ins = []
        for ln in lines:
            pid = ln.product_id
            if not pid:
                np = ln.new_product or {}
                name = (np.get("name_ar") or "").strip() or _raise("product_unknown")
                kind = np.get("kind") if np.get("kind") in Product.Kind.values else Product.Kind.RETAIL
                p = Product.objects.filter(name_ar=name, is_active=True).first()
                if p is None:
                    products.check_limit(branch.tenant_id)
                    price = np.get("sale_price")
                    p = Product.objects.create(sku=products.next_sku(), name_ar=name, name_en=(np.get("name_en") or "").strip(), kind=kind,
                                               sale_price=money(price) if price not in (None, "") and kind == Product.Kind.RETAIL else None)
                pid = p.id
            ins.append(ReceiptLineIn(product_id=pid, qty=ln.qty, unit_cost=ln.unit_cost, batches=ln.batches, serials=ln.serials))
        grn = receive_goods(branch=branch, supplier_id=supplier_id, lines=ins, user=user, notes=notes, warehouse=warehouse)
        bill = record_bill(receipt=grn, supplier_ref=supplier_ref.strip() or grn.number, amount=grn.total, user=user)
        if pay != "later" and grn.total > 0:
            amount = money(paid_amount) if paid_amount not in (None, "") else grn.total
            if amount > 0:
                pay_bill(bill=bill, amount=amount, reference=reference, user=user, method=pay)
        audit("inventory.purchase", tenant_id=branch.tenant_id, actor=user, obj=grn, data={"total": str(grn.total), "pay": pay})
    return grn


ADJUST_ROLE = {  # accountant's review: supplies are not cost of products sold; losses get their own account
    "count": {Product.Kind.RETAIL: "COGS_PRODUCTS", Product.Kind.SUPPLY: "COST_OF_SERVICES_SUPPLIES"},
    "consumed": {Product.Kind.RETAIL: "COGS_PRODUCTS", Product.Kind.SUPPLY: "COST_OF_SERVICES_SUPPLIES"},
    "damaged": {Product.Kind.RETAIL: "INVENTORY_LOSSES", Product.Kind.SUPPLY: "INVENTORY_LOSSES"},
    "shrinkage": {Product.Kind.RETAIL: "INVENTORY_LOSSES", Product.Kind.SUPPLY: "INVENTORY_LOSSES"},
    "expired": {Product.Kind.RETAIL: "INVENTORY_LOSSES", Product.Kind.SUPPLY: "INVENTORY_LOSSES"},
}
MOVE_KIND = {"damaged": StockMove.Kind.DAMAGE, "expired": StockMove.Kind.EXPIRY}


def adjust(*, branch, product_id, qty_delta, reason, user, cause="count", warehouse=None, batches=None, serials=None,
           source=("inventory.adjust", "")) -> StockMove:
    """Stock correction. cause: count (stock-take difference), consumed (supplies used in services), damaged,
    shrinkage (missing), expired. The other side follows the item's kind and the cause (ADJUST_ROLE)."""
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
        if qty > 0:
            from apps.inventory.models import StockLevel
            lvl = StockLevel.objects.filter(branch=branch, product=p, warehouse=warehouse).first()
            move = stock.receive(branch_id=branch.id, product_id=p.id, qty=qty, unit_cost=lvl.avg_cost if lvl else 0,
                                 kind=kind, source=source, user=user, reason=reason, warehouse_id=wh, batches=batches, serials=serials)
        else:
            move = stock.issue(branch_id=branch.id, product_id=p.id, qty=-qty, kind=kind, source=source, user=user, reason=reason,
                               warehouse_id=wh, batches=batches, serials=serials)
        value = abs(move.value)
        if value > 0:
            inv, gain = INV_ROLE[p.kind], qty > 0
            post_entry(legal_entity_id=branch.legal_entity_id, entry_date=accounting_date(), user=user, kind="auto", branch_id=branch.id,
                       source_type="inventory.adjust", source_id=str(move.id), event_type="stock.adjusted", memo=reason,
                       lines=[Line(inv, branch_id=branch.id, **({"debit": value} if gain else {"credit": value})),
                              Line(ADJUST_ROLE[cause][p.kind], branch_id=branch.id, **({"credit": value} if gain else {"debit": value}))])
        audit("inventory.adjusted", tenant_id=branch.tenant_id, actor=user, obj=move, reason=reason, data={"qty": str(qty), "cause": cause})
    return move


def _raise(code):
    raise DomainError(code=code)
