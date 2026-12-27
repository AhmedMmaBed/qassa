"""Packages (prepaid sessions), loyalty points and coupons.

Packages: the money is a liability when sold and becomes revenue session by session at the value fixed at sale
(architecture §6.2 ex. 5). Points: a marketing discount at redemption (§6.3 option a, pending the accountant)."""
import secrets as _secrets

from django.db import models
from django.db.models import Q

from apps.tenancy.scoping import TenantScopedModel

MONEY = dict(max_digits=18, decimal_places=3)


class PackagePlan(TenantScopedModel):
    name_ar = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120, blank=True)
    service = models.ForeignKey("catalog.Service", on_delete=models.PROTECT, related_name="+")
    sessions = models.PositiveSmallIntegerField()
    price = models.DecimalField(**MONEY)
    validity_days = models.PositiveSmallIntegerField(default=180)
    is_active = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_pkgplan_tenant_id"),
                       models.CheckConstraint(condition=Q(sessions__gte=2) & Q(price__gt=0), name="pkgplan_valid")]


class CustomerPackage(TenantScopedModel):
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="+")
    plan = models.ForeignKey(PackagePlan, on_delete=models.PROTECT, related_name="+")
    service = models.ForeignKey("catalog.Service", on_delete=models.PROTECT, related_name="+")
    sold_on_line = models.OneToOneField("pos.InvoiceLine", on_delete=models.PROTECT, related_name="sold_package")
    sessions_total = models.PositiveSmallIntegerField()
    sessions_left = models.PositiveSmallIntegerField()
    session_value = models.DecimalField(**MONEY)  # fixed at sale; later price changes never change it
    expires_on = models.DateField()
    voided = models.BooleanField(default=False)   # returned before any use
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_custpkg_tenant_id"),
                       models.CheckConstraint(condition=Q(sessions_left__lte=models.F("sessions_total")), name="custpkg_left_le_total")]


class LoyaltySettings(TenantScopedModel):
    enabled = models.BooleanField(default=False)
    rewards_enabled = models.BooleanField(default=False)   # Phase-1 feature flag for the new Rewards module
    points_per_kd = models.PositiveSmallIntegerField(default=1)      # earned per 1.000 KD paid
    point_value = models.DecimalField(**MONEY, default="0.010")      # KD discount per point redeemed
    min_redeem = models.PositiveIntegerField(default=100)
    # tiers by lifetime earned points: [{"name_ar","name_en","min","mul"}], sorted by min; first must start at 0
    tiers = models.JSONField(default=list, blank=True)
    welcome_points = models.PositiveIntegerField(default=0)    # once, on the customer's first paid invoice
    birthday_points = models.PositiveIntegerField(default=0)   # once a year, on the birthday (daily job)
    expiry_months = models.PositiveSmallIntegerField(default=0)  # balance lapses after N months with no activity; 0 = never
    earn_min_total = models.DecimalField(**MONEY, default=0)     # a smaller invoice earns nothing
    referral_points = models.PositiveIntegerField(default=0)     # to both, when someone a customer brought pays a first invoice

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant"], name="one_loyalty_settings_per_tenant")]


class PointsEntry(TenantScopedModel):
    class Kind(models.TextChoices):
        EARN = "earn"
        REDEEM = "redeem"
        REVERSE = "reverse"   # earned points taken back after a return
        ADJUST = "adjust"
        GIFT = "gift"       # welcome / birthday
        EXPIRE = "expire"   # balance lapsed after inactivity
        RESTORE = "restore"  # points spent on an invoice that was returned

    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    points = models.IntegerField()
    invoice = models.ForeignKey("pos.Invoice", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        indexes = [models.Index(fields=["tenant", "customer"])]


class Coupon(TenantScopedModel):
    class Kind(models.TextChoices):
        PERCENT = "percent"
        AMOUNT = "amount"
        PROMO = "promo"     # opens a promotion; `value` is not used

    code = models.CharField(max_length=30)
    kind = models.CharField(max_length=8, choices=Kind.choices)
    value = models.DecimalField(**MONEY)
    min_total = models.DecimalField(**MONEY, default=0)
    valid_from = models.DateField()
    valid_to = models.DateField()
    max_uses = models.PositiveIntegerField(null=True, blank=True)
    used_count = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    promotion = models.ForeignKey("loyalty.Promotion", on_delete=models.PROTECT, null=True, blank=True, related_name="coupons")
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, null=True, blank=True, related_name="+")   # only this customer may use it
    per_customer = models.PositiveSmallIntegerField(null=True, blank=True)     # uses per customer

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["tenant", "code"], name="uniq_coupon_code"),
            models.CheckConstraint(condition=Q(kind="promo") | (Q(value__gt=0) & (~Q(kind="percent") | Q(value__lte=100))), name="coupon_value_valid"),
            models.CheckConstraint(condition=Q(max_uses__isnull=True) | Q(used_count__lte=models.F("max_uses")), name="coupon_uses_within_max"),
            models.CheckConstraint(condition=Q(kind="promo", promotion__isnull=False) | (~Q(kind="promo") & Q(promotion__isnull=True)), name="coupon_promo_iff_promotion"),
        ]


