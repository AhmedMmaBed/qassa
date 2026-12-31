"""Stock transfers: asked for → approved (the goods are reserved) → sent (in transit) → received → settled if something is missing.

Goods on the road sit in the sending branch's transit warehouse, so the stock value always equals the ledger. The value changes
branch only when the goods arrive: Dr inventory (receiving branch) / Cr inventory (sending branch). What never arrives is either
written off (Dr inventory losses / Cr inventory, sending branch) or put back on the sender's shelf."""
from dataclasses import dataclass, field
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounting.services.posting import Line, post_entry
from apps.audit.services.log import record as audit
from apps.core.dates import accounting_date
from apps.core.errors import ConflictError, DomainError
from apps.core.services.infra import next_number
from apps.inventory.models import Product, Serial, StockLevel, StockMoveBatch, StockTransfer, StockTransferLine, Warehouse
from apps.inventory.services import stock
from apps.inventory.services.duties import second_person
from apps.inventory.services.purchasing import INV_ROLE

ZERO = Decimal("0")
S = StockTransfer.Status
APPROVE = "inventory.transfer.approve"


@dataclass
class LineIn:
    product_id: int
    qty: Decimal
    batches: list = field(default_factory=list)      # sending: [{batch, qty}]
    serials: list = field(default_factory=list)      # sending and receiving: which pieces


def transit_of(branch) -> Warehouse:
    return Warehouse.objects.get_or_create(branch=branch, kind=Warehouse.Kind.TRANSIT, defaults={"name": "في الطريق / In transit"})[0]


def place(branch, warehouse):
    if warehouse is not None and (warehouse.branch_id != branch.id or not warehouse.is_active or warehouse.kind == Warehouse.Kind.TRANSIT):
        raise DomainError(code="warehouse_unknown")
    return branch.id, warehouse.id if warehouse else None


def post_between(*, product, value, from_branch, to_branch, source, source_id, event, memo, user):
    """Same company, other branch: the value of the goods changes branch in the ledger."""
    if value > 0 and from_branch.id != to_branch.id:
        role = INV_ROLE[product.kind]
        post_entry(legal_entity_id=to_branch.legal_entity_id, entry_date=accounting_date(), user=user, kind="auto", branch_id=to_branch.id,
                   source_type=source, source_id=str(source_id), event_type=event, memo=memo,
                   lines=[Line(role, debit=value, branch_id=to_branch.id), Line(role, credit=value, branch_id=from_branch.id)])


def request(*, from_branch, from_warehouse, to_branch, to_warehouse, lines: list[LineIn], user, note="") -> StockTransfer:
    if place(from_branch, from_warehouse) == place(to_branch, to_warehouse):
        raise DomainError(code="transfer_same_place")
    if from_branch.legal_entity_id != to_branch.legal_entity_id:      # that would be a sale between two companies, with an invoice
        raise DomainError(code="transfer_other_entity")
    want = {}
    for ln in lines:
        want[ln.product_id] = want.get(ln.product_id, ZERO) + Decimal(ln.qty)
    if not want or any(q <= 0 for q in want.values()):
        raise DomainError(code="stock_qty_invalid")
    found = {p.id: p for p in Product.objects.select_related("base_unit").filter(id__in=want, is_active=True)}
    for pid, q in want.items():
        p = found.get(pid) or _raise("product_unknown")
        if not p.stocked:
            raise DomainError(code="product_not_stocked", details={"product": p.name_ar})
        whole = p.track_serial or (p.base_unit_id and not p.base_unit.decimals)
        if whole and q != q.to_integral_value():
            raise DomainError(code="qty_invalid", details={"product": p.name_ar})
    with transaction.atomic():
        year = accounting_date().year
        t = StockTransfer.objects.create(number=f"TR-{year}-{next_number(from_branch.tenant_id, f'transfer:{year}'):06d}", from_branch=from_branch,
                                         from_warehouse=from_warehouse, to_branch=to_branch, to_warehouse=to_warehouse, note=note.strip(), requested_by=user)
        StockTransferLine.objects.bulk_create([StockTransferLine(tenant_id=t.tenant_id, transfer=t, product_id=pid, qty=q) for pid, q in want.items()])
        _log(t, "requested", user, {"lines": len(want)})
    return t


