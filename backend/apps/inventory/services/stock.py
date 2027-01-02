"""Stock movements, at weighted-average cost or first in, first out (services/layers.py; level.layered says which). All writes lock the level row: one product in one place.

A place is a branch's shop floor (no warehouse) or one of its warehouses. Batches and serial numbers say which pieces moved;
they never change the value, which is always the average cost of the place, or that of its oldest layers. With layers, avg_cost is
the average of what is left: for display and price lists, never for what is posted.

A level keeps its value in fils next to its average cost. Every move changes it by exactly the amount that is posted, so the
stock account always equals the shelves. Rounding is settled by the next piece that leaves, and the last one takes all that is left."""
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.db import IntegrityError, transaction
from django.db.models import F, Q, Sum

from apps.audit.services.log import record as audit
from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.core.money import money
from apps.features.services import resolve
from apps.inventory.models import Batch, BatchLevel, LayerUse, Product, Serial, StockLayer, StockLevel, StockMove, StockMoveBatch, StockMoveSerial, StockValueChange, WarrantyClaim
from apps.inventory.services import layers

COST_Q = Decimal("0.000001")
ZERO = Decimal("0")
Kind = StockMove.Kind


def _level(branch_id, product_id, warehouse_id=None) -> StockLevel:
    at = dict(branch_id=branch_id, product_id=product_id, warehouse_id=warehouse_id)
    here = StockLevel.objects.select_for_update()
    lvl = here.filter(**at).first()
    if lvl is None:
        StockLevel.objects.get_or_create(**at)
        lvl = here.get(**at)
    return lvl


def lock_levels(product_ids, *places) -> None:
    """Lock the stock of several products at once, always in the same order (product, branch, place), before anything is posted:
    two documents that touch the same goods then wait for each other instead of blocking each other. places: (branch_id, warehouse_id)."""
    ids, at = sorted(set(product_ids)), Q(pk__in=[])
    for branch_id, wh in places:
        at |= Q(branch_id=branch_id, warehouse_id=wh) if wh else Q(branch_id=branch_id, warehouse__isnull=True)
    list(StockLevel.objects.select_for_update().filter(at, product_id__in=ids).order_by("product_id", "branch_id", F("warehouse_id").asc(nulls_first=True))
         .values_list("id", flat=True))


def lock_everywhere(product_ids, legal_entity_id) -> None:
    """Every place of the legal entity that has ever held these goods."""
    lock_levels(product_ids, *set(StockLevel.objects.filter(product_id__in=product_ids, branch__legal_entity_id=legal_entity_id).values_list("branch_id", "warehouse_id")))


def average(levels) -> Decimal | None:
    """What one piece costs over several places: what they are worth ÷ how many there are. With nothing left, the last cost known."""
    here = [x for x in levels if x.qty > 0]
    if len(here) > 1:
        return (sum(x.value for x in here) / sum(x.qty for x in here)).quantize(COST_Q, ROUND_HALF_UP)
    return here[0].avg_cost if here else max((x.avg_cost for x in levels), default=None)


def _worth(lvl, value) -> None:
    lvl.value = value
    lvl.avg_cost = (value / lvl.qty).quantize(COST_Q, ROUND_HALF_UP)
    lvl.save(update_fields=["qty", "avg_cost", "value"])


def tracking(product_id) -> dict:
    return Product.objects.values("track_batch", "track_expiry", "track_serial", "actual_cost", "name_ar").get(id=product_id)


def _write(lvl, *, kind, qty, unit_cost, value, source, user, reason, batches=(), serials=()) -> StockMove:
    m = StockMove.objects.create(branch_id=lvl.branch_id, warehouse_id=lvl.warehouse_id, product_id=lvl.product_id, kind=kind, qty=qty, unit_cost=unit_cost,
                                 value=value, source_type=source[0], source_id=str(source[1]), created_by=user, reason=reason)
    sign = 1 if qty > 0 else -1
    for b, q in batches:
        StockMoveBatch.objects.create(move=m, batch=b, qty=sign * q)
    for s in serials:
        StockMoveSerial.objects.create(move=m, serial=s)
    m.took_batches, m.took_serials = list(batches), list(serials)
    return m


