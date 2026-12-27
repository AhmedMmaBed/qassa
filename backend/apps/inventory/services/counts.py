"""Stock counting. Several people can count at once, on several devices, while the shop keeps selling.

Every entry records what the system held at that moment. The difference is counted − expected at the last entry, and approval
applies that difference as an ordinary adjustment to whatever is there by then: a sale after counting is never undone and a
quantity is never overwritten."""
import uuid
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Max, Sum
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.core.dates import accounting_date
from apps.core.errors import ConflictError, DomainError
from apps.core.services.infra import next_number
from apps.inventory.models import (Batch, BatchLevel, Product, ProductCategory, ProductLocation, Serial, StockCount, StockCountEntry, StockCountLine,
                                   StockCountMember, StockLevel, StockMove, StockMoveBatch, StockMoveSerial)
from apps.inventory.services import barcodes, purchasing, stock
from apps.inventory.services.duties import second_person

ZERO = Decimal("0")
S = StockCount.Status


def start(*, branch, warehouse, scope, user, blind=True, note="", category_ids=(), location_ids=(), product_ids=(), size=50, membership_ids=()) -> StockCount:
    products = Product.objects.filter(is_active=True).exclude(type__in=Product.NOT_STOCKED)
    levels = StockLevel.objects.filter(branch=branch, warehouse=warehouse)
    if scope == "category":
        ids, todo = set(), set(category_ids)
        while todo:                              # the sections and everything under them
            ids |= todo
            todo = set(ProductCategory.objects.filter(parent_id__in=todo).values_list("id", flat=True)) - ids
        products = products.filter(category_id__in=ids)
    elif scope == "location":
        products = products.filter(id__in=ProductLocation.objects.filter(location_id__in=location_ids, location__branch=branch, location__warehouse=warehouse)
                                   .values("product_id"))
    elif scope == "products":
        products = products.filter(id__in=product_ids)
    elif scope == "cycle":
        last = dict(StockCountLine.objects.filter(count__branch=branch, count__warehouse=warehouse, count__status=S.APPROVED, counted__isnull=False)
                    .values_list("product_id").annotate(m=Max("counted_at")))
        here = list(levels.filter(qty__gt=0, product__in=products).values_list("product_id", flat=True))
        here.sort(key=lambda p: (p in last, last.get(p), p))
        products = products.filter(id__in=here[:max(1, size)])
    else:
        products = products.filter(id__in=levels.filter(qty__gt=0).values("product_id"))
    products = list(products.values_list("id", "track_batch"))
    if not products and scope != "full":
        raise DomainError(code="count_empty")
    with transaction.atomic():
        year = accounting_date().year
        c = StockCount.objects.create(number=f"CNT-{year}-{next_number(branch.tenant_id, f'count:{year}'):06d}", branch=branch, warehouse=warehouse,
                                      scope=scope, blind=blind, note=note.strip(), created_by=user)
        rows, known, totals = [], {}, dict(levels.values_list("product_id", "qty"))
        for pid, b, q in BatchLevel.objects.filter(level__in=levels, qty__gt=0).values_list("level__product_id", "batch_id", "qty"):
            known.setdefault(pid, []).append((b, q))
        for pid, by_batch in products:
            if by_batch:
                mine = known.get(pid, [])
                rows += [(pid, b) for b, _ in mine]
                if totals.get(pid, ZERO) > sum((q for _, q in mine), ZERO) or not mine:
                    rows.append((pid, None))
            else:
                rows.append((pid, None))
        StockCountLine.objects.bulk_create([StockCountLine(tenant_id=c.tenant_id, count=c, product_id=p, batch_id=b) for p, b in rows], batch_size=1000)
        StockCountMember.objects.bulk_create([StockCountMember(tenant_id=c.tenant_id, count=c, membership_id=m) for m in set(membership_ids)])
        audit("inventory.count_started", tenant_id=c.tenant_id, actor=user, obj=c, data={"number": c.number, "scope": scope, "lines": len(rows)})
    return c


def _open(count, *allowed) -> StockCount:
    c = StockCount.objects.select_for_update().get(id=count.id)
    if c.status not in allowed:
        raise ConflictError(code="count_wrong_status", details={"status": c.status})
    return c


def _system(level, batch, product) -> Decimal:
    if batch is not None:
        return BatchLevel.objects.filter(level=level, batch=batch).values_list("qty", flat=True).first() or ZERO
    return stock.unbatched(level) if product.track_batch else level.qty


