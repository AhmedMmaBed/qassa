from decimal import Decimal

from django.db.models import Q, Sum

from apps.inventory.models import Product, StockLevel, Warehouse

ZERO = Decimal("0.000")


def low_stock(branch_ids) -> dict:
    """Products at or under their reorder level in these branches together (None: all), and how many of them ran out."""
    here = Q() if branch_ids is None else Q(branch__in=branch_ids)
    have = dict(StockLevel.objects.filter(here, Q(warehouse=None) | Q(warehouse__kind__in=Warehouse.GOOD)).values_list("product_id").annotate(s=Sum("qty")))
    wanted = Product.objects.filter(is_active=True, reorder_level__isnull=False).exclude(type__in=Product.NOT_STOCKED).values_list("id", "reorder_level")
    low = [have.get(pid, ZERO) for pid, lvl in wanted if have.get(pid, ZERO) <= lvl]
    return {"low": len(low), "out": sum(1 for q in low if q <= 0)}