def receive(*, branch_id, product_id, qty, unit_cost, kind=Kind.RECEIPT, source=("", ""), user=None, reason="",
            warehouse_id=None, batches=None, serials=None, supplier_id=None, value=None, rows=None, buy_back=False) -> StockMove:
    """Stock in at a cost; the average cost is re-weighted. batches: [{batch | number, expires_on, made_on, supplier_ref, qty}];
    serials: Serial rows coming back, or texts / {serial, serial2} for new ones.
    value: the exact amount, when it is not qty × unit_cost rounded. rows: the layers these pieces already belong to (layers.New).
    buy_back: pieces we sold may come in again, bought from the customer."""
    qty, unit_cost = Decimal(qty), Decimal(unit_cost)
    value = money(qty * unit_cost if value is None else value)
    if qty <= 0 or unit_cost < 0 or value < 0:
        raise DomainError(code="stock_qty_invalid")
    with transaction.atomic():
        lvl = _level(branch_id, product_id, warehouse_id)
        track = tracking(product_id)
        lvl.qty += qty
        _worth(lvl, lvl.value + value)
        got = _batches_in(lvl, track, qty, batches, strict=kind in (Kind.RECEIPT, Kind.ADJUST), cost=unit_cost, supplier_id=supplier_id)
        items = _serials_in(lvl, track, qty, serials, new=kind in (Kind.RECEIPT, Kind.ADJUST), buy_back=buy_back)
        m = _write(lvl, kind=kind, qty=qty, unit_cost=unit_cost, value=value, source=source, user=user, reason=reason,
                   batches=got, serials=items)
        if lvl.layered:
            if track["actual_cost"]:
                rows = rows or layers.each(items, value)
                for r, s in zip(rows, items, strict=True):           # a piece that is new to the program has its row only now
                    r.serial_id = r.serial_id or s.id
            layers.add(lvl, m, rows or [layers.New(qty, value)])
        return m


def take_back(*, invoice, product_id, qty, unit_cost, source, user, reason="", batches=None, serials=None) -> StockMove:
    """Sold pieces back on the shelf at the cost they left with: several partial returns add up to exactly the cost of the sale."""
    from apps.pos.models import CreditNote
    mine = StockMove.objects.filter(product_id=product_id, branch_id=invoice.branch_id)
    sales = mine.filter(kind=Kind.SALE, source_type="pos.invoice", source_id=str(invoice.id))
    if tracking(product_id)["actual_cost"]:
        return _pieces_back(sales, serials or [], branch_id=invoice.branch_id, product_id=product_id, kind=Kind.RETURN, source=source, user=user, reason=reason, batches=batches)
    if StockLevel.objects.filter(branch_id=invoice.branch_id, product_id=product_id, warehouse__isnull=True, layered=True).exists():
        with transaction.atomic():
            _level(invoice.branch_id, product_id)
            rows = layers.undo(sales, qty)
            over = qty - sum(r.qty for r in rows)                # parts of a bundle are rounded: more may come back than left, and it is worth nothing
            if over:
                rows.append(layers.New(over, ZERO if sales.exists() else money(over * unit_cost)))
            value = sum(r.value for r in rows)
            return receive(branch_id=invoice.branch_id, product_id=product_id, qty=qty, unit_cost=layers.unit(value, qty), kind=Kind.RETURN, source=source,
                           user=user, reason=reason, batches=batches, serials=serials, value=value, rows=rows)
    sold = sales.aggregate(q=Sum("qty"), v=Sum("value"))
    notes = [str(pk) for pk in CreditNote.objects.filter(invoice=invoice).values_list("pk", flat=True)]
    back = mine.filter(kind=Kind.RETURN, source_type="pos.credit_note", source_id__in=notes).aggregate(q=Sum("qty"), v=Sum("value"))
    value = None
    if sold["q"]:
        so_far = min((back["q"] or ZERO) + qty, -sold["q"])      # parts of a bundle are rounded: never more than what left
        value = max(money(sold["v"] * so_far / sold["q"]) - (back["v"] or ZERO), ZERO)
    return receive(branch_id=invoice.branch_id, product_id=product_id, qty=qty, unit_cost=unit_cost, kind=Kind.RETURN, source=source,
                   user=user, reason=reason, batches=batches, serials=serials, value=value)