def _take(t, *allowed) -> StockTransfer:
    t = StockTransfer.objects.select_for_update().get(id=t.id)
    if t.status not in allowed:
        raise ConflictError(code="transfer_wrong_status", details={"status": t.status})
    return t


def _lock_goods(t):
    """Everything this transfer can touch, in the one order everybody uses, before the first entry is posted."""
    stock.lock_levels(t.lines.values_list("product_id", flat=True), (t.from_branch_id, t.from_warehouse_id), (t.from_branch_id, transit_of(t.from_branch).id),
                      (t.to_branch_id, t.to_warehouse_id))


def _to(t, status, who, user):
    t.status = status
    setattr(t, f"{who}_by", user)
    setattr(t, f"{who}_at", timezone.now())
    t.save()


def _log(t, step, user, data=None, reason=""):
    audit(f"inventory.transfer_{step}", tenant_id=t.tenant_id, actor=user, obj=t, reason=reason, data={"number": t.number, **(data or {})})


def _per_line(t, qtys):
    lines = {ln.id: ln for ln in t.lines.select_related("product").order_by("product_id")}
    if qtys is not None and set(qtys) - set(lines):
        raise DomainError(code="transfer_line_unknown")
    return lines


def approve(t, *, user, qtys: dict[int, Decimal] | None = None) -> StockTransfer:
    """qtys: line id → approved quantity (less than asked is fine). Reserves the goods at the sender."""
    with transaction.atomic():
        t = _take(t, S.REQUESTED)
        second_person(t.tenant_id, user, {t.requested_by_id}, APPROVE, places=[(t.from_branch_id, t.from_warehouse_id)])
        lines, some = _per_line(t, qtys), False
        for ln in lines.values():
            ln.approved = Decimal((qtys or {}).get(ln.id, ln.qty))
            if ln.approved < 0 or ln.approved > ln.qty:
                raise DomainError(code="stock_qty_invalid")
            if ln.approved:
                some = True
                stock.reserve(branch_id=t.from_branch_id, product_id=ln.product_id, warehouse_id=t.from_warehouse_id, qty=ln.approved)
                ln.save(update_fields=["approved"])
        if not some:
            raise DomainError(code="stock_qty_invalid")
        _to(t, S.APPROVED, "approved", user)
        _log(t, "approved", user)
    return t


def cancel(t, *, user, reason) -> StockTransfer:
    if not reason.strip():
        raise DomainError(code="reason_required")
    with transaction.atomic():
        t = _take(t, S.REQUESTED, S.APPROVED)
        for ln in _per_line(t, None).values():
            if t.status == S.APPROVED and ln.approved:
                stock.reserve(branch_id=t.from_branch_id, product_id=ln.product_id, warehouse_id=t.from_warehouse_id, qty=-ln.approved)
        _to(t, S.CANCELLED, "closed", user)
        _log(t, "cancelled", user, reason=reason)
    return t


def send(t, *, user, picks: dict[int, LineIn] | None = None) -> StockTransfer:
    """picks: line id → quantity, batches and serial numbers really loaded; nothing given = everything approved."""
    with transaction.atomic():
        t = _take(t, S.APPROVED)
        _lock_goods(t)
        lines, transit = _per_line(t, picks), transit_of(t.from_branch)
        some = False
        for ln in lines.values():
            pick = (picks or {}).get(ln.id)
            qty = Decimal(pick.qty) if pick else ln.approved
            if qty < 0 or qty > ln.approved:
                raise DomainError(code="stock_qty_invalid")
            if qty < ln.approved:
                stock.reserve(branch_id=t.from_branch_id, product_id=ln.product_id, warehouse_id=t.from_warehouse_id, qty=qty - ln.approved)
            if not qty:
                continue
            some = True
            stock.move(product_id=ln.product_id, qty=qty, src=(t.from_branch_id, t.from_warehouse_id), dst=(t.from_branch_id, transit.id),
                       source=("inventory.transfer", t.id), user=user, reason=t.number, release=qty,
                       batches=(pick.batches or None) if pick else None, serials=pick.serials if pick else None)
            ln.sent = qty
            ln.save(update_fields=["sent"])
        if not some:
            raise DomainError(code="stock_qty_invalid")
        _to(t, S.SENT, "sent", user)
        _log(t, "sent", user)
    return t


