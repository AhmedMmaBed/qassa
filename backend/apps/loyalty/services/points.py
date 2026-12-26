"""Loyalty points ledger. Points are a marketing discount when redeemed (§6.3 option a); no accounting entry."""
import math
from decimal import Decimal

from django.db.models import Sum

from apps.core.errors import DomainError
from apps.core.money import money
from apps.loyalty.models import LoyaltySettings, PointsEntry


def settings_for():
    return LoyaltySettings.objects.first()


def balance(customer) -> int:
    return PointsEntry.objects.filter(customer=customer).aggregate(s=Sum("points"))["s"] or 0


def record(customer, points: int, kind: str, invoice=None, note=""):
    if points:
        PointsEntry.objects.create(customer=customer, points=points, kind=kind, invoice=invoice, note=note)


def redemption(customer, wanted: int, payable: Decimal) -> tuple[int, Decimal]:
    """Validate a redemption and return (points, discount). Never discounts more than what is payable."""
    cfg = settings_for()
    if cfg is None or not cfg.enabled:
        raise DomainError(code="loyalty_disabled")
    if wanted < cfg.min_redeem:
        raise DomainError(code="points_below_minimum", details={"min": cfg.min_redeem})
    have = balance(customer)
    if wanted > have:
        raise DomainError(code="points_insufficient", details={"balance": have})
    max_points = math.floor(payable / cfg.point_value)
    points = min(wanted, max_points)
    return points, money(points * cfg.point_value)


def lifetime(customer) -> int:
    """Points ever earned (purchases and gifts, net of returns) — what the tier is based on; redemptions don't lower it."""
    return PointsEntry.objects.filter(customer_id__in=customer.all_ids, kind__in=["earn", "reverse", "gift"]).aggregate(s=Sum("points"))["s"] or 0


def tier_for(cfg, earned: int):
    tiers = sorted(cfg.tiers or [], key=lambda t: t["min"]) if cfg else []
    current = None
    for t in tiers:
        if earned >= t["min"]:
            current = t
    return current


def earn(customer, invoice):
    """Earn on what the customer actually paid for (tips and package sessions excluded), once per invoice.
    The tier reached before this invoice multiplies it; a customer's first earning invoice also brings the welcome gift."""
    cfg = settings_for()
    if cfg is None or not cfg.enabled or PointsEntry.objects.filter(invoice=invoice, kind="earn").exists():
        return
    first = not PointsEntry.objects.filter(customer_id__in=customer.all_ids, kind="earn").exists()
    tier = tier_for(cfg, lifetime(customer))
    mul = Decimal(str(tier["mul"])) if tier else Decimal(1)
    worth = _worth(invoice)
    if invoice.total:                      # what came back before the rest was paid was never paid for
        worth = worth * kept(invoice) / invoice.total
    if worth <= 0 or worth < cfg.earn_min_total:
        return
    points = math.floor(worth * cfg.points_per_kd * mul)
    record(customer, points, "earn", invoice=invoice)
    if first and cfg.welcome_points and not PointsEntry.objects.filter(customer=customer, kind="gift", note="welcome").exists():
        record(customer, cfg.welcome_points, "gift", note="welcome")
    if first:
        _referral(customer, invoice, cfg)


def kept(invoice, at=None) -> Decimal:
    """The invoice less what had been returned from it (by `at`)."""
    back = invoice.credit_notes.all() if at is None else invoice.credit_notes.filter(issued_at__lt=at)
    return max(invoice.total - (back.aggregate(s=Sum("total"))["s"] or Decimal("0")), Decimal("0"))


def may_earn(invoice) -> Decimal:
    """The share of the invoice (0 to 1) that is not goods the law keeps out of rewards."""
    from apps.features.services import goods
    lines = [ln for ln in invoice.lines.select_related("product__parent") if ln.product_id]
    barred = goods.without_offers([ln.product for ln in lines], invoice.business_date) if lines else set()
    if not barred or not invoice.total:
        return Decimal(1)
    return max(1 - sum((ln.line_total for ln in lines if ln.product_id in barred), Decimal("0")) / invoice.total, Decimal("0"))


