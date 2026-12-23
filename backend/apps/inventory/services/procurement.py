"""Purchase requests, requests for quotation and purchase orders. Nothing here touches the ledger: money and stock move when goods
are received (purchasing.receive_goods), exactly as for a purchase without an order, so a cost is recorded once."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.core.dates import accounting_date
from apps.core.errors import ConflictError, DomainError
from apps.core.money import allocate, cost, money
from apps.core.services.infra import next_number
from apps.inventory.models import (Product, PurchaseOrder, PurchaseOrderLine, PurchaseRequest, PurchaseRequestLine, Rfq, RfqLine, Supplier, SupplierItem,
                                   SupplierQuote, SupplierQuoteLine)
from apps.inventory.services import purchasing
from apps.tenancy.models import Membership

ZERO = Decimal("0")
PO, PR = PurchaseOrder.Status, PurchaseRequest.Status
APPROVE = "inventory.order.approve"


def _number(branch, prefix, key) -> str:
    year = accounting_date().year
    return f"{prefix}-{year}-{next_number(branch.tenant_id, f'{key}:{year}'):06d}"


def _raise(code, **details):
    raise DomainError(code=code, details=details or None)


def _lock(model, doc, code, *allowed):
    doc = model.objects.select_for_update().get(id=doc.id)
    if doc.status not in allowed:
        raise ConflictError(code=code, details={"status": doc.status})
    return doc


def _products(ids) -> dict:
    found = {p.id: p for p in Product.objects.select_related("base_unit").prefetch_related("units__unit").filter(id__in=ids, is_active=True)}
    for pid in ids:
        p = found.get(pid) or _raise("product_unknown")
        if not p.stocked:
            raise DomainError(code="product_not_stocked", details={"product": p.name_ar})
    return found


def _whole(p, qty):
    if (p.track_serial or (p.base_unit_id and not p.base_unit.decimals)) and qty != qty.to_integral_value():
        raise DomainError(code="qty_invalid", details={"product": p.name_ar})


def _wanted(lines) -> dict:
    """[{product_id, qty}] → product id → quantity, the same product added up."""
    want = {}
    for ln in lines:
        want[ln["product_id"]] = want.get(ln["product_id"], ZERO) + Decimal(ln["qty"])
    if not want or any(q <= 0 for q in want.values()):
        raise DomainError(code="stock_qty_invalid")
    found = _products(want)
    for pid, q in want.items():
        _whole(found[pid], q)
    return want


def _second_person(doc, user, writer_id):
    """Whoever wrote a document does not approve it, unless nobody else in the company could."""
    if writer_id != user.id:
        return
    for m in Membership.objects.select_related("role", "user").filter(tenant_id=doc.tenant_id, is_active=True, user__is_active=True).exclude(user=user):
        if m.has_perm(APPROVE):
            raise DomainError(code="needs_second_person")


def _log(doc, step, user, reason="", **data):
    audit(f"inventory.{step}", tenant_id=doc.tenant_id, actor=user, obj=doc, reason=reason, data={"number": doc.number, **data})


# ---------- requests ----------
def request(*, branch, lines, user, needed_on=None, note="") -> PurchaseRequest:
    want = _wanted(lines)
    notes = {ln["product_id"]: ln.get("note", "") for ln in lines}
    with transaction.atomic():
        r = PurchaseRequest.objects.create(number=_number(branch, "PR", "purchase_request"), branch=branch, needed_on=needed_on, note=note.strip(), created_by=user)
        PurchaseRequestLine.objects.bulk_create([PurchaseRequestLine(tenant_id=r.tenant_id, request=r, product_id=p, qty=q, note=notes[p]) for p, q in want.items()])
        _log(r, "purchase_requested", user, lines=len(want))
    return r


def decide(r, *, user, approve: bool, note="") -> PurchaseRequest:
    if not approve and not note.strip():
        raise DomainError(code="reason_required")
    with transaction.atomic():
        r = _lock(PurchaseRequest, r, "purchase_wrong_status", PR.REQUESTED)
        if approve:
            _second_person(r, user, r.created_by_id)
        r.status, r.decided_by, r.decided_at, r.decision_note = PR.APPROVED if approve else PR.REJECTED, user, timezone.now(), note.strip()
        r.save()
        _log(r, "purchase_request_approved" if approve else "purchase_request_rejected", user, reason=note)
    return r


def cancel_request(r, *, user, note="") -> PurchaseRequest:
    with transaction.atomic():
        r = _lock(PurchaseRequest, r, "purchase_wrong_status", PR.REQUESTED, PR.APPROVED)
        r.status, r.decision_note = PR.CANCELLED, note.strip()
        r.save(update_fields=["status", "decision_note"])
        _log(r, "purchase_request_cancelled", user, reason=note)
    return r


def _use_request(request_id, branch) -> PurchaseRequest | None:
    if not request_id:
        return None
    r = PurchaseRequest.objects.select_for_update().filter(id=request_id, branch=branch).first() or _raise("request_unknown")
    if r.status not in (PR.APPROVED, PR.ORDERED):
        raise ConflictError(code="purchase_wrong_status", details={"status": r.status})
    return r


# ---------- requests for quotation ----------
def ask(*, branch, lines, supplier_ids, user, request_id=None, answer_by=None, note="") -> Rfq:
    want, ids = _wanted(lines), list(dict.fromkeys(supplier_ids))
    if not ids or Supplier.objects.filter(id__in=ids, is_active=True).count() != len(ids):
        raise DomainError(code="supplier_unknown")
    with transaction.atomic():
        r = _use_request(request_id, branch)
        q = Rfq.objects.create(number=_number(branch, "RFQ", "rfq"), branch=branch, request=r, answer_by=answer_by, note=note.strip(), created_by=user)
        RfqLine.objects.bulk_create([RfqLine(tenant_id=q.tenant_id, rfq=q, product_id=p, qty=n) for p, n in want.items()])
        SupplierQuote.objects.bulk_create([SupplierQuote(tenant_id=q.tenant_id, rfq=q, supplier_id=s) for s in ids])
        _log(q, "rfq_created", user, suppliers=len(ids))
    return q


def answer(rfq, *, supplier_id, costs: dict, user, valid_until=None, lead_days=None, note="") -> SupplierQuote:
    """The supplier's prices, per line of the request (per the product's own unit). A line left out was not offered."""
    with transaction.atomic():
        rfq = _lock(Rfq, rfq, "purchase_wrong_status", Rfq.Status.OPEN)
        lines = set(rfq.lines.values_list("id", flat=True))
        if not costs or set(costs) - lines or any(Decimal(c) < 0 for c in costs.values()):
            raise DomainError(code="quote_lines_invalid")
        q = rfq.quotes.filter(supplier_id=supplier_id).first()
        if q is None:
            if not Supplier.objects.filter(id=supplier_id, is_active=True).exists():
                raise DomainError(code="supplier_unknown")
            q = SupplierQuote(rfq=rfq, supplier_id=supplier_id)
        q.answered_at, q.valid_until, q.lead_days, q.note = timezone.now(), valid_until, lead_days, note.strip()
        q.save()
        q.lines.all().delete()
        SupplierQuoteLine.objects.bulk_create([SupplierQuoteLine(tenant_id=q.tenant_id, quote=q, line_id=i, unit_cost=cost(c)) for i, c in costs.items()])
        _log(rfq, "rfq_answered", user, supplier=supplier_id)
    return q


def cancel_rfq(rfq, *, user) -> Rfq:
    with transaction.atomic():
        rfq = _lock(Rfq, rfq, "purchase_wrong_status", Rfq.Status.OPEN)
        rfq.status = Rfq.Status.CANCELLED
        rfq.save(update_fields=["status"])
        _log(rfq, "rfq_cancelled", user)
    return rfq


def award(rfq, *, picks: dict, user) -> list[PurchaseOrder]:
    """picks: rfq line id → quote id. Writes one draft order per chosen supplier."""
    with transaction.atomic():
        rfq = _lock(Rfq, rfq, "purchase_wrong_status", Rfq.Status.OPEN)
        offers = {(o.line_id, o.quote_id): o for o in SupplierQuoteLine.objects.select_related("quote", "line").filter(quote__rfq=rfq)}
        per = defaultdict(list)
        for line_id, quote_id in picks.items():
            o = offers.get((line_id, quote_id)) or _raise("quote_lines_invalid")
            if o.quote.valid_until and o.quote.valid_until < accounting_date():
                raise DomainError(code="quote_expired")
            per[o.quote].append({"product_id": o.line.product_id, "qty": o.line.qty, "unit_cost": o.unit_cost})
        if not per:
            raise DomainError(code="quote_lines_invalid")
        out = []
        for quote, lines in sorted(per.items(), key=lambda x: x[0].id):
            due = accounting_date() + timedelta(days=quote.lead_days) if quote.lead_days is not None else None
            out.append(order(branch=rfq.branch, supplier_id=quote.supplier_id, lines=lines, user=user, expected_on=due, request_id=rfq.request_id, rfq=rfq))
        rfq.status = Rfq.Status.AWARDED
        rfq.save(update_fields=["status"])
        _log(rfq, "rfq_awarded", user, orders=[o.number for o in out])
    return out


# ---------- orders ----------
@dataclass
class _Priced:
    row: dict
    net: Decimal


def _price(lines, discount) -> tuple[list[_Priced], Decimal]:
    """Lines after their own discount and their share of the order's discount. The sum is exact."""
    if not lines:
        raise DomainError(code="order_empty")
    found, out = _products({ln["product_id"] for ln in lines}), []
    for ln in lines:
        p, qty, unit_cost, off = found[ln["product_id"]], Decimal(ln["qty"]), cost(ln["unit_cost"]), money(ln.get("discount") or 0)
        name, factor = "", Decimal("1")
        if ln.get("unit_id"):
            u = next((u for u in p.units.all() if u.id == ln["unit_id"]), None) or _raise("unit_unknown")
            name, factor = u.unit.name_ar, u.factor
        gross = money(qty * unit_cost)
        if qty <= 0 or unit_cost < 0:
            raise DomainError(code="stock_qty_invalid")
        if off < 0 or off > gross:
            raise DomainError(code="discount_too_big")
        base = qty * factor
        if base != base.quantize(Decimal("0.001")):
            raise DomainError(code="qty_invalid", details={"product": p.name_ar})
        _whole(p, base)
        out.append(_Priced(dict(product=p, unit_name=name, unit_factor=factor, qty=qty, unit_cost=unit_cost, discount=off), gross - off))
    total, discount = sum((x.net for x in out), ZERO), money(discount or 0)
    if discount < 0 or discount > total:
        raise DomainError(code="discount_too_big")
    if discount:
        for x, part in zip(out, allocate(discount, [x.net for x in out])):
            x.net = max(x.net - part, ZERO)
    return out, money(total - discount)