def _pieces_back(sales, pieces, *, branch_id, product_id, **kw) -> StockMove:
    """Actual cost: each piece comes back at what it cost itself, with the costs that came after the sale. A piece given under warranty in place of a sold one
    is worth its own cost; the sale gives back what the first piece cost. Move.replaced: [(the replacement's movement, the difference)], for the
    entry; without a movement it is what a write-down takes of the later costs, or gives back."""
    from apps.inventory.services import purchasing
    with transaction.atomic():
        _level(branch_id, product_id)
        rows, replaced, sold = [], [], set(sales.values_list("id", flat=True))
        for s in pieces:
            u = layers.last_use(s)
            if u is None:
                raise DomainError(code="stock_layers_differ", details={"product": product_id})
            row, _, loss = layers.came_from(u)
            rows.append(row)
            replaced.append((None, -loss))
            was = u                       # back from claim to claim, by how each piece left the time before, to the one that was sold
            while was is not None and was.move.source_type == purchasing.WARRANTY:
                broken = WarrantyClaim.objects.get(id=was.move.source_id).serial_id
                was = LayerUse.objects.filter(layer__serial=broken, id__lt=was.id).select_related("layer", "move").order_by("-id").first()
            if was is None or was.move_id not in sold:
                raise DomainError(code="stock_layers_differ", details={"product": product_id})
            if was.id != u.id:
                replaced.append((u.move, u.value - was.value - layers.later(was)))
        value = sum((r.value for r in rows), ZERO)
        m = receive(branch_id=branch_id, product_id=product_id, qty=Decimal(len(rows)), unit_cost=layers.unit(value, len(rows)) if rows else ZERO, value=value, rows=rows,
                    serials=pieces, **kw)
        m.replaced = replaced
        return m


def revalue(lvl, amount, *, kind, user, source="", reason="") -> None:
    """The pieces stay and their value changes. The caller holds the level's lock, posts the entry, and takes no more than there is."""
    if lvl.layered:                       # the caller has to say which layers: revalue_layer, write_down
        raise DomainError(code="stock_layers_differ", details={"product": lvl.product_id})
    _revalue(lvl, amount, kind=kind, user=user, source=source, reason=reason)


def revalue_layer(layer, amount, *, kind, user, source="", reason="") -> Decimal:
    """The same for one layer. Returns the part that a write-down takes: a loss (+), or a loss given back (−). It is not in the value."""
    lvl, note = StockLevel.objects.select_for_update().get(id=layer.level_id), dict(user=user, source=source, reason=reason)
    loss = layers.change(layer, amount)
    parts = [(amount, kind), (-loss, StockValueChange.Kind.WRITE_DOWN)]
    for v, k in parts if loss > 0 else reversed(parts):          # a loss given back comes first: never below nothing on the way
        if v:
            _revalue(lvl, v, kind=k, **note)
    layers.verify(lvl)
    return loss


def write_down(lvl, unit_value, loss, *, user, reason, piece=None) -> None:
    """Every piece of the place is carried at no more than unit_value, `loss` in all. The caller holds the lock and posts the entry."""
    if lvl.layered:
        layers.write_down(lvl, unit_value, loss, piece)
    _revalue(lvl, -loss, kind=StockValueChange.Kind.WRITE_DOWN, user=user, reason=reason)
    if lvl.layered:
        layers.verify(lvl)


def write_back(lvl, unit_value, gain, *, user, reason, piece=None) -> None:
    """The other way: `gain` of an earlier write-down is given back. The caller keeps it within what is still written down."""
    if lvl.layered:
        layers.write_back(lvl, unit_value, gain, piece)
    _revalue(lvl, gain, kind=StockValueChange.Kind.WRITE_DOWN, user=user, reason=reason)
    if lvl.layered:
        layers.verify(lvl)


def _revalue(lvl, amount, *, kind, user, source="", reason="") -> None:
    _worth(lvl, lvl.value + amount)
    StockValueChange.objects.create(branch_id=lvl.branch_id, warehouse_id=lvl.warehouse_id, product_id=lvl.product_id, kind=kind, amount=amount,
                                    source=source, reason=reason, created_by=user)