def add(count, *, user, membership=None, code="", product_id=None, qty=None, batch_id=None, batch_number="", client_id=None) -> tuple[StockCountLine, bool]:
    """One scan or typed quantity; returns the line and whether it was new (the same client_id twice counts once).
    A carton's barcode counts its content, a scale label its weight, a serial number one piece."""
    client_id = client_id or uuid.uuid4()
    with transaction.atomic():
        # entries of one count go in one after the other, and none after it was handed in
        c = StockCount.objects.select_for_update(no_key=True).get(id=count.id)
        if done := StockCountEntry.objects.select_related("line").filter(client_id=client_id).first():
            return done.line, False
        if c.status != S.COUNTING:
            raise ConflictError(code="count_wrong_status", details={"status": c.status})
        members = set(c.members.values_list("membership_id", flat=True))
        if members and (membership is None or membership.id not in members):
            raise DomainError(code="count_not_yours")
        serial, given = None, Decimal(qty) if qty not in (None, "") else None
        if code:
            serial = stock.find_serial(code)
            if serial is not None:
                product, amount = serial.product, Decimal("1")
            else:
                hit = barcodes.scan(code)
                product = hit["product"]
                if hit["price"] is not None and hit["qty"] is None:
                    raise DomainError(code="count_price_label")
                amount = hit["qty"] if hit["qty"] is not None else (given if given is not None else Decimal("1")) * (hit["unit"].factor if hit["unit"] else 1)
        else:
            product = Product.objects.filter(id=product_id).first() or _raise("product_unknown")
            amount = given
        if amount is None or amount == 0:
            raise DomainError(code="stock_qty_invalid")
        if not product.stocked:
            raise DomainError(code="product_not_stocked", details={"product": product.name_ar})
        if product.track_serial and serial is None:
            raise DomainError(code="serial_scan_needed", details={"product": product.name_ar})
        if serial is not None and (serial.status != Serial.Status.IN_STOCK or serial.branch_id != c.branch_id or serial.warehouse_id != c.warehouse_id):
            raise DomainError(code="serial_sold" if serial.status == Serial.Status.SOLD else "serial_not_here", details={"serial": serial.serial})
        batch = None
        if product.track_batch and (batch_id or batch_number):
            batch = Batch.objects.filter(product=product, **({"id": batch_id} if batch_id else {"number": batch_number.strip()})).first() or _raise("batch_unknown")
        lines = StockCountLine.objects.select_for_update().filter(count=c, product=product)
        line = lines.filter(batch=batch).first()
        if line is None:
            if product.track_batch and batch is None and lines.exists():
                raise DomainError(code="batch_required", details={"product": product.name_ar})
            if c.scope != "full" and not lines.exists():
                raise DomainError(code="count_out_of_scope", details={"product": product.name_ar})
            line = StockCountLine.objects.create(count=c, product=product, batch=batch)
        level = stock._level(c.branch_id, product.id, c.warehouse_id)
        now = _system(level, batch, product)
        try:
            with transaction.atomic():
                StockCountEntry.objects.create(line=line, round=line.round, qty=amount, system_qty=now, serial=serial, client_id=client_id, created_by=user)
        except IntegrityError:
            raise DomainError(code="serial_counted", details={"serial": serial.serial if serial else ""})
        entries = line.entries.filter(round=line.round)
        total = entries.aggregate(s=Sum("qty"))["s"]
        if total < 0:
            raise DomainError(code="stock_qty_invalid")
        line.counted, line.expected, line.counted_at = total, now, timezone.now()
        line.moved = entries.exclude(system_qty=now).exists()
        line.save(update_fields=["counted", "expected", "counted_at", "moved"])
        return line, True


def recount(count, *, line_ids, user) -> StockCount:
    """Throw away the figures of these lines and count them again; the old entries stay as history."""
    with transaction.atomic():
        c = _open(count, S.COUNTING, S.REVIEW)
        lines = list(c.lines.select_for_update().filter(id__in=line_ids))
        if not lines:
            raise DomainError(code="count_empty")
        for ln in lines:
            ln.round, ln.counted, ln.expected, ln.counted_at, ln.moved = ln.round + 1, None, None, None, False
            ln.save(update_fields=["round", "counted", "expected", "counted_at", "moved"])
        c.status = S.COUNTING
        c.save(update_fields=["status"])
        audit("inventory.count_recount", tenant_id=c.tenant_id, actor=user, obj=c, data={"number": c.number, "lines": [ln.id for ln in lines][:200]})
    return c


def submit(count, *, user) -> StockCount:
    with transaction.atomic():
        c = _open(count, S.COUNTING)
        if not c.lines.filter(counted__isnull=False).exists():
            raise DomainError(code="count_empty")
        c.status, c.submitted_by, c.submitted_at = S.REVIEW, user, timezone.now()
        c.save(update_fields=["status", "submitted_by", "submitted_at"])
        audit("inventory.count_submitted", tenant_id=c.tenant_id, actor=user, obj=c, data={"number": c.number})
    return c


