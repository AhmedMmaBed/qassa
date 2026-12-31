"""First in, first out: what each receipt still has in a place, and what it cost (docs/accounting/FIFO_COSTING_DESIGN.md).

Only services/stock.py calls this, with the level locked. The lock covers the level's layers; an older movement whose uses are read
to undo them is locked after the levels, in order of id. Layers decide cost only: batches and serials say which pieces moved."""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Q, Sum, Window

from apps.core.errors import DomainError
from apps.core.money import money
from apps.inventory.models import LayerUse, StockLayer, StockMove

COST_Q = Decimal("0.000001")
ZERO = Decimal("0")


@dataclass
class New:
    """Pieces coming in. root None: they are new, and the movement that brings them is their age."""
    qty: Decimal
    value: Decimal
    root_id: int | None = None
    written_down: Decimal = ZERO
    floor: Decimal | None = None
    restored_id: int | None = None


@dataclass
class Use:
    layer: StockLayer
    qty: Decimal
    value: Decimal
    written_down: Decimal


def unit(value, qty) -> Decimal:
    return (value / qty).quantize(COST_Q, ROUND_HALF_UP)


def add(lvl, move, rows: list[New]) -> None:
    for r in rows:
        StockLayer.objects.create(level=lvl, root_id=r.root_id or move.id, entered=move, restored_id=r.restored_id, came_qty=r.qty, came_value=r.value,
                                  came_written_down=r.written_down, qty=r.qty, value=r.value, unit_cost=unit(r.value, r.qty), written_down=r.written_down, floor=r.floor)
    verify(lvl)


def take(lvl, qty) -> list[Use]:
    """The oldest pieces of the place leave. What stays in a layer is worth qty × unit cost and the rest leaves, so nothing is lost in rounding.
    The same query proves that the layers add up to the level before anything leaves; what leaves is then taken from both."""
    rows = StockLayer.objects.filter(level=lvl, qty__gt=0).annotate(all_qty=Window(Sum("qty")), all_value=Window(Sum("value"))).order_by("root_id", "id")
    need, out, few = qty, [], 5
    found = list(rows[:few])
    if not found or (found[0].all_qty, found[0].all_value) != (lvl.qty, lvl.value):
        raise _differ(lvl)
    if len(found) == few and sum(x.qty for x in found) < need:
        found += rows[few:]
    for x in found:
        q = min(need, x.qty)
        left = x.qty - q
        value = min(money(left * x.unit_cost), x.value) if left else ZERO
        down = min(money(x.written_down * left / x.qty), x.written_down) if left else ZERO
        out.append(Use(x, q, x.value - value, x.written_down - down))
        x.qty, x.value, x.written_down = left, value, down
        StockLayer.objects.filter(pk=x.pk).update(qty=left, value=value, written_down=down)
        need -= q
        if need <= 0:
            return out
    raise _differ(lvl)


def record(move, uses: list[Use]) -> None:
    LayerUse.objects.bulk_create([LayerUse(tenant_id=move.tenant_id, move=move, layer=u.layer, qty=u.qty, value=u.value, written_down=u.written_down) for u in uses])


def moved(uses: list[Use]) -> list[New]:
    """The same pieces for another place: their age, value and write-down go with them."""
    return [New(u.qty, u.value, u.layer.root_id, u.written_down, u.layer.floor) for u in uses]


def undo(moves, qty) -> list[New]:
    """Pieces of older movements coming back, the last taken first. Parts are worked out on running totals, so together they are exactly what left.
    May give fewer pieces than asked for, when no more are out."""
    ids = list(StockMove.objects.select_for_update().filter(pk__in=moves.values("pk")).order_by("id").values_list("id", flat=True))
    uses = list(LayerUse.objects.filter(move_id__in=ids, qty__gt=0).select_related("layer").order_by("-id"))
    back = {u.id: [ZERO, ZERO, ZERO] for u in uses}
    for r in StockLayer.objects.filter(restored__in=uses).values("restored_id").annotate(q=Sum("came_qty"), v=Sum("came_value"), d=Sum("came_written_down")):
        back[r["restored_id"]] = [r["q"], r["v"], r["d"]]
    for r in LayerUse.objects.filter(undoes__in=uses).values("undoes_id").annotate(q=Sum("qty"), v=Sum("value"), d=Sum("written_down")):
        back[r["undoes_id"]] = [a - b for a, b in zip(back[r["undoes_id"]], (r["q"], r["v"], r["d"]))]
    out = []
    for u in uses:
        q0, v0, d0 = back[u.id]
        q = min(qty, u.qty - q0)
        if q > 0:
            out.append(New(q, money(u.value * (q0 + q) / u.qty) - v0, u.layer.root_id, money(u.written_down * (q0 + q) / u.qty) - d0, u.layer.floor, u.id))
            qty -= q
    return out


def verify(lvl) -> None:
    s = StockLayer.objects.filter(level=lvl, qty__gt=0).aggregate(q=Sum("qty"), v=Sum("value"))
    if (s["q"] or ZERO, s["v"] or ZERO) != (lvl.qty, lvl.value):
        raise _differ(lvl)


def _differ(lvl) -> DomainError:
    return DomainError(code="stock_layers_differ", details={"product": lvl.product_id})


def not_ready(entity) -> None:
    """Stock events whose first-in-first-out rules are not built yet are refused, never costed at the average."""
    if entity.stock_method == entity.StockMethod.FIFO:
        raise DomainError(code="fifo_not_ready")


def wrong(entity) -> dict:
    """For check_books: levels whose layers do not add up to them, and movements whose layers (in) or uses (out) do not add up to what was posted."""
    from apps.inventory.models import StockLevel
    levels = StockLevel.objects.filter(branch__legal_entity=entity, layered=True)
    sums = {r["level_id"]: (r["q"], r["v"]) for r in StockLayer.objects.filter(level__in=levels, qty__gt=0).values("level_id").annotate(q=Sum("qty"), v=Sum("value"))}
    out = levels.filter(branch__legal_entity=entity).values_list("id", "qty", "value")
    moves = (StockMove.objects.filter(branch__legal_entity=entity, qty__lt=0).annotate(q=Sum("layer_uses__qty", filter=Q(layer_uses__exchange__isnull=True)),
                                                                                   v=Sum("layer_uses__value", filter=Q(layer_uses__exchange__isnull=True))))
    came = StockMove.objects.filter(branch__legal_entity=entity, qty__gt=0).annotate(q=Sum("layers__came_qty"), v=Sum("layers__came_value"))
    return {"stock_layers": [pk for pk, q, v in out if sums.get(pk, (ZERO, ZERO)) != (q, v)][:20],
            "stock_layer_uses": [m.id for m in moves.iterator() if (m.q, m.v) != (-m.qty, -m.value)][:20],
            "stock_layers_in": [m.id for m in came.iterator() if (m.q, m.v) != (m.qty, m.value)][:20]}
