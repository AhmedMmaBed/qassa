"""Goods the law restricts (docs/retail/reviews): the customer's age, where they may be sold, and no offers on them."""
from dataclasses import dataclass

from apps.core.errors import DomainError
from apps.features.models import BranchProfile, GoodsRule
from apps.features.services.resolve import resolve


def rules(day=None) -> dict[str, GoodsRule]:
    """The latest started rule of each kind of goods."""
    from apps.core.dates import business_date
    return {r.goods: r for r in GoodsRule.objects.filter(is_active=True, starts_on__lte=day or business_date()).order_by("starts_on", "id")}


@dataclass
class Place:
    activity: str
    site: str

    @classmethod
    def of(cls, branch):
        act = resolve(branch.tenant_id, branch.id).activity
        site = BranchProfile.unscoped.filter(tenant_id=branch.tenant_id, branch_id=branch.id).values_list("site", flat=True).first() or ""
        return cls(act.code if act else "", site)

    def allows(self, r: GoodsRule) -> bool:
        if self.site in r.not_sites or (r.only_sites and self.site not in r.only_sites):
            return False
        return self.site == "coop" or self.activity not in r.not_activities     # a co-operative may run a grocery


def kinds_of(products) -> dict[int, set]:
    """What each product is, with what is inside a bundle and what its parent says."""
    from apps.inventory.models import BundleItem
    out = {p.id: {p.restricted, p.parent.restricted if p.parent_id else ""} - {""} for p in products}
    for pid, kind, parent in BundleItem.objects.filter(bundle_id__in=out).values_list("bundle_id", "component__restricted", "component__parent__restricted"):
        out[pid] |= {kind, parent} - {"", None}
    return out


def mark(planned, branch, day, offline=None):
    """Refuse a restricted product where it may not be sold or with a discount, and note the age to check on its line.
    A receipt made without internet has already been paid: it is kept and flagged."""
    lines = [p for p in planned if p.get("product")]
    found = rules(day) if lines else {}
    if not found:
        return
    kinds, place = kinds_of({p["product"].id: p["product"] for p in lines}.values()), None
    for p in lines:
        mine = [found[k] for k in kinds[p["product"].id] if k in found]
        if not mine:
            continue
        if offline is not None:
            if "restricted_offline" not in offline.flags:
                offline.flags.append("restricted_offline")
            continue
        place, name = place or Place.of(branch), {"product": p["name_ar"]}
        if not all(place.allows(r) for r in mine):
            raise DomainError(code="goods_not_here", details=name)
        p["min_age"] = max(r.min_age for r in mine)
        if any(r.no_offers for r in mine):
            p["no_offers"] = True
            if p["disc"] > 0 or (p.get("changed") and p["price"] < p["normal"]):
                raise DomainError(code="goods_no_discount", details=name)


def without_offers(products, day) -> set[int]:
    """Which of these products earn no points either."""
    barred = {k for k, r in rules(day).items() if r.no_offers}
    return {pid for pid, kinds in kinds_of(products).items() if kinds & barred} if barred else set()