def _missing_serials(c, line) -> list[Serial]:
    """Pieces the system has here, that were here when the line was counted, and that nobody scanned."""
    seen = line.entries.filter(round=line.round, serial__isnull=False).values("serial_id")
    here = Serial.objects.filter(product_id=line.product_id, branch_id=c.branch_id, warehouse_id=c.warehouse_id, status=Serial.Status.IN_STOCK).exclude(id__in=seen)
    if line.counted_at:
        here = here.exclude(id__in=StockMoveSerial.objects.filter(move__created_at__gt=line.counted_at, move__qty__gt=0).values("serial_id"))
    return list(here)


def _counted_since(c, line) -> Decimal:
    """What another count of the same place booked for this line after it was counted here: the same difference is not booked twice."""
    moves = StockMove.objects.filter(branch_id=c.branch_id, warehouse_id=c.warehouse_id, product_id=line.product_id, source_type="inventory.count",
                                     created_at__gt=line.counted_at).exclude(source_id=str(c.id))
    if line.product.track_batch:
        if line.batch_id:
            return StockMoveBatch.objects.filter(move__in=moves, batch_id=line.batch_id).aggregate(s=Sum("qty"))["s"] or ZERO
        moves = moves.filter(batches__isnull=True)
    return moves.aggregate(s=Sum("qty"))["s"] or ZERO


def approve(count, *, user, uncounted="keep") -> StockCount:
    """Book the differences, each as its own stock move and entry. uncounted: `keep` leaves lines nobody counted alone;
    `zero` says they are not there."""
    if uncounted not in ("keep", "zero"):
        raise DomainError(code="bad_action")
    with transaction.atomic():
        c = _open(count, S.REVIEW)
        writers = {c.created_by_id, *StockCountEntry.objects.filter(line__count=c).values_list("created_by_id", flat=True)}
        second_person(c.tenant_id, user, writers, "inventory.count.approve", places=[(c.branch_id, c.warehouse_id)])
        changed = 0
        stock.lock_levels(c.lines.values_list("product_id", flat=True), (c.branch_id, c.warehouse_id))
        for ln in c.lines.select_related("product", "batch").select_for_update(of=("self",)).order_by("product_id", "id"):
            if ln.counted is None and uncounted == "keep":
                continue
            level = stock._level(c.branch_id, ln.product_id, c.warehouse_id)
            serials = None
            if ln.product.track_serial:
                serials = _missing_serials(c, ln)
                delta = Decimal(-len(serials))
            elif ln.counted is None:
                delta = -_system(level, ln.batch, ln.product)
            else:
                delta = ln.counted - ln.expected - _counted_since(c, ln)
            if delta:
                if ln.product.track_batch and ln.batch is None and delta > 0:
                    raise DomainError(code="batch_required", details={"product": ln.product.name_ar})
                batches = [{"batch": ln.batch, "qty": abs(delta)}] if ln.batch_id else None
                if ln.product.track_batch and ln.batch is None:        # a shortage of stock that never had a batch: it leaves first anyway
                    if stock.unbatched(level) < -delta:
                        raise DomainError(code="stock_insufficient", details={"name": ln.product.name_ar, "available": str(stock.unbatched(level))})
                try:
                    purchasing.adjust(branch=c.branch, warehouse=c.warehouse, product_id=ln.product_id, qty_delta=delta, reason=c.number, user=user, cause="count",
                                      batches=batches, serials=serials, source=("inventory.count", c.id))
                except DomainError as e:       # sold or reserved since: that product has to be counted again
                    raise DomainError(code=e.code, details={**(e.details or {}), "name": ln.product.name_ar, "line": ln.id})
                changed += 1
            ln.adjusted = delta
            ln.save(update_fields=["adjusted"])
        c.status, c.closed_by, c.closed_at = S.APPROVED, user, timezone.now()
        c.save(update_fields=["status", "closed_by", "closed_at"])
        audit("inventory.count_approved", tenant_id=c.tenant_id, actor=user, obj=c, data={"number": c.number, "changed": changed, "uncounted": uncounted})
    return c


def cancel(count, *, user, reason) -> StockCount:
    if not reason.strip():
        raise DomainError(code="reason_required")
    with transaction.atomic():
        c = _open(count, S.COUNTING, S.REVIEW)
        c.status, c.closed_by, c.closed_at = S.CANCELLED, user, timezone.now()
        c.save(update_fields=["status", "closed_by", "closed_at"])
        audit("inventory.count_cancelled", tenant_id=c.tenant_id, actor=user, obj=c, reason=reason, data={"number": c.number})
    return c


def _raise(code):
    raise DomainError(code=code)
