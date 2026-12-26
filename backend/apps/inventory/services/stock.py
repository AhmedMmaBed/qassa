"""Stock movements at weighted-average cost. All writes lock the branch/product level row.

A level keeps its value in fils next to its average cost. Every move changes it by exactly the amount that is posted, so the
stock account always equals the shelves. Rounding is settled by the next piece that leaves, and the last one takes all that is left."""
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Sum

from apps.core.errors import DomainError
from apps.core.money import money
from apps.inventory.models import StockLevel, StockMove

COST_Q = Decimal("0.000001")


def _level(branch_id, product_id) -> StockLevel:
    StockLevel.objects.get_or_create(branch_id=branch_id, product_id=product_id)
    return StockLevel.objects.select_for_update().get(branch_id=branch_id, product_id=product_id)


def _worth(lvl, value) -> None:
    lvl.value = value
    lvl.avg_cost = (value / lvl.qty).quantize(COST_Q, ROUND_HALF_UP)
    lvl.save(update_fields=["qty", "avg_cost", "value"])


def revalue(lvl, amount) -> None:
    """The pieces stay and their value changes (a supplier's bill that differs). The caller holds the lock and posts the entry."""
    _worth(lvl, lvl.value + amount)


def take_back(*, invoice, product_id, qty, unit_cost, source, user, reason="") -> StockMove:
    """Sold pieces back on the shelf at the cost they left with: several partial returns add up to exactly the cost of the sale."""
    from apps.pos.models import CreditNote
    mine = StockMove.objects.filter(product_id=product_id, branch_id=invoice.branch_id)
    sold = mine.filter(kind=StockMove.Kind.SALE, source_type="pos.invoice", source_id=str(invoice.id)).aggregate(q=Sum("qty"), v=Sum("value"))
    notes = [str(pk) for pk in CreditNote.objects.filter(invoice=invoice).values_list("pk", flat=True)]
    back = mine.filter(kind=StockMove.Kind.RETURN, source_type="pos.credit_note", source_id__in=notes).aggregate(q=Sum("qty"), v=Sum("value"))
    value = None
    if sold["q"]:
        value = max(money(sold["v"] * ((back["q"] or 0) + qty) / sold["q"]) - (back["v"] or 0), Decimal("0"))
    return receive(branch_id=invoice.branch_id, product_id=product_id, qty=qty, unit_cost=unit_cost, kind=StockMove.Kind.RETURN, source=source,
                   user=user, reason=reason, value=value)


def receive(*, branch_id, product_id, qty, unit_cost, kind=StockMove.Kind.RECEIPT, source=("", ""), user=None, reason="", value=None) -> StockMove:
    """Stock in at a cost; the average cost is re-weighted. value: the exact amount, when it is not qty × unit_cost rounded."""
    qty, unit_cost = Decimal(qty), Decimal(unit_cost)
    value = money(qty * unit_cost if value is None else value)
    if qty <= 0 or unit_cost < 0 or value < 0:
        raise DomainError(code="stock_qty_invalid")
    with transaction.atomic():
        lvl = _level(branch_id, product_id)
        lvl.qty += qty
        _worth(lvl, lvl.value + value)
        return StockMove.objects.create(branch_id=branch_id, product_id=product_id, kind=kind, qty=qty, unit_cost=unit_cost,
                                        value=value, source_type=source[0], source_id=str(source[1]),
                                        created_by=user, reason=reason)


def issue(*, branch_id, product_id, qty, kind=StockMove.Kind.SALE, source=("", ""), user=None, reason="") -> StockMove:
    """Stock out at the current average cost. Refuses to go below zero."""
    qty = Decimal(qty)
    if qty <= 0:
        raise DomainError(code="stock_qty_invalid")
    with transaction.atomic():
        lvl = _level(branch_id, product_id)
        if lvl.qty < qty:
            raise DomainError(code="stock_insufficient", message="Not enough stock",
                              details={"product": product_id, "available": str(lvl.qty)})
        lvl.qty -= qty
        # the shelf goes down to what is left at the average cost, and the move takes the difference: nothing is lost in rounding
        left = min(money(lvl.qty * lvl.avg_cost), lvl.value) if lvl.qty else Decimal("0")
        out, lvl.value = lvl.value - left, left
        lvl.save(update_fields=["qty", "value"])
        return StockMove.objects.create(branch_id=branch_id, product_id=product_id, kind=kind, qty=-qty, unit_cost=lvl.avg_cost,
                                        value=-out, source_type=source[0], source_id=str(source[1]),
                                        created_by=user, reason=reason)