def issue(*, branch_id, product_id, qty, kind=Kind.SALE, source=("", ""), user=None, reason="",
          warehouse_id=None, batches=None, serials=None, release=ZERO, only=None, root=None, held=None) -> StockMove:
    """Stock out at the current average cost, or that of the oldest layers. Refuses to go below zero, or below what is reserved for somebody else.
    release: how much of the reservation this very issue uses. batches: [{batch, qty}]; left out, the batch that expires
    first goes first, and expired or blocked ones are never picked.
    With layers: only (a Q) says which of them may leave; root is the receipt movement whose own pieces go back to the supplier (layers.recall);
    held: layers.Held, for a document with many lines; the caller writes it."""
    qty = Decimal(qty)
    if qty <= 0:
        raise DomainError(code="stock_qty_invalid")
    with transaction.atomic():
        lvl = _level(branch_id, product_id, warehouse_id)
        track = tracking(product_id)
        lvl.reserved -= release
        if lvl.available < qty:
            raise DomainError(code="stock_insufficient", message="Not enough stock",
                              details={"product": product_id, "name": track["name_ar"], "available": str(lvl.available)})
        taken = _batches_out(lvl, track, qty, batches, selling=kind == Kind.SALE) if track["track_batch"] else []
        items = _serials_out(lvl, track, qty, serials, kind) if track["track_serial"] else []
        if lvl.layered:
            swaps = []
            if track["actual_cost"]:                         # the pieces named, and no others
                own = Q(serial__in=items) if root is None else Q(serial__in=items, root_id=root)
                if StockLayer.objects.filter(own, level=lvl, qty__gt=0).count() != qty:
                    raise DomainError(code="return_pieces_not_found" if root else "stock_layers_differ", details={"product": product_id})
                uses = layers.take(lvl, qty, own, held)
            elif root is None:
                uses = layers.take(lvl, qty, only, held)         # with the level as it was
            else:
                uses, swaps = layers.recall(lvl, root, qty)
                if fix := -sum(s.change for s in swaps):   # this place gets the receipt's pieces for its own
                    _revalue(lvl, fix, kind=StockValueChange.Kind.RETURN, user=user, source=str(source[1]), reason=reason)
            out = sum(u.value for u in uses)
            lvl.qty -= qty
            lvl.value -= out
            if lvl.qty:
                lvl.avg_cost = layers.unit(lvl.value, lvl.qty)
            lvl.save(update_fields=["qty", "reserved", "avg_cost", "value"])
            m = _write(lvl, kind=kind, qty=-qty, unit_cost=layers.unit(out, qty), value=-out, source=source, user=user, reason=reason, batches=taken, serials=items)
            layers.record(m, uses, held)
            m.took_layers, m.swaps = uses, swaps
            if root is not None:
                _exchange(m, user, str(source[1]), reason)
                layers.verify(lvl)
            return m
        lvl.qty -= qty
        # the shelf goes down to what is left at the average cost, and the move takes the difference: nothing is lost in rounding
        left = min(money(lvl.qty * lvl.avg_cost), lvl.value) if lvl.qty else ZERO
        out, lvl.value = lvl.value - left, left
        lvl.save(update_fields=["qty", "reserved", "value"])
        return _write(lvl, kind=kind, qty=-qty, unit_cost=lvl.avg_cost, value=-out, source=source, user=user, reason=reason,
                      batches=taken, serials=items)


def _exchange(m, user, source, reason) -> None:
    """The other shelves of a supplier return's exchanges: other pieces, so another value."""
    layers.settle(m, m.swaps)
    shelves = {}
    for s in m.swaps:
        if s.held_by is None:
            shelves[s.gives.layer.level_id] = shelves.get(s.gives.layer.level_id, ZERO) + s.change
    for pk, v in sorted(shelves.items()):
        lvl = StockLevel.objects.select_for_update().get(id=pk)
        if v:
            _revalue(lvl, v, kind=StockValueChange.Kind.RETURN, user=user, source=source, reason=reason)
        layers.verify(lvl)


def move(*, product_id, qty, src, dst, source, user, reason="", batches=None, serials=None, release=ZERO, only=None) -> tuple[StockMove, StockMove]:
    """From one place to another at the sender's cost. src/dst: (branch_id, warehouse_id). Posts nothing: see transfers.py."""
    if src == dst:
        raise DomainError(code="transfer_same_place")
    with transaction.atomic():
        for branch_id, wh in sorted((src, dst), key=lambda x: (x[0], x[1] or 0)):     # always the same order: two opposite moves cannot block each other
            lvl = _level(branch_id, product_id, wh)
        out = issue(branch_id=src[0], warehouse_id=src[1], product_id=product_id, qty=qty, kind=Kind.TRANSFER, source=source, user=user, reason=reason,
                    batches=batches, serials=serials, release=release, only=only)
        back = receive(branch_id=dst[0], warehouse_id=dst[1], product_id=product_id, qty=qty, unit_cost=out.unit_cost, value=-out.value, kind=Kind.TRANSFER, source=source,
                       user=user, reason=reason, batches=[{"batch": b, "qty": q} for b, q in out.took_batches], serials=out.took_serials,
                       rows=layers.moved(out.took_layers) if lvl.layered else None)
        return out, back