class Promotion(TenantScopedModel):
    """An offer worked out by the server on every cart. How it is chosen and combined: services/promotions.py."""
    class Kind(models.TextChoices):
        PERCENT = "percent"             # value % off each matching piece
        AMOUNT = "amount"               # value off each matching piece
        PRICE = "price"                 # each matching piece for value
        BUY_GET = "buy_get"             # buy buy_qty, get get_qty with value % off (100 = free)
        MIX = "mix"                     # any buy_qty matching pieces for value
        BUNDLE = "bundle"               # the listed products together for value
        BASKET_PERCENT = "basket_percent"   # value % off the matching part of the cart
        BASKET_AMOUNT = "basket_amount"     # value off the matching part of the cart

    name_ar = models.CharField(max_length=80)
    name_en = models.CharField(max_length=80, blank=True)
    kind = models.CharField(max_length=14, choices=Kind.choices)
    value = models.DecimalField(**MONEY)
    buy_qty = models.PositiveSmallIntegerField(default=0)
    get_qty = models.PositiveSmallIntegerField(default=0)
    min_qty = models.DecimalField(max_digits=12, decimal_places=3, default=0)    # of the matching goods, in stock units
    min_total = models.DecimalField(**MONEY, default=0)                          # of the whole cart's goods
    max_times = models.PositiveSmallIntegerField(null=True, blank=True)          # groups per invoice (buy_get, mix, bundle)
    max_discount = models.DecimalField(**MONEY, null=True, blank=True)           # per invoice
    max_uses = models.PositiveIntegerField(null=True, blank=True)
    max_uses_per_customer = models.PositiveSmallIntegerField(null=True, blank=True)   # an invoice without a customer does not get it
    budget = models.DecimalField(**MONEY, null=True, blank=True)                 # total discount it may give
    branches = models.JSONField(default=list, blank=True)            # ids; empty = every branch
    customer_groups = models.JSONField(default=list, blank=True)     # ids; empty = everyone
    valid_from = models.DateField(null=True, blank=True)
    valid_to = models.DateField(null=True, blank=True)               # last day included
    weekdays = models.JSONField(default=list, blank=True)            # 0 = Monday ... 6 = Sunday; empty = every day
    time_from = models.TimeField(null=True, blank=True)
    time_to = models.TimeField(null=True, blank=True)                # earlier than time_from = past midnight
    priority = models.PositiveSmallIntegerField(default=10)          # higher is tried first
    combine = models.BooleanField(default=False)          # may share a piece with other combining offers
    with_coupon = models.BooleanField(default=True)       # still applies when a coupon code is used
    on_special_price = models.BooleanField(default=True)  # also on pieces already priced by a price list or wholesale
    below_minimum = models.BooleanField(default=False)    # may go under a product's minimum price
    needs_code = models.BooleanField(default=False)       # only with one of its coupons
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="uniq_promotion_tenant_id"),
            models.CheckConstraint(condition=Q(value__gt=0) & (~Q(kind__in=["percent", "buy_get", "basket_percent"]) | Q(value__lte=100)), name="promotion_value_valid"),
            models.CheckConstraint(condition=Q(valid_from__isnull=True) | Q(valid_to__isnull=True) | Q(valid_to__gte=models.F("valid_from")), name="promotion_period"),
            models.CheckConstraint(condition=~Q(kind="buy_get") | Q(buy_qty__gt=0, get_qty__gt=0), name="promotion_buy_get_counts"),
            models.CheckConstraint(condition=~Q(kind="mix") | Q(buy_qty__gt=1), name="promotion_mix_count"),
            models.CheckConstraint(condition=Q(time_from__isnull=True, time_to__isnull=True) | Q(time_from__isnull=False, time_to__isnull=False), name="promotion_hours"),
        ]

    @property
    def limited(self) -> bool:
        return self.max_uses is not None or self.max_uses_per_customer is not None or self.budget is not None


