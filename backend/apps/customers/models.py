"""Customer = the account holder who books and pays (a parent/guardian for kids).
Beneficiary = the person who receives the service (the customer themself, or a child)."""
from django.db import models

from apps.tenancy.scoping import TenantScopedModel

MONEY = dict(max_digits=18, decimal_places=3)


class CustomerGroup(TenantScopedModel):
    name_ar = models.CharField(max_length=80)
    name_en = models.CharField(max_length=80, blank=True)
    wholesale = models.BooleanField(default=False)    # buys at the products' wholesale price
    credit_limit = models.DecimalField(**MONEY, null=True, blank=True)      # for its customers without a limit of their own; empty = no limit
    payment_days = models.PositiveSmallIntegerField(null=True, blank=True)  # a credit invoice is due this many days later
    is_active = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_custgroup_tenant_id"),
                       models.UniqueConstraint(fields=["tenant", "name_ar"], name="uniq_custgroup_name")]


class Customer(TenantScopedModel):
    class Kind(models.TextChoices):
        PERSON = "person"
        COMPANY = "company"

    kind = models.CharField(max_length=8, choices=Kind.choices, default=Kind.PERSON)
    company_name = models.CharField(max_length=120, blank=True)
    tax_number = models.CharField(max_length=30, blank=True)
    tags = models.JSONField(default=list, blank=True)
    credit_limit = models.DecimalField(**MONEY, null=True, blank=True)      # empty = the group's
    payment_days = models.PositiveSmallIntegerField(null=True, blank=True)  # empty = the group's
    referred_by = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    # a duplicate that was joined to another customer: its documents stay as issued and are read together with that customer's
    merged_into = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="merged")
    group = models.ForeignKey(CustomerGroup, on_delete=models.PROTECT, null=True, blank=True, related_name="customers")
    full_name = models.CharField(max_length=120)
    phone = models.CharField(max_length=16)  # E.164 without "+", e.g. 96555551234
    email = models.EmailField(blank=True)
    preferred_language = models.CharField(max_length=2, choices=[("ar", "ar"), ("en", "en")], default="ar")
    whatsapp_opt_in = models.BooleanField(default=True)    # service messages (booking reminders, receipts)
    marketing_opt_in = models.BooleanField(default=False)  # offers — explicit consent only (D-002)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="uniq_customer_tenant_id"),
            models.UniqueConstraint(fields=["tenant", "phone"], name="uniq_customer_phone"),
            models.CheckConstraint(condition=models.Q(credit_limit__isnull=True) | models.Q(credit_limit__gte=0), name="customer_credit_limit_positive"),
            models.CheckConstraint(condition=models.Q(merged_into__isnull=True) | models.Q(is_active=False), name="customer_merged_is_inactive"),
        ]

    @property
    def current(self) -> "Customer":
        return self.merged_into if self.merged_into_id else self

    @property
    def all_ids(self) -> list[int]:
        """This customer and the duplicates joined to it: whose documents make up the history."""
        return [self.id, *Customer.objects.filter(merged_into=self).values_list("id", flat=True)]


class CustomerAddress(TenantScopedModel):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="addresses")
    label = models.CharField(max_length=40)          # home, work, warehouse
    details = models.CharField(max_length=300)
    phone = models.CharField(max_length=16, blank=True)
    is_default = models.BooleanField(default=False)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["customer"], condition=models.Q(is_default=True), name="uniq_default_address")]


class ConsentEvent(TenantScopedModel):
    """When a customer agreed to, or refused, messages, and who recorded it. Never edited."""
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="consents")
    channel = models.CharField(max_length=10, choices=[("marketing", "marketing"), ("service", "service")])
    given = models.BooleanField()
    source = models.CharField(max_length=10, choices=[("staff", "staff"), ("customer", "customer"), ("import", "import"), ("merge", "merge")])
    recorded_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    at = models.DateTimeField(auto_now_add=True)


class CustomerSegment(TenantScopedModel):
    """A saved filter over the customers; who is in it is worked out when it is opened."""
    name = models.CharField(max_length=80)
    rules = models.JSONField(default=dict)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "name"], name="uniq_segment_name")]


class Beneficiary(TenantScopedModel):
    class Relation(models.TextChoices):
        SELF = "self"
        CHILD = "child"
        OTHER = "other"

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="beneficiaries")
    full_name = models.CharField(max_length=120)
    relation = models.CharField(max_length=8, choices=Relation.choices)
    birth_date = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=1, choices=[("m", "m"), ("f", "f")], blank=True)
    notes = models.TextField(blank=True)  # allergies, sensitivities, preferences
    is_active = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="uniq_beneficiary_tenant_id"),
            models.UniqueConstraint(fields=["customer"], condition=models.Q(relation="self"), name="uniq_beneficiary_self"),
        ]


class OtpChallenge(TenantScopedModel):
    """A one-time login code sent to a phone (D-003: over WhatsApp). Only a hash is stored."""
    phone = models.CharField(max_length=16)
    code_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    consumed_at = models.DateTimeField(null=True, blank=True)
    channel = models.CharField(max_length=20)
    ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        indexes = [models.Index(fields=["tenant", "phone", "created_at"])]