def _write_lines(o, priced):
    PurchaseOrderLine.objects.bulk_create([PurchaseOrderLine(tenant_id=o.tenant_id, order=o, net=money(x.net), **x.row) for x in priced])


def order(*, branch, supplier_id, lines, user, warehouse=None, expected_on=None, discount=0, note="", request_id=None, rfq=None) -> PurchaseOrder:
    """lines: [{product_id, unit_id?, qty, unit_cost, discount?}]. Starts as a draft."""
    supplier = Supplier.objects.filter(id=supplier_id, is_active=True).first() or _raise("supplier_unknown")
    priced, total = _price(lines, discount)
    with transaction.atomic():
        r = _use_request(request_id, branch)
        o = PurchaseOrder.objects.create(number=_number(branch, "PO", "purchase_order"), branch=branch, warehouse=warehouse, supplier=supplier, request=r, rfq=rfq,
                                         expected_on=expected_on, discount=money(discount or 0), total=total, note=note.strip(), created_by=user)
        _write_lines(o, priced)
        if r is not None and r.status != PR.ORDERED:
            r.status = PR.ORDERED
            r.save(update_fields=["status"])
        _log(o, "order_created", user, total=str(total))
    return o


def edit(o, *, user, lines, supplier_id, warehouse=None, expected_on=None, discount=0, note="") -> PurchaseOrder:
    supplier = Supplier.objects.filter(id=supplier_id, is_active=True).first() or _raise("supplier_unknown")
    priced, total = _price(lines, discount)
    with transaction.atomic():
        o = _lock(PurchaseOrder, o, "purchase_wrong_status", PO.DRAFT)
        o.supplier, o.warehouse, o.expected_on, o.discount, o.total, o.note = supplier, warehouse, expected_on, money(discount or 0), total, note.strip()
        o.save()
        o.lines.all().delete()
        _write_lines(o, priced)
        _log(o, "order_edited", user, total=str(total))
    return o


