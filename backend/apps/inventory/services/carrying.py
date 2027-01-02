"""What a place carries its goods at, when that is no longer simply their cost.

A write-down leaves the pieces in stock at what they can be sold for. Until they leave, the place holds `lost`: the write-down still
inside it, and `floor`: what one piece was written down to. A later cost cannot make such goods worth more, so it is a loss at once;
a later discount, or sending them back at their full price, first gives that loss back. Nothing here is stored: it is read from the
movements and the value changes, which explain every stock value. First in, first out, the layers hold it instead.

When prices recover, the loss is given back up to `lost` (purchasing.write_back): a write-down upwards, without a source, that sets the floor anew."""
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from django.db.models import Max, Q, Sum
from django.db.models.functions import Coalesce

from apps.inventory.models import StockLayer, StockLevel, StockMove, StockValueChange
from apps.inventory.services import stock

ZERO = Decimal("0")
K = StockMove.Kind
DOWN = StockValueChange.Kind.WRITE_DOWN
AT = ("branch_id", "warehouse_id")
ROUNDING = Decimal("0.010")          # many small sales, each rounded to the fils, may move a place this far


@dataclass
class Down:
    lost: Decimal = ZERO
    floor: Decimal | None = None      # None: these goods came after the write-down, it does not concern them

    @property
    def active(self) -> bool:
        return self.floor is not None and self.lost > 0


def _arrival(receipt, product_id):
    return StockMove.objects.filter(source_type="inventory.grn", source_id=str(receipt.id), product_id=product_id).order_by("id").first()


def written_down(receipt, product_id) -> dict:
    """(branch, warehouse) → Down, for the pieces of this receipt."""
    came = _arrival(receipt, product_id)
    return _replay(product_id, came.created_at) if came else defaultdict(Down)


def _replay(product_id, came=None) -> dict:
    """came: only the write-downs after that moment set a floor."""
    out = defaultdict(Down)
    changes = StockValueChange.objects.filter(product_id=product_id)
    first = changes.filter(kind=DOWN).order_by("created_at", "id").first()
    if first is None:
        return out
    moves = StockMove.objects.filter(product_id=product_id)
    qty, value, road = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO), {}
    for r in moves.filter(created_at__lt=first.created_at).order_by().values(*AT).annotate(q=Sum("qty"), v=Sum("value")):
        qty[r["branch_id"], r["warehouse_id"]], value[r["branch_id"], r["warehouse_id"]] = r["q"], r["v"]
    for r in changes.filter(created_at__lt=first.created_at).order_by().values(*AT).annotate(v=Sum("amount")):
        value[r["branch_id"], r["warehouse_id"]] += r["v"]
    rows = [*moves.filter(created_at__gte=first.created_at), *changes.filter(created_at__gte=first.created_at)]
    for x in sorted(rows, key=lambda x: (x.created_at, x.id)):
        at = (x.branch_id, x.warehouse_id)
        d = out[at]
        if isinstance(x, StockValueChange):
            value[at] += x.amount
            if x.kind == DOWN:
                d.lost = max(d.lost - x.amount, ZERO)
                if not x.source and qty[at] > 0 and (came is None or x.created_at > came):
                    d.floor = value[at] / qty[at] if stock.money(d.lost) else None         # all given back: at cost again
            continue
        doc = (x.source_type, x.source_id)
        if x.qty < 0 and x.kind != K.SUPPLIER and qty[at] > 0:       # pieces that go take their share along; a return to the supplier gave its own back
            part = d.lost * min(-x.qty / qty[at], Decimal(1))
            d.lost -= part
            if x.kind == K.TRANSFER:
                road[doc] = (part, d.floor)
        elif x.qty > 0 and x.kind == K.TRANSFER and doc in road:
            part, floor = road.pop(doc)
            d.lost += part
            d.floor = min((f for f in (d.floor, floor) if f is not None), default=None)
        qty[at] += x.qty
        value[at] += x.value
        if qty[at] <= 0:
            d.lost, d.floor = ZERO, None
    return out


