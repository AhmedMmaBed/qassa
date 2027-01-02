"""First in, first out: what each receipt still has in a place, and what it cost (docs/accounting/FIFO_COSTING_DESIGN.md).

Only services/stock.py calls this, with the level locked. The lock covers the level's layers; an older movement whose uses are read
to undo them is locked after the levels, in order of id. Layers decide cost only: batches and serials say which pieces moved."""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from django.db import connection
from django.db.models import F, Q, Sum, Window
from django.db.models.functions import RowNumber

from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.core.money import money, qty_text
from apps.inventory.models import LayerUse, Product, Serial, StockLayer, StockMove
from apps.tenancy.models import LegalEntity

COST_Q = Decimal("0.000001")
ZERO = Decimal("0")
FEW = 5          # layers read at first: a sale seldom needs more


@dataclass
class New:
    """Pieces coming in. root None: they are new, and the movement that brings them is their age."""
    qty: Decimal
    value: Decimal
    root_id: int | None = None
    written_down: Decimal = ZERO
    floor: Decimal | None = None
    restored_id: int | None = None
    serial_id: int | None = None


@dataclass
class Use:
    layer: StockLayer
    qty: Decimal
    value: Decimal
    written_down: Decimal
    saved: bool = True          # False: the layer itself is still to be written, by record()


@dataclass
class Swap:
    """An exchange: `gives` are the receipt's pieces that a shelf (gives.layer.level) or an older use held on paper; `gets` are the ones put there instead."""
    gives: Use
    gets: list[Use]
    held_by: LayerUse | None = None

    @property
    def change(self) -> Decimal:
        """What the holder is worth, or costs, more than before."""
        return sum(u.value for u in self.gets) - self.gives.value


def unit(value, qty) -> Decimal:
    return (value / qty).quantize(COST_Q, ROUND_HALF_UP)


def add(lvl, move, rows: list[New]) -> None:
    for r in rows:
        StockLayer.objects.create(level=lvl, root_id=r.root_id or move.id, entered=move, restored_id=r.restored_id, came_qty=r.qty, came_value=r.value,
                                  came_written_down=r.written_down, qty=r.qty, value=r.value, unit_cost=unit(r.value, r.qty), written_down=r.written_down, floor=r.floor,
                                  serial_id=r.serial_id)
    verify(lvl)


TAKE = """WITH took AS (SELECT * FROM unnest(%s::bigint[], %s::bigint[], %s::numeric[], %s::numeric[], %s::numeric[], %s::numeric[], %s::numeric[], %s::numeric[])
              AS t (move, layer, qty, value, down, left_qty, left_value, left_down)),
     shelf AS (UPDATE inventory_stocklayer s SET qty = left_qty, value = left_value, written_down = left_down FROM took WHERE s.id = took.layer AND s.tenant_id = %s)
INSERT INTO inventory_layeruse (tenant_id, move_id, layer_id, qty, value, written_down, created_at) SELECT %s, move, layer, qty, value, down, now() FROM took"""


class Held:
    """What the lines of one document take, read in one question and written in one at its end: each costs a long sale time. The caller locks the levels,
    may call read(), passes this to every issue() and calls write() after the last. Until then nothing but take() may read the layers; a second line of the
    same product first writes what the earlier ones took."""

    def __init__(self):
        self.rows, self.found = [], {}

    def read(self, **levels) -> None:
        """The oldest layers of every level (a filter on StockLevel), with the totals of each."""
        for x in _oldest(StockLayer.objects.filter(**{f"level__{k}": v for k, v in levels.items()}), partition_by="level_id").annotate(
                nth=Window(RowNumber(), partition_by="level_id", order_by=("root_id", "id"))).filter(nth__lte=FEW):
            self.found.setdefault(x.level_id, []).append(x)

    def covers(self, lvl) -> bool:
        return any(u.layer.level_id == lvl.id for _, u in self.rows)

    def write(self) -> None:
        if not self.rows:
            return
        columns = zip(*((m.pk, u.layer.pk, u.qty, u.value, u.written_down, u.layer.qty, u.layer.value, u.layer.written_down) for m, u in self.rows), strict=True)
        tenant = self.rows[0][0].tenant_id
        with connection.cursor() as c:
            c.execute(TAKE, [*map(list, columns), tenant, tenant])
        self.rows = []


