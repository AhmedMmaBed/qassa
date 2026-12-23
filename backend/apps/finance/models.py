"""What retail adds to the books: sales tax, settlements of the company's own payment methods. The ledger itself is apps.accounting."""
from django.db import models
from django.db.models import Q

from apps.tenancy.scoping import TenantScopedModel

MONEY = dict(max_digits=18, decimal_places=3)


def _by():
    return models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")


def _entity():
    return models.ForeignKey("tenancy.LegalEntity", on_delete=models.PROTECT, related_name="+")


class TaxSetup(TenantScopedModel):
    """A legal entity registered for sales tax. Without this row nothing about its invoices changes. Shelf prices include the tax."""
    legal_entity = models.OneToOneField("tenancy.LegalEntity", on_delete=models.PROTECT, related_name="tax_setup")
    number = models.CharField(max_length=40)              # printed on every invoice
    starts_on = models.DateField()                        # invoices before it carry no tax
    ends_on = models.DateField(null=True, blank=True)     # deregistered: last day with tax
    default_code = models.CharField(max_length=12)        # for services, and goods without a tax category

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(condition=Q(ends_on__isnull=True) | Q(ends_on__gte=models.F("starts_on")), name="taxsetup_period")]


class TaxRate(TenantScopedModel):
    """A percentage from a date on. When the law changes a rate, a new row with the same code is added; the old one stays."""
    class Kind(models.TextChoices):
        STANDARD = "standard"
        ZERO = "zero"
        EXEMPT = "exempt"

    legal_entity = _entity()
    code = models.CharField(max_length=12)
    name_ar = models.CharField(max_length=60)
    name_en = models.CharField(max_length=60, blank=True)
    kind = models.CharField(max_length=8, choices=Kind.choices, default=Kind.STANDARD)
    percent = models.DecimalField(max_digits=5, decimal_places=2)
    valid_from = models.DateField()

    class Meta(TenantScopedModel.Meta):
        ordering = ["code", "-valid_from"]
        constraints = [models.UniqueConstraint(fields=["legal_entity", "code", "valid_from"], name="uniq_taxrate"),
                       models.CheckConstraint(name="taxrate_percent", condition=Q(kind="standard", percent__gt=0, percent__lte=100)
                                              | (~Q(kind="standard") & Q(percent=0)))]


class TaxFiling(TenantScopedModel):
    """A return sent to the tax authority: what the tax accounts held on its last day moves to what is owed. Never edited."""
    legal_entity = _entity()
    date_from = models.DateField()
    date_to = models.DateField()
    output = models.DecimalField(**MONEY)      # tax charged to customers
    input = models.DecimalField(**MONEY)       # tax paid to suppliers
    reference = models.CharField(max_length=80, blank=True)
    figures = models.JSONField(default=dict)   # the return as it was shown when filed
    created_by = _by()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-date_to", "-id"]
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_taxfiling_tenant_id"),
                       models.CheckConstraint(condition=Q(date_to__gte=models.F("date_from")), name="taxfiling_period")]


class TaxPayment(TenantScopedModel):
    """The filed amount paid to the authority, or received from it when the return was in the company's favour."""
    filing = models.OneToOneField(TaxFiling, on_delete=models.PROTECT, related_name="payment")
    paid_on = models.DateField()
    reference = models.CharField(max_length=80)
    created_by = _by()
    created_at = models.DateTimeField(auto_now_add=True)


class MethodSettlement(TenantScopedModel):
    """Money a provider behind one of the company's own payment methods (Tabby, a delivery app …) sent to the bank, less its fees."""
    legal_entity = _entity()
    method = models.ForeignKey("pos.PaymentMethod", on_delete=models.PROTECT, related_name="settlements")
    settled_on = models.DateField()
    gross = models.DecimalField(**MONEY)
    fees = models.DecimalField(**MONEY, default=0)
    reference = models.CharField(max_length=80)
    created_by = _by()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-settled_on", "-id"]
        constraints = [models.CheckConstraint(condition=Q(gross__gt=0, fees__gte=0, fees__lt=models.F("gross")), name="methodsettlement_values")]
