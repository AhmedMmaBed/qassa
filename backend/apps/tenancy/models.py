from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.tenancy.scoping import TenantScopedModel


class BusinessType(models.TextChoices):
    KIDS = "kids", "Kids"
    MEN = "men", "Men"
    WOMEN = "women", "Women"
    RETAIL = "retail", "Retail"   # any shop; what it sells is its activity (apps/features)


class Tenant(models.Model):
    """A subscribing customer account of the platform (not necessarily one legal company)."""
    class Status(models.TextChoices):
        TRIAL = "trial"
        ACTIVE = "active"
        PAST_DUE = "past_due"     # grace period: full access, warnings
        READ_ONLY = "read_only"   # writes blocked per contract, data preserved
        SUSPENDED = "suspended"

    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=60, unique=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.TRIAL)
    default_business_type = models.CharField(max_length=8, choices=BusinessType.choices, default=BusinessType.KIDS)
    multi_entity_enabled = models.BooleanField(default=False)
    # practising before opening: nothing leaves to customers, and going live erases it (services/training.py). One way.
    training = models.BooleanField(default=False)
    live_at = models.DateTimeField(null=True, blank=True)
    # opened by its owner on the site and not looked at by our team yet: not shown to the public, and nothing reaches other people
    # from it (services/review.py)
    in_review = models.BooleanField(default=False, db_default=False)
    # opened by its owner on the site; stays after the review. Our team, and not the owner, ends its training (services/signup.py)
    self_opened = models.BooleanField(default=False, db_default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    @property
    def writable(self):
        return self.status in {self.Status.TRIAL, self.Status.ACTIVE, self.Status.PAST_DUE}


class LegalEntity(TenantScopedModel):
    """The legal owner of the books (commercial registration). Financial documents always carry it."""
    class StockMethod(models.TextChoices):
        AVERAGE = "average"
        FIFO = "fifo"

    name_ar = models.CharField(max_length=200)
    name_en = models.CharField(max_length=200, blank=True)
    commercial_registration = models.CharField(max_length=50, blank=True)
    legal_form = models.CharField(max_length=60, blank=True)  # exact list to come from the Qayd guide
    address = models.TextField(blank=True)
    base_currency = models.CharField(max_length=3, default="KWD")
    fiscal_year_start_month = models.PositiveSmallIntegerField(default=1)
    # how goods leaving stock are costed. The database refuses a change once the entity has a stock movement (inventory 0026)
    stock_method = models.CharField(max_length=8, choices=StockMethod.choices, default=StockMethod.AVERAGE, db_default=StockMethod.AVERAGE.value)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_legalentity_tenant_id"),
                       models.CheckConstraint(condition=models.Q(stock_method__in=["average", "fifo"]), name="legalentity_stock_method")]

    def __str__(self):
        return self.name_ar


class Branch(TenantScopedModel):
    legal_entity = models.ForeignKey(LegalEntity, on_delete=models.PROTECT, related_name="branches")
    name_ar = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120, blank=True)
    code = models.CharField(max_length=20)
    business_type = models.CharField(max_length=8, choices=BusinessType.choices)
    timezone = models.CharField(max_length=40, default="Asia/Kuwait")
    address = models.TextField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    # location (nearest-branch suggestion in the customer app) and daily opening hours (online booking slots)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    opens_at = models.TimeField(default="10:00")
    closes_at = models.TimeField(default="22:00")
    online_booking = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="uniq_branch_tenant_id"),
            models.UniqueConstraint(fields=["tenant", "code"], name="uniq_branch_code"),
        ]

    def __str__(self):
        return self.name_ar


class Role(TenantScopedModel):
    key = models.CharField(max_length=40)
    name_ar = models.CharField(max_length=80)
    name_en = models.CharField(max_length=80)
    permissions = ArrayField(models.CharField(max_length=60), default=list, blank=True)
    is_system = models.BooleanField(default=False)

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="uniq_role_tenant_id"),
            models.UniqueConstraint(fields=["tenant", "key"], name="uniq_role_key"),
        ]