def _oldest(rows, **window):
    return rows.filter(qty__gt=0).annotate(all_qty=Window(Sum("qty"), **window), all_value=Window(Sum("value"), **window)).order_by("root_id", "id")


def take(lvl, qty, only: Q | None = None, held: Held | None = None) -> list[Use]:
    """The oldest pieces of the place leave. What stays in a layer is worth qty × unit cost and the rest leaves, so nothing is lost in rounding.
    The same query proves that the layers add up to the level before anything leaves; what leaves is then taken from both.
    only: which of its layers may leave. Nothing is written before record(), which needs the movement."""
    if held is not None and held.covers(lvl):
        held.write()
    if only is not None:
        verify(lvl)
        return _from(lvl, StockLayer.objects.filter(only, level=lvl, qty__gt=0).order_by("root_id", "id"), qty, save=False)
    found = held.found.pop(lvl.id, None) if held is not None else None         # read once, for the first line of the product only
    if found is None:
        found = list(_oldest(StockLayer.objects.filter(level=lvl))[:FEW])
    if not found or (found[0].all_qty, found[0].all_value) != (lvl.qty, lvl.value):
        raise _differ(lvl)
    if len(found) == FEW and sum(x.qty for x in found) < qty:
        found += _oldest(StockLayer.objects.filter(level=lvl))[FEW:]
    return _from(lvl, found, qty, save=False)


def _from(lvl, rows, qty, save=True) -> list[Use]:
    need, out = qty, []
    for x in rows:
        q = min(need, x.qty)
        left = x.qty - q
        value = min(money(left * x.unit_cost), x.value) if left else ZERO
        down = min(money(x.written_down * left / x.qty), x.written_down) if left else ZERO
        out.append(Use(x, q, x.value - value, x.written_down - down, save))
        x.qty, x.value, x.written_down = left, value, down
        if save:
            StockLayer.objects.filter(pk=x.pk).update(qty=left, value=value, written_down=down)
        need -= q
        if need <= 0:
            return out
    raise _differ(lvl)


def record(move, uses: list[Use], held: Held | None = None) -> None:
    """What a movement took. What take() found is written with its layers in one statement."""
    if uses and not uses[0].saved:
        now = Held() if held is None else held
        now.rows += [(move, u) for u in uses]
        if held is None:
            now.write()
        return
    LayerUse.objects.bulk_create([LayerUse(tenant_id=move.tenant_id, move=move, layer=u.layer, qty=u.qty, value=u.value, written_down=u.written_down) for u in uses])


def moved(uses: list[Use]) -> list[New]:
    """The same pieces for another place: their age, value and write-down go with them."""
    return [New(u.qty, u.value, u.layer.root_id, u.written_down, u.layer.floor, serial_id=u.layer.serial_id) for u in uses]


def undo(moves, qty) -> list[New]:
    """Pieces of older movements coming back, the last taken first. Parts are worked out on running totals, so together they are exactly what left.
    May give fewer pieces than asked for, when no more are out."""
    ids = list(StockMove.objects.select_for_update().filter(pk__in=moves.values("pk")).order_by("id").values_list("id", flat=True))
    uses = list(LayerUse.objects.filter(move_id__in=ids, qty__gt=0).select_related("layer").order_by("-id"))
    back, out = _given_back(uses), []
    for u in uses:
        if x := _part(u, back[u.id], qty):
            out.append(New(x.qty, x.value, u.layer.root_id, x.written_down, u.layer.floor, u.id))
            qty -= x.qty
    return out