def _worth(invoice) -> Decimal:
    """What the invoice earns on: its total, less gift cards (their goods earn when they are bought), with the multipliers of the shop's rules."""
    from apps.inventory.models import ProductCategory
    from apps.loyalty.models import EarnRule
    from apps.features.services import goods
    lines = list(invoice.lines.select_related("product__parent"))
    barred = goods.without_offers([ln.product for ln in lines if ln.product_id], invoice.business_date)
    rules = list(EarnRule.objects.all()) if any(ln.product_id for ln in lines) else []
    if not rules and not barred and all(ln.kind != "giftcard" for ln in lines):
        return invoice.total
    parents = dict(ProductCategory.objects.values_list("id", "parent_id")) if rules else {}
    by = {(k, getattr(r, f"{k}_id")): r.multiplier for r in rules for k in ("product", "category", "brand") if getattr(r, f"{k}_id")}

    def times(p):
        for key in (("product", p.id), ("product", p.parent_id)):
            if key in by:
                return by[key]
        c, seen = p.category_id, set()
        while c and c not in seen:
            if ("category", c) in by:
                return by["category", c]
            seen.add(c)
            c = parents.get(c)
        return by.get(("brand", p.brand_id), Decimal(1))
    return sum((ln.line_total * (times(ln.product) if ln.product_id else 1) for ln in lines if ln.kind != "giftcard" and ln.product_id not in barred), Decimal("0"))


def _referral(customer, invoice, cfg):
    """Someone brought this customer: both get the gift, once. Tied to the invoice, so returning all of it takes both back."""
    if not cfg.referral_points or not customer.referred_by_id:
        return
    by = customer.referred_by.current
    note = f"referral:{customer.id}"
    if by.id == customer.id or not by.is_active or PointsEntry.objects.filter(kind="gift", note=note).exists():
        return
    for who in (customer, by):
        record(who, cfg.referral_points, "gift", invoice=invoice, note=note)


def birthday_gifts(today) -> int:
    """Daily, per salon: birthday points for each person on the account (the guardian or a child) born on this day, once a year,
    credited to the account's wallet. Feb 29 birthdays get it on Feb 28 off leap years."""
    import calendar
    from apps.customers.models import Beneficiary
    cfg = settings_for()
    if cfg is None or not cfg.enabled or not cfg.birthday_points:
        return 0
    days = [today.day]
    if today.month == 2 and today.day == 28 and not calendar.isleap(today.year):
        days.append(29)
    n = 0
    for b in Beneficiary.objects.filter(is_active=True, customer__is_active=True, birth_date__month=today.month,
                                        birth_date__day__in=days).select_related("customer"):
        note = f"birthday:{today.year}:{b.id}"
        if not PointsEntry.objects.filter(customer=b.customer, kind="gift", note=note).exists():
            record(b.customer, cfg.birthday_points, "gift", note=note)
            n += 1
    return n


def expire_inactive(today) -> int:
    """Daily, per salon: a positive balance lapses when the customer has had no points activity for expiry_months."""
    import calendar
    from django.db.models import Max
    cfg = settings_for()
    if cfg is None or not cfg.enabled or not cfg.expiry_months:
        return 0
    m = today.year * 12 + today.month - 1 - cfg.expiry_months
    y, mo = divmod(m, 12)
    cutoff = today.replace(year=y, month=mo + 1, day=min(today.day, calendar.monthrange(y, mo + 1)[1]))
    n = 0
    rows = PointsEntry.objects.values("customer_id").annotate(bal=Sum("points"), last=Max("created_at")).filter(bal__gt=0, last__date__lt=cutoff)
    for r in rows:
        PointsEntry.objects.create(customer_id=r["customer_id"], points=-r["bal"], kind="expire", note=f"inactive since {r['last']:%Y-%m-%d}")
        n += 1
    return n


def reverse_for_return(invoice, credit_note, credited=None):
    """`credited`: everything returned from the invoice so far, this credit note included."""
    from apps.features.services import resolve
    holder, whole = invoice.customer.current, credited is not None and credited >= invoice.total
    entry = PointsEntry.objects.filter(invoice=invoice, kind="earn").first()
    base = kept(invoice, entry.created_at) if entry else 0
    if base:
        # the share of everything returned since, less what was already taken back: many small returns do not each round up
        already = -(PointsEntry.objects.filter(invoice=invoice, kind="reverse").aggregate(s=Sum("points"))["s"] or 0)
        take = min(math.ceil(entry.points * (base - kept(invoice)) / base), entry.points) - already
        if take > 0:
            record(holder, -take, "reverse", invoice=invoice, note=credit_note.number)
    if whole:
        for g in PointsEntry.objects.filter(invoice=invoice, kind="gift").select_related("customer"):
            record(g.customer.current, -g.points, "reverse", invoice=invoice, note=credit_note.number)
    # points that paid for goods now returned come back too, in the same share (companies on the advanced offers)
    if invoice.points_redeemed and invoice.total and credited is not None and resolve.has(invoice.tenant_id, "promotions"):
        back = PointsEntry.objects.filter(invoice=invoice, kind="restore").aggregate(s=Sum("points"))["s"] or 0
        due = invoice.points_redeemed if whole else math.floor(invoice.points_redeemed * credited / invoice.total)
        record(holder, due - back, "restore", invoice=invoice, note=credit_note.number)