def reserve(*, branch_id, product_id, warehouse_id, qty):
    """Hold stock for a transfer (a negative qty lets it go)."""
    lvl = _level(branch_id, product_id, warehouse_id)
    if qty > lvl.available:
        raise DomainError(code="stock_insufficient", details={"product": product_id, "name": tracking(product_id)["name_ar"], "available": str(lvl.available)})
    lvl.reserved += qty
    lvl.save(update_fields=["reserved"])


# ---------- batches ----------
def batch_for(product_id, number, *, expires_on=None, made_on=None, supplier_ref="", cost=None, supplier_id=None, need_expiry=False) -> Batch:
    number = str(number or "").strip()
    if not number:
        raise DomainError(code="batch_required")
    b = Batch.objects.filter(product_id=product_id, number=number).first()
    if b is not None:
        if expires_on and b.expires_on and expires_on != b.expires_on:
            raise DomainError(code="batch_expiry_differs", details={"batch": number, "expires_on": b.expires_on.isoformat()})
        return b
    if need_expiry and not expires_on:
        raise DomainError(code="expiry_required", details={"batch": number})
    if made_on and expires_on and made_on > expires_on:
        raise DomainError(code="batch_dates_invalid", details={"batch": number})
    return Batch.objects.create(product_id=product_id, number=number, expires_on=expires_on, made_on=made_on, supplier_ref=supplier_ref or "",
                                unit_cost=cost, supplier_id=supplier_id)


def unbatched(lvl: StockLevel) -> Decimal:
    return lvl.qty - (lvl.batches.aggregate(s=Sum("qty"))["s"] or ZERO)


def _add_to_batch(lvl, batch, qty):
    row, _ = BatchLevel.objects.get_or_create(level=lvl, batch=batch)
    row.qty += qty
    row.save(update_fields=["qty"])


def _batches_in(lvl, track, qty, rows, *, strict, cost, supplier_id):
    if not track["track_batch"]:
        return []
    out, total = [], ZERO
    for r in rows or ():
        q = Decimal(str(r["qty"]))
        if q <= 0:
            raise DomainError(code="stock_qty_invalid")
        b = r.get("batch") or batch_for(lvl.product_id, r.get("number"), expires_on=r.get("expires_on"), made_on=r.get("made_on"),
                                        supplier_ref=r.get("supplier_ref", ""), cost=cost, supplier_id=supplier_id, need_expiry=track["track_expiry"])
        if b.product_id != lvl.product_id:
            raise DomainError(code="batch_unknown")
        _add_to_batch(lvl, b, q)
        out.append((b, q))
        total += q
    if total > qty or (strict and total != qty):
        raise DomainError(code="batch_required" if not rows else "batch_qty_mismatch", details={"product": track["name_ar"], "qty": str(qty), "batches": str(total)})
    return out


def _batches_out(lvl, track, qty, rows, selling=False):
    here = {x.batch_id: x for x in lvl.batches.select_related("batch").filter(qty__gt=0)}
    old = lvl.qty - sum((x.qty for x in here.values()), ZERO)         # from before batches were tracked
    if rows is not None:                     # chosen by a person: any batch, expired ones too (that is how they are thrown away), except to a customer
        want = {}
        for r in rows:
            bid = r["batch"].id if isinstance(r["batch"], Batch) else int(r["batch"])
            want[bid] = want.get(bid, ZERO) + Decimal(str(r["qty"]))
        total = sum(want.values(), ZERO)
        if any(q <= 0 for q in want.values()) or total > qty or qty - total > old:
            raise DomainError(code="batch_qty_mismatch", details={"product": track["name_ar"], "qty": str(qty), "batches": str(total)})
        picks = [(here.get(bid), q) for bid, q in want.items()]
        for x, q in picks:
            if x is None or x.qty < q:
                raise DomainError(code="batch_insufficient", details={"product": track["name_ar"], "batch": x.batch.number if x else "", "available": str(x.qty if x else 0)})
            if selling and not sellable(x.batch):
                raise DomainError(code="stock_expired", message="Expired or blocked goods are not sold", details={"product": track["name_ar"], "available": "0"})
    else:
        left, picks = qty - min(old, qty), []       # the old stock is sold first
        for x in sorted((x for x in here.values() if sellable(x.batch)), key=lambda x: (x.batch.expires_on or date.max, x.batch_id)):
            if left <= 0:
                break
            picks.append((x, min(left, x.qty)))
            left -= picks[-1][1]
        if left > 0:
            raise DomainError(code="stock_expired", message="What is left is expired or blocked", details={"product": track["name_ar"], "available": str(qty - left)})
    for x, q in picks:
        x.qty -= q
        x.save(update_fields=["qty"])
    return [(x.batch, q) for x, q in picks]