def _part(u: LayerUse, back, qty) -> Use | None:
    """Up to qty more pieces of a use, given what already came back of it."""
    q0, v0, d0 = back
    q = min(qty, u.qty - q0)
    return Use(u.layer, q, money(u.value * (q0 + q) / u.qty) - v0, money(u.written_down * (q0 + q) / u.qty) - d0) if q > 0 else None


def _given_back(uses) -> dict:
    """use id → [qty, value, written_down] that came back from a customer, or went out of it in an exchange."""
    back = {u.id: [ZERO, ZERO, ZERO] for u in uses}
    for r in StockLayer.objects.filter(restored__in=uses).values("restored_id").annotate(q=Sum("came_qty"), v=Sum("came_value"), d=Sum("came_written_down")):
        back[r["restored_id"]] = [r["q"], r["v"], r["d"]]
    for r in LayerUse.objects.filter(undoes__in=uses).values("undoes_id").annotate(q=Sum("qty"), v=Sum("value"), d=Sum("written_down")):
        back[r["undoes_id"]] = [a - b for a, b in zip(back[r["undoes_id"]], (r["q"], r["v"], r["d"]))]
    return back


def root(line) -> int:
    """The movement that brought a receipt line in. Without it nobody knows which pieces are its own, so nothing is guessed."""
    if line.move_id is None:
        raise DomainError(code="stock_layers_differ", details={"product": line.product_id})
    return line.move_id


# ---------- back to the supplier ----------
def recall(lvl, root_id, qty) -> tuple[list[Use], list[Swap]]:
    """Pieces of one receipt leave this place for good. When others hold some of them on paper, FIFO's guess was wrong and they exchange: first the
    other shelves of the legal entity, then the latest sale that still holds some, then the latest damage, shortage or consumption.
    The caller has locked the product's levels in the whole entity, and writes the result with settle()."""
    verify(lvl)
    own = StockLayer.objects.filter(root_id=root_id, qty__gt=0)
    here = own.filter(level=lvl).aggregate(q=Sum("qty"))["q"] or ZERO
    uses = _from(lvl, own.filter(level=lvl).order_by("id"), min(here, qty)) if here else []
    need, swaps, rest = qty - min(here, qty), [], StockLayer.objects.filter(level=lvl, qty__gt=0).order_by("root_id", "id")
    for x in own.exclude(level=lvl).filter(level__branch__legal_entity_id=lvl.branch.legal_entity_id).select_related("level").order_by("level_id", "id") if need else ():
        k = min(need, x.qty)
        swaps.append(Swap(_from(lvl, [x], k)[0], _from(lvl, rest.all(), k)))
        need -= k
        if not need:
            break
    if need:
        for u, back in _holders(lvl, root_id):
            got = _part(u, back, need)
            if got:
                swaps.append(Swap(got, _from(lvl, rest.all(), got.qty), u))
                need -= got.qty
                if not need:
                    break
    if need:
        raise DomainError(code="return_pieces_not_found", details={"product": lvl.product_id})
    return [*uses, *(s.gives for s in swaps)], swaps


def _holders(lvl, root_id):
    """Uses that took pieces of the receipt and may still hold them, the latest movement first, sales before the rest. Each movement is locked before
    it is read: a customer's return of the same sale waits, or is seen."""
    K = StockMove.Kind
    took = StockMove.objects.filter(layer_uses__layer__root_id=root_id, layer_uses__qty__gt=0, qty__lt=0, branch__legal_entity_id=lvl.branch.legal_entity_id).exclude(
        kind__in=(K.TRANSFER, K.SUPPLIER)).distinct()
    for ids in (took.filter(kind=K.SALE), took.exclude(kind=K.SALE)):
        for pk in list(ids.order_by("-id").values_list("id", flat=True)):
            StockMove.objects.select_for_update().get(pk=pk)
            uses = list(LayerUse.objects.filter(move_id=pk, qty__gt=0, layer__root_id=root_id).select_related("layer", "move").order_by("-id"))
            back = _given_back(uses)
            yield from ((u, back[u.id]) for u in uses)


