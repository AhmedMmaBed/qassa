"""Who may put a customer in a group. A group can carry prices, offers and credit, so joining one is not always ordinary customer work."""
from django.db.models import Q
from rest_framework.exceptions import PermissionDenied

PRICES, CREDIT = "catalog.price.change", "customers.credit"


def brings_prices(group) -> bool:
    from apps.inventory.models import PriceList
    from apps.loyalty.models import Promotion
    return group.wholesale or PriceList.objects.filter(customer_group=group).exists() or Promotion.objects.filter(Q(customer_groups__contains=[group.id])).exists()


def has_credit(group) -> bool:
    return group is not None and (group.credit_limit is not None or group.payment_days is not None)


def missing(membership, group) -> str | None:
    """The permission this member still needs to put somebody in the group; None when they may."""
    if group is None:
        return None
    if has_credit(group) and not membership.has_perm(CREDIT):
        return CREDIT
    if not membership.has_perm(PRICES) and brings_prices(group):
        return PRICES
    return None


def check(membership, group, leaving=None) -> None:
    """leaving: the group the customer is in now. Taking them out of one with a credit limit takes the limit away."""
    if has_credit(leaving) and not membership.has_perm(CREDIT):
        raise PermissionDenied(f"Missing permission: {CREDIT}")
    if perm := missing(membership, group):
        raise PermissionDenied(f"Missing permission: {perm}")