class Membership(models.Model):
    """User ↔ tenant link with a role and branch scope. Resolved before a tenant context exists,
    therefore not a TenantScopedModel; always filter by the authenticated user."""
    user = models.ForeignKey("identity.User", on_delete=models.CASCADE, related_name="memberships")
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="memberships")
    role = models.ForeignKey(Role, on_delete=models.PROTECT)
    all_branches = models.BooleanField(default=False)
    branches = models.ManyToManyField(Branch, blank=True, through="MembershipBranch")
    is_active = models.BooleanField(default=True)
    discount_limit_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    # per-person changes on top of the role: granted extras and removed role permissions
    extra_permissions = ArrayField(models.CharField(max_length=60), default=list, blank=True)
    denied_permissions = ArrayField(models.CharField(max_length=60), default=list, blank=True)
    # places whose stock this person handles: warehouse ids, 0 for the shop floor. Empty: every place of their branches
    places = ArrayField(models.BigIntegerField(), default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # Quick sign-in at a registered till tablet (4–6 digits, hashed). Locked for a while after repeated wrong tries.
    pin_hash = models.CharField(max_length=128, blank=True)
    pin_failures = models.PositiveSmallIntegerField(default=0)
    pin_locked_until = models.DateTimeField(null=True, blank=True)
    # the manager's card (pos/services/cards.py): its number comes from the version, so a new version ends the old card
    card_version = models.PositiveIntegerField(default=1, db_default=1)
    card_stopped = models.BooleanField(default=False, db_default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "tenant"], name="uniq_membership"),
            models.UniqueConstraint(fields=["tenant", "id"], name="uniq_membership_tenant_id"),
        ]

    def permissions(self) -> set[str]:
        """Effective permissions: the role's, plus this person's extras, minus what was removed for them. An owner always has all."""
        from apps.tenancy.permissions_catalog import ALL, PIN_MANAGER_MAX
        if self.role.key == "owner":
            out = set(ALL)
        else:
            out = (set(self.role.permissions) | set(self.extra_permissions or [])) - set(self.denied_permissions or [])
        if getattr(self, "pin_branch_id", None) and "org.manage" in out:   # a manager signed in with a till PIN
            out &= PIN_MANAGER_MAX
        return out

    def has_perm(self, code: str) -> bool:
        return self.is_active and code in self.permissions()

    def branch_ids(self):
        if getattr(self, "pin_branch_id", None):   # a till PIN session: only the till's branch
            return {self.pin_branch_id}
        if self.all_branches:
            return None  # None = every branch of the tenant
        return set(self.membershipbranch_set.values_list("branch_id", flat=True))

    def place_ids(self) -> set[int] | None:
        """None = no limit. An owner is never limited."""
        return None if not self.places or self.role.key == "owner" else set(self.places)


class MembershipBranch(models.Model):
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE)
    membership = models.ForeignKey(Membership, on_delete=models.CASCADE)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["membership", "branch"], name="uniq_membership_branch")]


class SalonSettings(TenantScopedModel):
    """What prints on the receipt (reference v-set, tab الإيصال). Kuwait has no VAT today: no tax is calculated."""
    # top and bottom text of the printed receipt, several lines; {salon} {branch} {customer} {number} {date} {total} {cr}
    receipt_header_ar = models.CharField(max_length=300, blank=True)
    receipt_header_en = models.CharField(max_length=300, blank=True)
    receipt_footer_ar = models.CharField(max_length=300, blank=True)
    receipt_footer_en = models.CharField(max_length=300, blank=True)
    commercial_registration = models.CharField(max_length=40, blank=True)
    show_staff_on_receipt = models.BooleanField(default=True)
    show_customer_on_receipt = models.BooleanField(default=True)
    show_payments_on_receipt = models.BooleanField(default=True)
    # who did the work: chosen on each service line, or once for the whole invoice (applied to every service line)
    staff_assignment = models.CharField(max_length=10, choices=[("line", "Per service line"), ("invoice", "Once per invoice")], default="line")
    # KNET approval number at the till: asked and required, or not asked at all
    knet_reference = models.BooleanField(default=True)
    # cash is taken to the nearest 5 fils, in the whole company (D-024, pos/services/rounding.py)
    cash_rounding = models.BooleanField(default=False, db_default=False)
    # The till settings screen (D-018): every new help for the till is a switch here, off until the owner turns it on.
    till_keep_cart = models.BooleanField(default=False)       # salons: the invoice being prepared survives a reload
    till_quick_cash = models.BooleanField(default=False)      # buttons for the exact amount and the notes that cover it
    # two buttons that finish the invoice with one press: the exact cash, or KNET (D-023)
    till_one_press = models.BooleanField(default=False, db_default=False)
    till_auto_print = models.BooleanField(default=False)      # salons: print and open the drawer as the printer's settings say
    till_together = models.BooleanField(default=False)        # shops: suggest what is often bought with the last product
    till_card = models.BooleanField(default=False, db_default=False)         # a manager allows a return or a discount with their card
    till_card_pin = models.BooleanField(default=False, db_default=False)     # and their PIN, where money moves
    till_card_void = models.BooleanField(default=False, db_default=False)    # shops: no item leaves the cart without the card
    till_card_close = models.BooleanField(default=False, db_default=False)   # no shift is closed without it

    class ShiftEnd(models.TextChoices):
        NONE = "", "no reminder"
        DAY = "day", "when the branch closes"
        H6 = "6", "every 6 hours"
        H8 = "8", "every 8 hours"
        H12 = "12", "every 12 hours"
    till_shift_end = models.CharField(max_length=4, choices=ShiftEnd.choices, blank=True, default="", db_default="")   # when the till is reminded to close the shift
    till_blind_count = models.BooleanField(default=False, db_default=False)  # who counts the drawer is not told what it should hold
    till_variance_limit = models.DecimalField(max_digits=18, decimal_places=3, default=0, db_default=0)   # a difference up to this waits for nobody; 0 = every one waits
    # cash moved between drawer, safe and bank: above it a second person approves, up to it a cashier may do it alone.
    # Empty: a cashier always needs approval, a manager never does (accounting/services/treasury.py)
    transfer_limit = models.DecimalField(max_digits=18, decimal_places=3, null=True, blank=True)
    # the salon's country calling code: the till puts it before a local mobile number
    phone_country_code = models.CharField(max_length=4, default="965")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant"], name="uniq_salon_settings")]


class BranchTillSettings(TenantScopedModel):
    """The till settings a branch decided for itself: {"till_card": true, "till_variance_limit": "0.500"}. What is not here follows SalonSettings (services/till.py)."""
    branch = models.OneToOneField(Branch, on_delete=models.CASCADE, related_name="till_settings")
    own = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