def submit(o, *, user) -> PurchaseOrder:
    with transaction.atomic():
        o = _lock(PurchaseOrder, o, "purchase_wrong_status", PO.DRAFT)
        o.status, o.submitted_by, o.submitted_at, o.reason = PO.SUBMITTED, user, timezone.now(), ""
        o.save()
        _log(o, "order_submitted", user, total=str(o.total))
    return o


def approve(o, *, user) -> PurchaseOrder:
    with transaction.atomic():
        o = _lock(PurchaseOrder, o, "purchase_wrong_status", PO.SUBMITTED)
        for writer in {o.created_by_id, o.submitted_by_id}:
            _second_person(o, user, writer)
        o.status, o.approved_by, o.approved_at = PO.APPROVED, user, timezone.now()
        o.save()
        _log(o, "order_approved", user, total=str(o.total))
    return o


def send_back(o, *, user, reason) -> PurchaseOrder:
    if not reason.strip():
        raise DomainError(code="reason_required")
    with transaction.atomic():
        o = _lock(PurchaseOrder, o, "purchase_wrong_status", PO.SUBMITTED, PO.APPROVED)
        o.status, o.reason, o.approved_by, o.approved_at = PO.DRAFT, reason.strip(), None, None
        o.save()
        _log(o, "order_sent_back", user, reason=reason)
    return o