def standing(levels) -> dict:
    """level id → Down, whatever the receipt: what is still written down in these places, and what a piece there was last written down (or back) to.
    Pieces a customer brought back keep the floor they left with, which a later write-down of the place has replaced: the other layers know it."""
    last = Coalesce(Max("floor", filter=Q(restored__isnull=True)), Max("floor"))
    out = {x["level_id"]: Down(x["lost"], x["to"]) for x in StockLayer.objects.filter(level__in=[x.id for x in levels if x.layered], qty__gt=0)
           .order_by().values("level_id").annotate(lost=Sum("written_down"), to=last)}
    replayed = {p: _replay(p) for p in {x.product_id for x in levels if not x.layered}}
    return out | {x.id: replayed[x.product_id][x.branch_id, x.warehouse_id] for x in levels if not x.layered}


def to_test_again(entity, branch_ids=None) -> list[tuple]:
    """For the closing: (level, Down, above) where goods are still written down, or are worth `above` more than they were written down to, because the
    cheaper ones left first, dearer ones came, or a customer brought some back. The program cannot know what they sell for: somebody looks again."""
    downs = StockValueChange.objects.filter(branch__legal_entity=entity, kind=DOWN)
    levels = StockLevel.objects.filter(branch__legal_entity=entity, qty__gt=0, product__in=downs.values("product_id")).exclude(warehouse__kind="transit")
    if branch_ids is not None:
        levels = levels.filter(branch_id__in=branch_ids)
    levels = list(levels.select_related("product", "branch", "warehouse").order_by("product__name_ar", "id"))
    found, out = standing(levels), []
    for x in levels:
        d = found.get(x.id) or Down()
        above = x.value - stock.money(x.qty * d.floor) if d.floor is not None else ZERO
        above = above if above > ROUNDING else ZERO
        if stock.money(d.lost) > 0 or above:
            out.append((x, d, above))
    return out


def change(lvl, v, down: Down, *, kind, user, source, reason="", free=ZERO) -> Decimal:
    """Add v to what the place is worth, except what the write-down takes. Returns the part that is a loss (+) or a loss given back (−).
    free: the part of a rise that belongs to goods beside the written-down ones, so the write-down does not take it."""
    loss = ZERO
    if down.active:
        loss = max(v - free, ZERO) if v > 0 else -min(-v, stock.money(down.lost))
        down.lost += loss
    if loss < 0:                      # first back to its cost, then down: never below nothing on the way
        stock.revalue(lvl, -loss, kind=DOWN, user=user, source=source, reason=reason)
    stock.revalue(lvl, v, kind=kind, user=user, source=source, reason=reason)
    if loss > 0:
        stock.revalue(lvl, -loss, kind=DOWN, user=user, source=source, reason=reason)
    return loss


def reach(receipt, product_id, place, upto) -> tuple[list, Decimal]:
    """Where the pieces that shared an average cost with this receipt are now: ([(level, pieces)], pieces sold or used since).
    place: where a return left from, by the movement `upto`."""
    came = _arrival(receipt, product_id)
    moves = list(StockMove.objects.filter(product_id=product_id, id__gt=came.id if came else 0, id__lt=upto.id).order_by("id"))
    start = {(receipt.branch_id, receipt.warehouse_id)}
    for _ in range(2):
        went, sold, road = {}, ZERO, set()
        for x in moves:
            at, doc = (x.branch_id, x.warehouse_id), (x.source_type, x.source_id)
            if x.kind == K.TRANSFER:
                if x.qty < 0 and (at in start or at in went):
                    road.add(doc)
                elif x.qty > 0 and doc in road and at not in start:
                    road.discard(doc)
                    went[at] = went.get(at, ZERO) + x.qty
                    continue
                if at in went and x.qty < 0:
                    went[at] = max(went[at] + x.qty, ZERO)
            elif at in start and x.kind not in (K.RECEIPT, K.SUPPLIER):
                sold -= x.qty
            elif at in went and x.kind == K.SUPPLIER:
                went[at] = max(went[at] + x.qty, ZERO)
        if place in start or place in went:
            break
        start.add(place)              # not a place this receipt was moved to: the return simply took the goods found there
    if place in went:
        went[place] = max(went[place] + upto.qty, ZERO)
    sold, out = max(sold, ZERO), []
    levels = StockLevel.objects.select_for_update(of=("self",)).filter(product_id=product_id, branch__legal_entity_id=receipt.branch.legal_entity_id).order_by("branch_id", "warehouse_id")
    for lvl in levels:
        at = (lvl.branch_id, lvl.warehouse_id)
        if at in start:
            n = lvl.qty
        elif at in went:
            n = min(lvl.qty, went[at])
            sold += went[at] - n
        else:
            continue
        if n > 0:
            out.append((lvl, n))
    return out, sold