def sellable(b: Batch, on=None) -> bool:
    return b.status == Batch.Status.ACTIVE and (b.expires_on is None or b.expires_on >= (on or business_date()))


# ---------- serial numbers ----------
def clean_serial(text) -> str:
    s = "".join(str(text or "").split()).upper()
    if not s or len(s) > 60:
        raise DomainError(code="serial_invalid", details={"serial": s[:60]})
    return s


def valid_imei(s: str) -> bool:
    if not (s.isascii() and s.isdigit() and len(s) == 15):
        return False
    return sum(d if i % 2 == 0 else sum(divmod(d * 2, 10)) for i, d in enumerate(map(int, s))) % 10 == 0


def find_serial(text) -> Serial | None:
    try:
        s = clean_serial(text)
    except DomainError:
        return None
    now = Serial.objects.filter(bought_back=False)
    return now.filter(serial=s).first() or now.filter(serial2=s).first()


def _pair(x):
    if isinstance(x, dict):
        return clean_serial(x.get("serial")), clean_serial(x["serial2"]) if x.get("serial2") else ""
    return clean_serial(x), ""


def _bought_back(old: Serial, first, second) -> tuple[str, str]:
    """The customer's piece is ours again: the sold row stays as the history of that sale. Returns the numbers of the piece's new row."""
    busy = DomainError(code="serial_in_claim", details={"serial": old.serial})
    if old.claims.exclude(status=WarrantyClaim.Status.DONE).exists():      # before the lock too: a claim being closed holds the piece and waits for the shelf
        raise busy
    old = Serial.objects.select_for_update().get(id=old.id)
    if old.bought_back or old.status != Serial.Status.SOLD or (second and {first, second} != {old.serial, old.serial2 or second}):
        raise DomainError(code="serial_exists", details={"serial": first})
    if old.claims.exclude(status=WarrantyClaim.Status.DONE).exists():
        raise busy
    Serial.objects.filter(id=old.id).update(bought_back=True)
    return old.serial, old.serial2 or second


def cancel_buy_back(pieces, *, source, user) -> None:
    """Pieces that go back out on the purchase that brought them in (source), that never left otherwise since (sold, or given as a warranty replacement): when that purchase was a buy-back, it was a mistake or was
    called off. The customer has the old sale again, with its return and warranty."""
    for s in pieces:
        moves = StockMove.objects.filter(serials__serial=s).order_by("id")
        old = Serial.objects.filter(serial=s.serial, bought_back=True, status=Serial.Status.SOLD, id__lt=s.id).order_by("-id").first()
        first = moves.first()
        if old is None or (first.source_type, first.source_id) != (source[0], str(source[1])) or moves.filter(qty__lt=0).exclude(kind=Kind.TRANSFER).count() > 1:
            continue
        Serial.objects.filter(id=s.id).update(bought_back=True)
        Serial.objects.filter(id=old.id).update(bought_back=False)
        audit("inventory.buy_back_cancelled", tenant_id=s.tenant_id, actor=user, obj=old, data={"serial": s.serial})