def settle(move, swaps: list[Swap]) -> None:
    """The exchanges of recall(), on record under the supplier return's movement."""
    for s in swaps:
        g, u = s.gives, s.held_by
        if u is None:
            for x in s.gets:
                StockLayer.objects.create(level=g.layer.level, root_id=x.layer.root_id, entered=move, stands_for_id=g.layer.stands_for_id or g.layer.id, came_qty=x.qty,
                                          came_value=x.value, came_written_down=x.written_down, qty=x.qty, value=x.value, unit_cost=unit(x.value, x.qty),
                                          written_down=x.written_down, floor=x.layer.floor)
                LayerUse.objects.create(move=move, layer=x.layer, qty=x.qty, value=x.value, written_down=x.written_down, exchange=move)
        else:
            LayerUse.objects.create(move=u.move, layer=u.layer, qty=-g.qty, value=-g.value, written_down=-g.written_down, exchange=move, undoes=u)
            for x in s.gets:
                LayerUse.objects.create(move=u.move, layer=x.layer, qty=x.qty, value=x.value, written_down=x.written_down, exchange=move)


# ---------- changes of value ----------
def spread(line, amount, kept) -> list[tuple[StockLayer, Decimal]]:
    """A late cost or discount of one receipt line, to its own pieces still in stock, wherever they are. kept: its pieces not sent back.
    What is not given out here belongs to the pieces already sold."""
    out, done, given = [], ZERO, ZERO
    for x in StockLayer.objects.filter(root_id=root(line), qty__gt=0).select_related("level").order_by("level_id", "id"):
        v = money(amount * (done + x.qty) / kept) - money(amount * done / kept)       # running totals: the parts never add up to more than the whole
        done += x.qty
        v = max(v, -x.value - x.written_down)
        if v:
            out.append((x, v))
            given += v
    if done > kept or not min(amount, ZERO) <= given <= max(amount, ZERO):
        raise DomainError(code="stock_layers_differ", details={"product": line.product_id})
    return out


def change(x: StockLayer, v) -> Decimal:
    """Add v to what a layer is worth, except what a write-down takes. Returns the part that is a loss (+) or a loss given back (−)."""
    loss = ZERO
    if x.floor is not None and v > 0:            # together, the written-down goods of the place are not worth more than they were written down to
        near = StockLayer.objects.filter(pk=x.pk) if x.serial_id else StockLayer.objects.filter(level_id=x.level_id, qty__gt=0, floor__isnull=False)
        low = [(y.value, y.qty * y.floor) for y in near]
        loss = min(max(sum(a for a, _ in low) + v - money(sum(b for _, b in low)), ZERO), v)
    elif v < 0:
        loss = -min(-v, x.written_down)
    _set(x, x.value + v - loss, x.written_down + loss, x.floor)
    return loss


def write_down(lvl, unit_value, loss, piece=None) -> None:
    """Share a loss between the layers that cost more than unit_value, in proportion to the excess. Every layer of the place gets the floor.
    piece: the layer of the one piece that is written down, for goods at actual cost."""
    rows = [piece] if piece else list(StockLayer.objects.filter(level=lvl, qty__gt=0).order_by("root_id", "id"))
    over = [max(x.value - money(x.qty * unit_value), ZERO) for x in rows]
    total, seen, done = sum(over), ZERO, ZERO
    if not total:                                # nothing but rounding is above it
        raise DomainError(code="write_down_not_lower")
    for x, e in zip(rows, over):
        seen += e
        part = money(loss * seen / total) - done
        done += part
        _set(x, x.value - part, x.written_down + part, unit_value)