class PromotionItem(TenantScopedModel):
    """What an offer covers. No "in" rows means every product."""
    class Role(models.TextChoices):
        IN = "in"           # it applies to these (buy_get: what must be bought); bundle: each with its qty
        GET = "get"         # buy_get: what is given, when it is something else
        OUT = "out"         # never these

    promotion = models.ForeignKey(Promotion, on_delete=models.CASCADE, related_name="items")
    role = models.CharField(max_length=3, choices=Role.choices, default=Role.IN)
    product = models.ForeignKey("inventory.Product", on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    category = models.ForeignKey("inventory.ProductCategory", on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    brand = models.ForeignKey("inventory.Brand", on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    qty = models.PositiveSmallIntegerField(default=1)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(name="promoitem_one_target", condition=(
            Q(product__isnull=False, category__isnull=True, brand__isnull=True) | Q(product__isnull=True, category__isnull=False, brand__isnull=True)
            | Q(product__isnull=True, category__isnull=True, brand__isnull=False))),
            models.CheckConstraint(condition=Q(qty__gt=0), name="promoitem_qty")]


class PromotionUse(TenantScopedModel):
    """What an offer gave on an invoice (+), and what a return took back (-). Never edited; limits and budgets are sums of it."""
    promotion = models.ForeignKey(Promotion, on_delete=models.PROTECT, related_name="uses")
    invoice = models.ForeignKey("pos.Invoice", on_delete=models.PROTECT, related_name="promotion_uses")
    credit_note = models.ForeignKey("pos.CreditNote", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    uses = models.SmallIntegerField(default=1)       # 1 on the invoice, -1 when all of it came back, 0 for a partial return
    discount = models.DecimalField(**MONEY)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        indexes = [models.Index(fields=["tenant", "promotion", "customer"])]
        constraints = [models.UniqueConstraint(fields=["promotion", "invoice"], condition=Q(credit_note__isnull=True), name="uniq_promotion_per_invoice")]


class EarnRule(TenantScopedModel):
    """Points on some goods are multiplied (2 = double, 0 = none). Product before category before brand."""
    product = models.ForeignKey("inventory.Product", on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    category = models.ForeignKey("inventory.ProductCategory", on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    brand = models.ForeignKey("inventory.Brand", on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    multiplier = models.DecimalField(max_digits=5, decimal_places=2)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(name="earnrule_one_target", condition=(
            Q(product__isnull=False, category__isnull=True, brand__isnull=True) | Q(product__isnull=True, category__isnull=False, brand__isnull=True)
            | Q(product__isnull=True, category__isnull=True, brand__isnull=False))),
            models.CheckConstraint(condition=Q(multiplier__gte=0), name="earnrule_positive")]


# ============================================================================
# Digital Loyalty & Rewards — Phase 1 foundation (additive; not wired into
# checkout yet). Extends the existing points/coupons/packages above. The new
# Rewards Engine (apps/loyalty/services/engine.py) is the authoritative source
# of balances; LoyaltyLedger is append-only and balances reconcile against it.
# ============================================================================


class LoyaltyProgram(TenantScopedModel):
    """A configurable rewards program. Rules are versioned: publishing snapshots the current rules into a
    LoyaltyProgramVersion and bumps rule_version, so historical ledger entries keep the rules they ran under."""
    class Kind(models.TextChoices):
        POINTS = "points"        # earn/redeem points
        STAMP = "stamp"          # buy N, get one free
        CASHBACK = "cashback"    # promotional credit (kept separate from money)
        TIER = "tier"            # membership tiers

    class Status(models.TextChoices):
        DRAFT = "draft"
        PUBLISHED = "published"
        ARCHIVED = "archived"

    kind = models.CharField(max_length=10, choices=Kind.choices)
    name_ar = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120, blank=True)
    slug = models.SlugField(max_length=60)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    rules = models.JSONField(default=dict, blank=True)   # current (draft) rules; snapshotted on publish
    rule_version = models.PositiveIntegerField(default=0)  # 0 = never published
    branding = models.JSONField(default=dict, blank=True)  # colors/logo refs for the card (Phase 2)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="uniq_loyprogram_tenant_id"),
            models.UniqueConstraint(fields=["tenant", "slug"], name="uniq_loyprogram_slug"),
        ]


class LoyaltyProgramVersion(TenantScopedModel):
    """An immutable snapshot of a program's rules at publish time. Never updated after creation."""
    program = models.ForeignKey(LoyaltyProgram, on_delete=models.PROTECT, related_name="versions")
    version = models.PositiveIntegerField()
    rules = models.JSONField(default=dict)
    effective_from = models.DateTimeField()
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "program", "version"], name="uniq_loyprogver")]