def _serials_in(lvl, track, qty, rows, *, new, buy_back=False):
    if not track["track_serial"]:
        return []
    rows = list(rows or ())
    if len(rows) != qty:
        raise DomainError(code="serials_required", details={"product": track["name_ar"], "qty": str(qty), "given": len(rows)})
    out = []
    for x in rows:
        if isinstance(x, Serial):
            s = x
        else:
            first, second = _pair(x)
            s = find_serial(first) or (find_serial(second) if second else None)
            if new and s is not None and s.status == Serial.Status.SOLD:
                if not buy_back:
                    raise DomainError(code="serial_sold_before", details={"serial": first})
                (first, second), s = _bought_back(s, first, second), None
            if s is not None and not (new and s.status == Serial.Status.OUT and s.product_id == lvl.product_id):
                raise DomainError(code="serial_exists", details={"serial": first})
            if s is not None and not Serial.objects.select_for_update().filter(id=s.id, status=Serial.Status.OUT).exists():     # somebody else has just entered it
                raise DomainError(code="serial_exists", details={"serial": first})
            if s is None and any(len(n) == 15 and n.isdigit() and not valid_imei(n) for n in (first, second)) and resolve.has(lvl.tenant_id, "imei", lvl.branch_id):
                raise DomainError(code="imei_invalid", details={"serial": first})        # a mistyped digit is caught here, not at the repair desk
            if second and (second == first or (s is None and find_serial(second))):
                raise DomainError(code="serial_exists", details={"serial": second})
            if s is None:
                try:
                    with transaction.atomic():
                        s = Serial.objects.create(product_id=lvl.product_id, serial=first, serial2=second, branch_id=lvl.branch_id, warehouse_id=lvl.warehouse_id)
                except IntegrityError:                     # another till added it at the same moment
                    raise DomainError(code="serial_exists", details={"serial": first})
        if s.product_id != lvl.product_id:
            raise DomainError(code="serial_unknown", details={"serial": s.serial})
        s.status, s.branch_id, s.warehouse_id, s.sold_line, s.sold_on, s.warranty_until = Serial.Status.IN_STOCK, lvl.branch_id, lvl.warehouse_id, None, None, None
        s.save(update_fields=["status", "branch", "warehouse", "sold_line", "sold_on", "warranty_until"])
        out.append(s)
    return out


def _serials_out(lvl, track, qty, rows, kind):
    rows = list(rows or ())
    if len(rows) != qty:
        raise DomainError(code="serials_required", details={"product": track["name_ar"], "qty": str(qty), "given": len(rows)})
    out, seen = [], set()
    for x in rows:
        s = x if isinstance(x, Serial) else find_serial(x)
        s = Serial.objects.select_for_update().filter(id=s.id, product_id=lvl.product_id).first() if s else None
        if s is None:
            raise DomainError(code="serial_unknown", details={"serial": str(getattr(x, "serial", x))[:60]})
        if s.id in seen or s.status != Serial.Status.IN_STOCK or s.branch_id != lvl.branch_id or s.warehouse_id != lvl.warehouse_id:
            raise DomainError(code="serial_sold" if s.status == Serial.Status.SOLD else "serial_not_here", details={"serial": s.serial})
        seen.add(s.id)
        if kind != Kind.TRANSFER:
            s.status = Serial.Status.SOLD if kind == Kind.SALE else Serial.Status.OUT
            s.save(update_fields=["status"])
        out.append(s)
    return out


def assign_batch(*, level: StockLevel, number, qty, user, **dates) -> Batch:
    """Name the batch of stock that is already on the shelf. Nothing moves."""
    qty = Decimal(qty)
    with transaction.atomic():
        lvl = StockLevel.objects.select_for_update().get(id=level.id)
        track = tracking(lvl.product_id)
        if not track["track_batch"]:
            raise DomainError(code="not_tracked")
        if qty <= 0 or qty > unbatched(lvl):
            raise DomainError(code="stock_insufficient", details={"available": str(unbatched(lvl))})
        b = batch_for(lvl.product_id, number, need_expiry=track["track_expiry"], cost=lvl.avg_cost, **dates)
        _add_to_batch(lvl, b, qty)
        return b


def assign_serials(*, level: StockLevel, serials, user) -> list[Serial]:
    """Write down the serial numbers of pieces that are already on the shelf. Nothing moves."""
    with transaction.atomic():
        lvl = StockLevel.objects.select_for_update().get(id=level.id)
        track = tracking(lvl.product_id)
        if not track["track_serial"]:
            raise DomainError(code="not_tracked")
        have = Serial.objects.filter(product_id=lvl.product_id, branch_id=lvl.branch_id, warehouse_id=lvl.warehouse_id, status=Serial.Status.IN_STOCK).count()
        if have + len(serials) > lvl.qty:
            raise DomainError(code="serials_too_many", details={"free": str(lvl.qty - have)})
        return _serials_in(lvl, track, Decimal(len(serials)), serials, new=False)