def _on_road(t, ln, qty, serials):
    """Which batches and pieces of this transfer are still in transit (several transfers share the transit warehouse)."""
    batches, pieces = None, None
    transit = transit_of(t.from_branch)
    mine = dict(move__source_type="inventory.transfer", move__source_id=str(t.id), move__product_id=ln.product_id, move__warehouse=transit)
    if ln.product.track_batch:
        left = {}
        for x in StockMoveBatch.objects.select_related("batch").filter(**mine).order_by("batch__expires_on", "id"):
            left.setdefault(x.batch_id, [x.batch, ZERO])[1] += x.qty
        batches, need = [], qty
        for b, q in left.values():
            if need > 0 and q > 0:
                batches.append({"batch": b, "qty": min(q, need)})
                need -= batches[-1]["qty"]
    if ln.product.track_serial:
        here = {s.id: s for s in Serial.objects.filter(warehouse=transit, product_id=ln.product_id, status=Serial.Status.IN_STOCK,
                                                       moves__move__source_type="inventory.transfer", moves__move__source_id=str(t.id)).distinct()}
        if serials:
            pieces = [stock.find_serial(x) for x in serials]
            if any(s is None or s.id not in here for s in pieces):
                raise DomainError(code="serial_unknown", details={"serial": ", ".join(map(str, serials))[:200]})
        elif len(here) == qty:
            pieces = list(here.values())
    return transit, batches, pieces


def _mine(t) -> Q:
    """The layers this transfer put in transit, or that an exchange put there in their place."""
    return Q(entered__source_type="inventory.transfer", entered__source_id=str(t.id)) | Q(stands_for__entered__source_type="inventory.transfer", stands_for__entered__source_id=str(t.id))


def _arrive(t, ln, qty, *, dst, user, serials=None, event):
    """Out of transit into dst, with the ledger following the branch."""
    transit, batches, pieces = _on_road(t, ln, qty, serials)
    out, _ = stock.move(product_id=ln.product_id, qty=qty, src=(t.from_branch_id, transit.id), dst=dst, source=("inventory.transfer", t.id), user=user,
                        reason=t.number, batches=batches, serials=pieces, only=_mine(t))
    if dst[0] != t.from_branch_id:
        post_between(product=ln.product, value=-out.value, from_branch=t.from_branch, to_branch=t.to_branch, source="inventory.transfer", source_id=out.id,
                     event=event, memo=t.number, user=user)


def receive(t, *, user, got: dict[int, LineIn] | None = None) -> StockTransfer:
    """got: line id → what arrived; nothing given = everything that was sent. Less than sent goes to review."""
    with transaction.atomic():
        t = _take(t, S.SENT)
        _lock_goods(t)
        short = {}
        for ln in _per_line(t, got).values():
            if not ln.sent:
                continue
            x = (got or {}).get(ln.id)
            qty = Decimal(x.qty) if x else ln.sent
            if qty < 0 or qty > ln.sent:
                raise DomainError(code="transfer_more_than_sent", details={"product": ln.product.name_ar, "sent": str(ln.sent)})
            if qty:
                _arrive(t, ln, qty, dst=(t.to_branch_id, t.to_warehouse_id), user=user, serials=x.serials if x else None, event="stock.transferred")
                ln.received = qty
                ln.save(update_fields=["received"])
            if qty < ln.sent:
                short[ln.product.sku] = str(ln.sent - qty)
        _to(t, S.REVIEW if short else S.DONE, "received", user)
        _log(t, "received", user, {"short": short} if short else None)
    return t