def _membership_number() -> str:
    return _secrets.token_hex(8)


class LoyaltyMembership(TenantScopedModel):
    """A customer's enrolment in a program. Holds the cached balances (reconcilable against the ledger).
    `token` is an opaque, rotatable identifier for the membership QR/web card (Phase 2) — it carries no
    personal data and never, by itself, authorises earning or redemption."""
    class Status(models.TextChoices):
        ACTIVE = "active"
        SUSPENDED = "suspended"

    program = models.ForeignKey(LoyaltyProgram, on_delete=models.PROTECT, related_name="memberships")
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=24, default=_membership_number)
    token = models.CharField(max_length=64, default=_membership_number, unique=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    points_balance = models.IntegerField(default=0)     # available points
    reserved_points = models.IntegerField(default=0)    # held by an in-flight redemption reservation
    stamps_balance = models.IntegerField(default=0)
    tier = models.CharField(max_length=40, blank=True)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="uniq_loymember_tenant_id"),
            models.UniqueConstraint(fields=["tenant", "program", "customer"], name="uniq_loymember_once"),
            models.CheckConstraint(condition=Q(points_balance__gte=0) & Q(reserved_points__gte=0) & Q(stamps_balance__gte=0),
                                   name="loymember_nonneg"),
        ]
        indexes = [models.Index(fields=["tenant", "program"])]


class LoyaltyLedger(TenantScopedModel):
    """Append-only record of every balance change. Never updated or deleted in application code; a balance
    is only ever changed alongside a matching entry here, so it can be reconciled by summing the deltas.
    The partial unique on (program, membership, idempotency_key) blocks double-processing of the same event."""
    class Type(models.TextChoices):
        EARN = "earn"
        REDEEM = "redeem"
        EXPIRE = "expire"
        REFUND = "refund"
        REVERSAL = "reversal"
        ADJUSTMENT = "adjustment"
        WELCOME_BONUS = "welcome_bonus"
        BIRTHDAY_BONUS = "birthday_bonus"
        REFERRAL_BONUS = "referral_bonus"
        PROMOTIONAL_BONUS = "promotional_bonus"
        RESERVATION = "reservation"
        RELEASE_RESERVATION = "release_reservation"

    program = models.ForeignKey(LoyaltyProgram, on_delete=models.PROTECT, related_name="+")
    membership = models.ForeignKey(LoyaltyMembership, on_delete=models.PROTECT, related_name="ledger")
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="+")
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    entry_type = models.CharField(max_length=20, choices=Type.choices)
    points_delta = models.IntegerField(default=0)
    stamps_delta = models.IntegerField(default=0)
    points_after = models.IntegerField()        # available points balance just after this entry
    stamps_after = models.IntegerField(default=0)
    invoice = models.ForeignKey("pos.Invoice", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    related = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    rule_version = models.PositiveIntegerField(default=0)
    idempotency_key = models.CharField(max_length=80, blank=True, default="")
    employee = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    reason = models.CharField(max_length=200, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["tenant", "program", "membership", "idempotency_key"],
                                    condition=Q(idempotency_key__gt=""), name="uniq_loyledger_idem"),
        ]
        indexes = [models.Index(fields=["tenant", "membership", "id"])]