def close(o, *, user, reason) -> PurchaseOrder:
    """Nothing arrived: cancelled. Something did: closed, the rest is no longer expected."""
    if not reason.strip():
        raise DomainError(code="reason_required")
    with transaction.atomic():
        o = _lock(PurchaseOrder, o, "purchase_wrong_status", PO.DRAFT, PO.SUBMITTED, PO.APPROVED, PO.PARTIAL)
        o.status = PO.CLOSED if o.status == PO.PARTIAL else PO.CANCELLED
        o.reason, o.closed_by, o.closed_at = reason.strip(), user, timezone.now()
        o.save()
        _log(o, "order_closed" if o.status == PO.CLOSED else "order_cancelled", user, reason=reason)
    return o


def receive(o, *, user, lines, warehouse=None, notes="", supplier_ref="", pay="later", reference="", tax=0):
    """What arrived of an order: lines [{line_id, qty (own unit), batches, serials}]. More than was ordered is refused: that needs a
    new order. The value is the order's price after discounts; parts of a line add up to exactly its net amount."""
    if not lines:
        raise DomainError(code="receipt_empty")
    with transaction.atomic():
        o = _lock(PurchaseOrder, o, "order_not_receivable", PO.APPROVED, PO.PARTIAL)
        mine, ins = {ln.id: ln for ln in o.lines.select_related("product")}, []
        if len({x["line_id"] for x in lines}) != len(lines) or {x["line_id"] for x in lines} - set(mine):
            raise DomainError(code="order_line_unknown")
        for x in lines:
            ln, qty = mine[x["line_id"]], Decimal(x["qty"])
            if qty <= 0:
                raise DomainError(code="stock_qty_invalid")
            if ln.received + qty > ln.base_qty:
                raise DomainError(code="order_over_received", details={"product": ln.product.name_ar, "left": str(ln.base_qty - ln.received)})
            value = money(ln.net * (ln.received + qty) / ln.base_qty) - money(ln.net * ln.received / ln.base_qty)
            ins.append(purchasing.ReceiptLineIn(product_id=ln.product_id, qty=qty, unit_cost=cost(value / qty), value=value, order_line_id=ln.id,
                                                batches=x.get("batches") or [], serials=x.get("serials") or []))
            ln.received += qty
            ln.save(update_fields=["received"])
        grn = purchasing.receive_goods(branch=o.branch, supplier_id=o.supplier_id, lines=ins, user=user, notes=notes, warehouse=warehouse, order=o)
        o.status = PO.RECEIVED if all(ln.received == ln.base_qty for ln in mine.values()) else PO.PARTIAL
        o.save(update_fields=["status"])
        for i in ins:
            SupplierItem.objects.update_or_create(supplier_id=o.supplier_id, product_id=i.product_id, defaults={"cost": i.unit_cost})
        if supplier_ref.strip() and grn.total > 0:
            bill = purchasing.record_bill(receipt=grn, supplier_ref=supplier_ref, amount=grn.total + money(tax or 0), tax=tax, user=user)
            if pay != "later":
                purchasing.pay_bill(bill=bill, amount=bill.amount, reference=reference, user=user, method=pay)
        elif pay != "later" or tax:
            raise DomainError(code="bill_ref_required")
    return grn