def settle(t, *, user, lines: dict[int, dict], reason) -> StockTransfer:
    """Decide about what did not arrive. lines: line id → {found, returned, lost}: arrived after all, back at the sender, or gone.
    Everything missing must be decided."""
    if not reason.strip():
        raise DomainError(code="reason_required")
    with transaction.atomic():
        t = _take(t, S.REVIEW)
        ours = any(Decimal(str(d.get(k) or 0)) > 0 for d in lines.values() for k in ("returned", "lost"))
        found = any(Decimal(str(d.get("found") or 0)) > 0 for d in lines.values())
        second_person(t.tenant_id, user, {t.sent_by_id, t.received_by_id}, APPROVE, places=[
            *([(t.from_branch_id, t.from_warehouse_id)] if ours else []), *([(t.to_branch_id, t.to_warehouse_id)] if found else [])])
        _lock_goods(t)
        transit = transit_of(t.from_branch)
        for ln in _per_line(t, lines).values():
            missing = ln.sent - ln.received
            d = {k: Decimal(str(lines.get(ln.id, {}).get(k) or 0)) for k in ("found", "returned", "lost")}
            if any(v < 0 for v in d.values()) or sum(d.values()) != missing:
                raise DomainError(code="transfer_difference_open", details={"product": ln.product.name_ar, "missing": str(missing)})
            pieces = lines.get(ln.id, {}).get("serials") or {}
            if d["found"]:
                _arrive(t, ln, d["found"], dst=(t.to_branch_id, t.to_warehouse_id), user=user, serials=pieces.get("found"), event="stock.transferred")
            if d["returned"]:
                _arrive(t, ln, d["returned"], dst=(t.from_branch_id, t.from_warehouse_id), user=user, serials=pieces.get("returned"), event="stock.transferred")
            if d["lost"]:
                from apps.inventory.services.purchasing import adjust
                _, batches, items = _on_road(t, ln, d["lost"], pieces.get("lost"))
                adjust(branch=t.from_branch, product_id=ln.product_id, qty_delta=-d["lost"], reason=f"{t.number}: {reason.strip()}", user=user, cause="shrinkage",
                       warehouse=transit, batches=batches, serials=items, source=("inventory.transfer", t.id), role="TRANSIT_LOSSES", only=_mine(t))
            ln.received += d["found"]
            ln.returned, ln.lost = d["returned"], d["lost"]
            ln.save(update_fields=["received", "returned", "lost"])
        _to(t, S.DONE, "closed", user)
        _log(t, "settled", user, reason=reason)
    return t


def relocate(*, branch, src, dst, lines: list[LineIn], user, reason) -> int:
    """At once, inside one branch: shelf → damaged, storage → shelf… No approval, no value change; every move is on record."""
    a, b = place(branch, src), place(branch, dst)
    if a == b:
        raise DomainError(code="transfer_same_place")
    if not lines:
        raise DomainError(code="stock_qty_invalid")
    with transaction.atomic():
        year = accounting_date().year
        ref = f"MV-{year}-{next_number(branch.tenant_id, f'relocate:{year}'):06d}"
        for ln in sorted(lines, key=lambda x: x.product_id):
            stock.move(product_id=ln.product_id, qty=ln.qty, src=a, dst=b, source=("inventory.relocate", ref), user=user, reason=reason.strip() or ref,
                       batches=ln.batches or None, serials=ln.serials or None)
        audit("inventory.relocated", tenant_id=branch.tenant_id, actor=user, obj=branch, reason=reason,
              data={"ref": ref, "from": src.name if src else "", "to": dst.name if dst else "", "lines": len(lines)})
    return ref


def close_warehouse_check(w: Warehouse):
    if StockLevel.objects.filter(warehouse=w, qty__gt=0).exists():
        raise DomainError(code="warehouse_not_empty")
    if StockTransfer.objects.filter(status__in=[S.REQUESTED, S.APPROVED, S.SENT, S.REVIEW]).filter(from_warehouse=w).exists() \
            or StockTransfer.objects.filter(status__in=[S.REQUESTED, S.APPROVED, S.SENT, S.REVIEW], to_warehouse=w).exists():
        raise DomainError(code="warehouse_in_use")


def _raise(code):
    raise DomainError(code=code)