def write_back(lvl, unit_value, gain, piece=None) -> None:
    """Give a loss back to the layers it is still in, in proportion to it: none gets more than it lost. Every layer of the place gets the new floor."""
    rows = [piece] if piece else list(StockLayer.objects.filter(level=lvl, qty__gt=0).order_by("root_id", "id"))
    total, seen, done = sum(x.written_down for x in rows), ZERO, ZERO
    for x in rows:
        seen += x.written_down
        part = money(gain * seen / total) - done
        done += part
        _set(x, x.value + part, x.written_down - part, unit_value)


def _set(x, value, down, floor) -> None:
    x.value, x.written_down, x.floor, x.unit_cost = value, down, floor, unit(value, x.qty)
    x.save(update_fields=["value", "written_down", "floor", "unit_cost"])


def verify(lvl) -> None:
    s = StockLayer.objects.filter(level=lvl, qty__gt=0).aggregate(q=Sum("qty"), v=Sum("value"))
    if (s["q"] or ZERO, s["v"] or ZERO) != (lvl.qty, lvl.value):
        raise _differ(lvl)


def _differ(lvl) -> DomainError:
    return DomainError(code="stock_layers_differ", details={"product": lvl.product_id})


def shown(level_ids, most=20) -> dict:
    """level → its layers for a person to read, the next to be sold first: [{on, qty, unit_cost, value}]."""
    out = {pk: [] for pk in level_ids}
    rows = StockLayer.objects.filter(level_id__in=level_ids, qty__gt=0).annotate(nth=Window(RowNumber(), partition_by="level_id", order_by=("root_id", "id")))
    for x in rows.filter(nth__lte=most).select_related("root").order_by("level_id", "root_id", "id") if level_ids else ():
        out[x.level_id].append({"on": business_date(x.root.created_at).isoformat(), "qty": qty_text(x.qty), "unit_cost": str(unit(x.value, x.qty)), "value": str(x.value)})
    return out


def costing() -> str:
    """How this tenant's companies cost their goods: average, fifo or mixed."""
    found = set(LegalEntity.objects.values_list("stock_method", flat=True).distinct())
    if Product.objects.filter(actual_cost=True).exists():
        return "mixed"
    return found.pop() if len(found) == 1 else "mixed" if found else LegalEntity.StockMethod.AVERAGE.value


def used(entity, product=None) -> bool:
    """Are this product's goods costed by layers? Without a product: are all goods of this company."""
    return entity.stock_method == entity.StockMethod.FIFO or (product is not None and product.actual_cost)


# ---------- actual cost: one layer, one piece ----------
def each(pieces: list, value) -> list[New]:
    """Pieces bought together for one amount: the parts are worked out on running totals, so they add up to it."""
    n = len(pieces)
    return [New(Decimal("1"), money(value * (i + 1) / n) - money(value * i / n), serial_id=s.id) for i, s in enumerate(pieces)]


def last_use(serial) -> LayerUse | None:
    """How a piece left the last time, if it is not back."""
    x = StockLayer.objects.filter(serial=serial).order_by("-id").first()
    return None if x is None or x.qty else x.uses.select_related("layer", "move__branch").order_by("-id").first()


def came_from(u: LayerUse) -> tuple[New, Decimal, Decimal]:
    """The same piece again: its age, what it left at, its write-down and the costs that came after it had left, which meet the write-down as they would have
    on the shelf (change()). Returns (the layer, those costs, the part of them that is a loss (+) or a loss given back (−))."""
    v, loss, floor = later(u), ZERO, u.layer.floor
    if v < 0:
        loss = -min(-v, u.written_down)
    elif floor is not None:
        loss = min(max(u.value + v - floor, ZERO), v)
    return New(Decimal("1"), u.value + v - loss, u.layer.root_id, u.written_down + loss, floor, u.id, u.layer.serial_id), v, loss


def later(u: LayerUse) -> Decimal:
    """Costs and discounts that came after the piece had left; never more off than it cost."""
    return max(u.layer.late, -u.value - u.written_down)


