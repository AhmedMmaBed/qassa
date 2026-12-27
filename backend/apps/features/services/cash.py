"""How much of a sale may be paid in cash at a branch (docs/retail/reviews: Kuwait, decision 220 of 2026)."""
from decimal import Decimal

from django.db.models import Q

from apps.features.models import BranchProfile, CashRule
from apps.features.services.resolve import resolve

ZERO = Decimal("0.000")


def rules(branch, day=None, buying=False) -> list[CashRule]:
    """The rules this branch is under today: its activity's, its kind of place's, and for a salon the platform's single limit."""
    from apps.core.dates import business_date
    from apps.platform.models import PlatformSettings
    out, day = [], day or business_date()
    if not buying and branch.business_type != "retail" and (limit := PlatformSettings.get().cash_limit):
        out.append(CashRule(mode="whole", amount=limit, starts_on=day))
    act = resolve(branch.tenant_id, branch.id).activity
    site = BranchProfile.unscoped.filter(tenant_id=branch.tenant_id, branch_id=branch.id).values_list("site", flat=True).first() or ""
    target = Q(pk__in=[])
    if act:
        target |= Q(activity=act)
    if site:
        target |= Q(site=site)
    latest = {}
    for r in CashRule.objects.filter(target, is_active=True, starts_on__lte=day).order_by("starts_on", "id"):
        latest[(r.activity_id, r.site)] = r
    return out + [r for r in latest.values() if r.mode != "open" and (r.buying or not buying)]


def describe(branch) -> list[dict]:
    """For the tills, so that the cashier sees it before the payment is refused."""
    return [{"mode": r.mode, "amount": str(r.amount)} for r in rules(branch)]


def broken(found: list[CashRule], total, cash) -> tuple[str, dict] | None:
    """The error for a sale of `total` with `cash` paid in cash over its whole life, or None. The strictest rule speaks."""
    if any(r.mode == "none" for r in found):
        return "cash_not_accepted", {}
    whole = min((r.amount for r in found if r.mode == "whole"), default=None)
    if whole is not None and total > whole:
        return "cash_over_limit", {"limit": str(whole), "total": str(total)}
    part = min((r.amount for r in found if r.mode == "part"), default=None)
    if part is not None and cash > part:
        return "cash_part_over_limit", {"limit": str(part)}
    return None
