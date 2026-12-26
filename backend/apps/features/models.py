"""Industries, business activities and features: which parts of the product a company and a branch may use.

The decision is made in services/resolve.py. Rows here are configuration only. A company without a profile is a salon
from before this module: it keeps the baseline features and gets nothing new."""
from django.db import models
from django.db.models import Q

from apps.tenancy.scoping import TenantScopedModel

POS_MODES = [("salon", "Salon"), ("fast", "Fast checkout"), ("touch", "Touchscreen"), ("fashion", "Fashion"),
             ("electronics", "Electronics"), ("wholesale", "Wholesale")]
SITES = [("kiosk", "Kiosk or booth"), ("exhibition", "Exhibition"), ("coop", "Co-operative or parallel market"), ("market", "Popular or consumer market")]
LIMITS = ["users", "products", "warehouses", "pos_devices", "registers"]   # branches and staff stay on Plan itself


class Industry(models.Model):
    code = models.SlugField(max_length=40, unique=True)
    name_ar = models.CharField(max_length=80)
    name_en = models.CharField(max_length=80)
    is_active = models.BooleanField(default=True)
    sort = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort", "id"]


class Feature(models.Model):
    """One switchable capability. `baseline`: it existed before plans had features, so no plan has to list it."""
    code = models.SlugField(max_length=40, unique=True)
    name_ar = models.CharField(max_length=80)
    name_en = models.CharField(max_length=80)
    group = models.CharField(max_length=20)
    requires = models.JSONField(default=list, blank=True)       # codes that must be usable too
    baseline = models.BooleanField(default=False)
    regulated = models.BooleanField(default=False)              # needs an explicit approval per company (law, licence)
    is_active = models.BooleanField(default=True)               # off = off for everyone
    sort = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort", "id"]


class Activity(models.Model):
    """What a shop does (grocery, shoes, men's salon). Its lists are defaults, applied when a company starts."""
    industry = models.ForeignKey(Industry, on_delete=models.PROTECT, related_name="activities")
    code = models.SlugField(max_length=40, unique=True)
    name_ar = models.CharField(max_length=80)
    name_en = models.CharField(max_length=80)
    business_type = models.CharField(max_length=8, default="retail")   # kids/men/women for salons
    pos_mode = models.CharField(max_length=12, choices=POS_MODES, default="touch")
    features = models.JSONField(default=list, blank=True)       # switched on by default
    categories = models.JSONField(default=list, blank=True)     # [[ar, en], …] created at onboarding
    units = models.JSONField(default=list, blank=True)          # unit codes created at onboarding
    regulated = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    sort = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort", "id"]


class PlanFeature(models.Model):
    plan = models.ForeignKey("platform.Plan", on_delete=models.CASCADE, related_name="plan_features")
    feature = models.ForeignKey(Feature, on_delete=models.CASCADE, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["plan", "feature"], name="uniq_plan_feature")]


class PlanLimit(models.Model):
    """No row = no limit."""
    plan = models.ForeignKey("platform.Plan", on_delete=models.CASCADE, related_name="limits")
    key = models.CharField(max_length=20, choices=[(x, x) for x in LIMITS])
    value = models.PositiveIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["plan", "key"], name="uniq_plan_limit")]


class TenantProfile(models.Model):
    tenant = models.OneToOneField("tenancy.Tenant", on_delete=models.CASCADE, related_name="profile")
    activity = models.ForeignKey(Activity, on_delete=models.PROTECT, related_name="+")
    pos_mode = models.CharField(max_length=12, choices=POS_MODES, blank=True)   # blank = the activity's
    updated_at = models.DateTimeField(auto_now=True)


class TenantFeature(models.Model):
    """The company's own switch, and what the platform decided about it."""
    tenant = models.ForeignKey("tenancy.Tenant", on_delete=models.CASCADE, related_name="feature_settings")
    feature = models.ForeignKey(Feature, on_delete=models.CASCADE, related_name="+")
    enabled = models.BooleanField(null=True, blank=True)        # null = the activity's default
    blocked = models.BooleanField(default=False)                # by the platform
    approved = models.BooleanField(default=False)               # a regulated feature was cleared for this company

    class Meta:
        constraints = [models.UniqueConstraint(fields=["tenant", "feature"], name="uniq_tenant_feature")]