def spread_pieces(line, amount, *, whole) -> list[tuple[StockLayer, Decimal]]:
    """spread() for goods at actual cost: equal parts, for the pieces of a line cost the same. whole: also to those sent back to the supplier (freight was
    paid for them too), and their part is a cost whichever came first. A piece that has left remembers its part: it comes back with it."""
    mine = list(StockLayer.objects.filter(root_id=root(line), serial__isnull=False).order_by("serial_id", "-id").distinct("serial_id").select_related("level"))
    gone = set(LayerUse.objects.filter(layer__in=[x for x in mine if not x.qty], move__kind=StockMove.Kind.SUPPLIER).values_list("layer_id", flat=True))
    share = mine if whole else [x for x in mine if x.id not in gone]
    if len(mine) != line.qty or not share:
        raise DomainError(code="stock_layers_differ", details={"product": line.product_id})
    out = []
    for i, x in enumerate(share):
        v = money(amount * (i + 1) / len(share)) - money(amount * i / len(share))
        if x.qty:
            if v := max(v, -x.value - x.written_down):
                out.append((x, v))
        elif x.id not in gone:
            StockLayer.objects.filter(pk=x.pk).update(late=F("late") + v)
    return out


def wrong(entity) -> dict:
    """For check_books: levels whose layers do not add up to them, movements whose layers (in) or uses (out) do not add up to what was posted, and receipt
    lines with more pieces in stock than they can still have. For goods at actual cost also pieces in stock without their own layer, or the other way round."""
    from apps.inventory.models import GoodsReceiptLine, StockLevel
    levels = StockLevel.objects.filter(branch__legal_entity=entity, layered=True)
    sums = {r["level_id"]: (r["q"], r["v"]) for r in StockLayer.objects.filter(level__in=levels, qty__gt=0).values("level_id").annotate(q=Sum("qty"), v=Sum("value"))}
    out = levels.filter(branch__legal_entity=entity).values_list("id", "qty", "value")
    mine = Q(branch__legal_entity=entity) if used(entity) else Q(branch__legal_entity=entity, product__actual_cost=True)
    moves = (StockMove.objects.filter(mine, qty__lt=0).annotate(q=Sum("layer_uses__qty", filter=Q(layer_uses__exchange__isnull=True)),
                                                                                   v=Sum("layer_uses__value", filter=Q(layer_uses__exchange__isnull=True))))
    came = StockMove.objects.filter(mine, qty__gt=0).annotate(q=Sum("layers__came_qty"), v=Sum("layers__came_value"))
    lines = {ln.move_id: ln for ln in GoodsReceiptLine.objects.filter(receipt__branch__legal_entity=entity, move__isnull=False).annotate(back=Sum("returns__qty"))}
    left = StockLayer.objects.filter(root_id__in=list(lines), qty__gt=0).values_list("root_id").annotate(q=Sum("qty"))
    here = Serial.objects.filter(branch__legal_entity=entity, product__actual_cost=True, status=Serial.Status.IN_STOCK).values_list("id", "branch_id", "warehouse_id")
    held = (StockLayer.objects.filter(level__branch__legal_entity=entity, level__product__actual_cost=True, qty__gt=0)
            .values_list("serial_id", "level__branch_id", "level__warehouse_id"))
    return {"stock_pieces": sorted({pk or 0 for pk, *_ in set(here) ^ set(held)})[:20],
            "stock_layers_too_many": [lines[pk].id for pk, q in left if q > lines[pk].qty - (lines[pk].back or ZERO)][:20],
            "stock_layers": [pk for pk, q, v in out if sums.get(pk, (ZERO, ZERO)) != (q, v)][:20],
            "stock_layer_uses": [m.id for m in moves.iterator() if (m.q, m.v) != (-m.qty, -m.value)][:20],
            "stock_layers_in": [m.id for m in came.iterator() if (m.q, m.v) != (m.qty, m.value)][:20]}
