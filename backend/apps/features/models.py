"""Industries, business activities and features: which parts of the product a company and a branch may use.

The decision is made in services/resolve.py. Rows here are configuration only. A company without a profile is a salon
from before this module: it keeps the baseline features and gets nothing new."""
from django.db import models
from django.db.models import Q

from apps.tenancy.scoping import TenantScopedModel

POS_MODES = [("salon", "Salon"), ("fast", "Fast checkout"), ("touch", "Touchscreen"), ("fashion", "Fashion"),
             ("electronics", "Electronics"), ("wholesale", "Wholesale")]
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

    class Meta(TenantScopedModel.Meta):
        pass


class BranchFeature(TenantScopedModel):
    """A branch may switch a feature off, or on when its own activity leaves it off; never past what the company has."""
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.CASCADE, related_name="+")
    feature = models.ForeignKey(Feature, on_delete=models.CASCADE, related_name="+")
    enabled = models.BooleanField()

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["branch", "feature"], name="uniq_branch_feature")]