class FeatureGrant(models.Model):
    """A feature outside the plan: paid add-on, trial, or part of an enterprise deal. Never deleted, only ended."""
    class Source(models.TextChoices):
        ADDON = "addon"
        TRIAL = "trial"
        ENTERPRISE = "enterprise"

    tenant = models.ForeignKey("tenancy.Tenant", on_delete=models.CASCADE, related_name="feature_grants")
    feature = models.ForeignKey(Feature, on_delete=models.PROTECT, related_name="+")
    source = models.CharField(max_length=10, choices=Source.choices)
    monthly_price = models.DecimalField(max_digits=18, decimal_places=3, default=0)   # agreed price; billing is manual
    starts_at = models.DateTimeField()
    expires_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["tenant", "feature"], condition=Q(ended_at__isnull=True), name="one_live_grant_per_feature"),
            models.CheckConstraint(condition=Q(monthly_price__gte=0), name="grant_price_non_negative"),
            models.CheckConstraint(condition=~Q(source="trial") | Q(expires_at__isnull=False), name="trial_grant_has_end")]


class TenantLimit(models.Model):
    """A limit agreed with one company; replaces the plan's."""
    tenant = models.ForeignKey("tenancy.Tenant", on_delete=models.CASCADE, related_name="limit_overrides")
    key = models.CharField(max_length=20, choices=[(x, x) for x in LIMITS])
    value = models.PositiveIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["tenant", "key"], name="uniq_tenant_limit")]


class BranchProfile(TenantScopedModel):
    """A branch that does something else than the company's main activity."""
    branch = models.OneToOneField("tenancy.Branch", on_delete=models.CASCADE, related_name="profile")
    activity = models.ForeignKey(Activity, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    pos_mode = models.CharField(max_length=12, choices=POS_MODES, blank=True)
    site = models.CharField(max_length=10, choices=SITES, blank=True)      # a kind of place with cash rules of its own

    class Meta(TenantScopedModel.Meta):
        pass


class CashRule(models.Model):
    """How much cash a trade may take, by law. Set by the platform, for an activity or for a kind of place; the latest one that has
    started counts. A branch under several rules follows the strictest. Nothing applies until a rule is switched on."""
    class Mode(models.TextChoices):
        OPEN = "open"        # any amount
        NONE = "none"        # no cash at all
        WHOLE = "whole"      # a sale above the amount takes no cash, not even part of it
        PART = "part"        # at most the amount in cash, the rest another way

    activity = models.ForeignKey(Activity, on_delete=models.CASCADE, null=True, blank=True, related_name="cash_rules")
    site = models.CharField(max_length=10, choices=SITES, blank=True)
    mode = models.CharField(max_length=5, choices=Mode.choices)
    amount = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    buying = models.BooleanField(default=False)      # covers what the shop buys in cash too (gold, phones)
    starts_on = models.DateField()
    is_active = models.BooleanField(default=False)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["activity__sort", "site", "starts_on", "id"]
        constraints = [models.CheckConstraint(condition=(Q(activity__isnull=True) & ~Q(site="")) | (Q(activity__isnull=False) & Q(site="")), name="cashrule_one_target"),
                       models.CheckConstraint(condition=Q(mode__in=("open", "none")) | Q(amount__gt=0), name="cashrule_amount"),
                       models.UniqueConstraint(fields=["activity", "site", "starts_on"], nulls_distinct=False, name="uniq_cashrule_day")]


GOODS = [("tobacco", "tobacco"), ("energy", "energy")]


class GoodsRule(models.Model):
    """What the law asks before restricted goods are sold. Set by the platform; the latest one that has started counts, and nothing applies until it is switched on."""
    goods = models.CharField(max_length=10, choices=GOODS)
    min_age = models.PositiveSmallIntegerField(default=0)
    only_sites = models.JSONField(default=list, blank=True)        # kinds of place; empty = anywhere
    not_sites = models.JSONField(default=list, blank=True)
    not_activities = models.JSONField(default=list, blank=True)    # activity codes; a co-operative is not held to them
    no_offers = models.BooleanField(default=False)                 # no discount, offer, coupon or points
    starts_on = models.DateField()
    is_active = models.BooleanField(default=False)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["goods", "starts_on"]
        constraints = [models.UniqueConstraint(fields=["goods", "starts_on"], name="uniq_goodsrule_day")]


class BranchFeature(TenantScopedModel):
    """A branch may switch a feature off, or on when its own activity leaves it off; never past what the company has."""
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.CASCADE, related_name="+")
    feature = models.ForeignKey(Feature, on_delete=models.CASCADE, related_name="+")
    enabled = models.BooleanField()

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["branch", "feature"], name="uniq_branch_feature")]
