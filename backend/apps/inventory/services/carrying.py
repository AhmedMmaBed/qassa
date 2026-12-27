"""What a place carries its goods at, when that is no longer simply their cost.

A write-down leaves the pieces in stock at what they can be sold for. Until they leave, the place holds `lost`: the write-down still
inside it, and `floor`: what one piece was written down to. A later cost cannot make such goods worth more, so it is a loss at once;
a later discount, or sending them back at their full price, first gives that loss back. Nothing here is stored: it is read from the
movements and the value changes, which explain every stock value."""
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from django.db.models import Sum

from apps.inventory.models import StockLevel, StockMove, StockValueChange
from apps.inventory.services import stock

ZERO = Decimal("0")
K = StockMove.Kind
DOWN = StockValueChange.Kind.WRITE_DOWN
AT = ("branch_id", "warehouse_id")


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
    out = defaultdict(Down)
    changes = StockValueChange.objects.filter(product_id=product_id)
    first = changes.filter(kind=DOWN).order_by("created_at", "id").first()
    came = _arrival(receipt, product_id)
    if first is None or came is None:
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
                if x.amount < 0 and not x.source and x.created_at > came.created_at and qty[at] > 0:
                    d.floor = value[at] / qty[at]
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
