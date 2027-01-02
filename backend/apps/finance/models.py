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


class AccountingPolicy(TenantScopedModel):
    """A choice of the company's accountant from a day on (services/policies.py). Never edited: a choice that has begun is followed by
    another; one that has not is withdrawn by a row that points at it. Without rows the books work as they always did."""
    legal_entity = _entity()
    key = models.CharField(max_length=30)
    value = models.CharField(max_length=30)
    valid_from = models.DateField()
    reason = models.CharField(max_length=300)
    withdraws = models.OneToOneField("self", null=True, blank=True, on_delete=models.PROTECT, related_name="withdrawn_by")
    created_by = _by()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-id"]
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_accountingpolicy_tenant_id")]
        indexes = [models.Index(fields=["legal_entity", "key", "valid_from"], name="policy_entity_key")]


class EstimateReview(TenantScopedModel):
    """A year-end estimate the accountant looked at: the entry that carries it, or why there is none. Never edited: a later row
    takes the place of an earlier one (services/estimates.py)."""
    legal_entity = _entity()
    fiscal_year = models.ForeignKey("accounting.FiscalYear", on_delete=models.PROTECT, related_name="+")
    key = models.CharField(max_length=30)
    entry = models.ForeignKey("accounting.JournalEntry", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    note = models.CharField(max_length=500, blank=True)
    created_by = _by()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-id"]
        constraints = [models.CheckConstraint(condition=Q(entry__isnull=False) | ~Q(note=""), name="estimatereview_entry_or_note")]
        indexes = [models.Index(fields=["fiscal_year", "key"], name="estimate_year_key")]


class PolicyApproval(TenantScopedModel):
    """The policy sheet as someone of the company approved it, word for word. Never edited."""
    class Capacity(models.TextChoices):
        COMPANY = "company", "The company's accountant"
        LICENSED = "licensed", "Licensed external accountant"
        OWNER = "owner", "The owner, without an accountant"

    legal_entity = _entity()
    sheet = models.JSONField()
    sha256 = models.CharField(max_length=64)
    name = models.CharField(max_length=120)
    capacity = models.CharField(max_length=10, choices=Capacity.choices)
    licence = models.CharField(max_length=60, blank=True)
    remarks = models.JSONField(default=list)          # [{code, agree, note}], only the lines with something to say
    with_remarks = models.BooleanField(default=False)  # disagrees with a line
    created_by = _by()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-id"]
        constraints = [models.CheckConstraint(condition=~Q(capacity="licensed") | ~Q(licence=""), name="policyapproval_licence")]
