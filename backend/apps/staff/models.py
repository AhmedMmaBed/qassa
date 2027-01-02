"""People who deliver services. A staff member may or may not have a login (user)."""
from django.db import models

from apps.tenancy.scoping import TenantScopedModel


class StaffMember(TenantScopedModel):
    class PayType(models.TextChoices):
        COMMISSION = "commission"
        SALARY = "salary"       # a fixed monthly amount, and no commission
        BOTH = "both"           # the fixed amount and a commission on top

    full_name_ar = models.CharField(max_length=120)
    full_name_en = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=16, blank=True)
    # % of the service line's net amount (after discount), earned when the invoice is issued (architecture default)
    commission_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    pay_type = models.CharField(max_length=10, choices=PayType.choices, default=PayType.COMMISSION, db_default=PayType.COMMISSION)
    # KWD a month. Written down only: nothing is posted from it, the salary itself is recorded with the expenses
    salary = models.DecimalField(max_digits=18, decimal_places=3, default=0, db_default=0)
    user = models.ForeignKey("identity.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_staff_tenant_id"),
                       models.CheckConstraint(condition=models.Q(pay_type="commission", salary=0) | models.Q(pay_type="salary", salary__gt=0, commission_percent=0)
                                              | models.Q(pay_type="both", salary__gt=0, commission_percent__gt=0),
                                              name="staff_pay_matches_type")]


class StaffBranch(TenantScopedModel):
    staff = models.ForeignKey(StaffMember, on_delete=models.CASCADE, related_name="branch_links")
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["staff", "branch"], name="uniq_staff_branch")]


class StaffSkill(TenantScopedModel):
    """Which services this person may deliver (used by booking in phase 3)."""
    staff = models.ForeignKey(StaffMember, on_delete=models.CASCADE, related_name="skill_links")
    service = models.ForeignKey("catalog.Service", on_delete=models.PROTECT, related_name="+")

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["staff", "service"], name="uniq_staff_skill")]


class CommissionEntry(TenantScopedModel):
    """Commission ledger per staff member. The rule used is copied into the entry (architecture §6.2 ex. 10)."""
    class Kind(models.TextChoices):
        ACCRUAL = "accrual"
        REVERSAL = "reversal"   # after a return
        PAYOUT = "payout"
        CANCEL = "cancel"       # a payout or a recovery recorded by mistake, undone in full; the original never changes
        RECOVERY = "recovery"   # a commission paid out before its sale was returned, settled by the employee or waived

    staff = models.ForeignKey(StaffMember, on_delete=models.PROTECT, related_name="commissions")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    invoice_line = models.ForeignKey("pos.InvoiceLine", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    base = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    amount = models.DecimalField(max_digits=18, decimal_places=3)  # + accrual/recovery, − reversal/payout; a cancel is the opposite of what it undoes
    reference = models.CharField(max_length=60, blank=True)
    # where the money came from or went back to (blank on payouts recorded before this was asked: the bank); "waived": no money
    method = models.CharField(max_length=8, blank=True, default="", db_default="")
    cash_session = models.ForeignKey("pos.CashSession", on_delete=models.PROTECT, null=True, blank=True, related_name="commission_payouts")
    cancels = models.OneToOneField("self", on_delete=models.PROTECT, null=True, blank=True, related_name="cancelled_by")  # a cancel only: what it undoes
    reason = models.CharField(max_length=300, blank=True, default="", db_default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_commission_tenant_id"),
                       models.CheckConstraint(condition=models.Q(kind="cancel", cancels__isnull=False) | (~models.Q(kind="cancel") & models.Q(cancels__isnull=True)),
                                              name="commission_cancel_original"),
                       models.CheckConstraint(condition=~models.Q(kind="recovery") | models.Q(amount__gt=0), name="commission_recovery_positive")]


class WorkingHours(TenantScopedModel):
    """Weekly schedule of a staff member at a branch. No rows = follows the branch opening hours."""
    staff = models.ForeignKey(StaffMember, on_delete=models.CASCADE, related_name="hours")
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.CASCADE, related_name="+")
    weekday = models.PositiveSmallIntegerField()  # 0 = Monday … 6 = Sunday (Python weekday)
    starts_at = models.TimeField()
    ends_at = models.TimeField()

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(condition=models.Q(weekday__lte=6), name="workinghours_weekday")]


class TimeOff(TenantScopedModel):
    staff = models.ForeignKey(StaffMember, on_delete=models.CASCADE, related_name="time_off")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    reason = models.CharField(max_length=200, blank=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="timeoff_range_valid")]


class TipPayout(TenantScopedModel):
    """Tips handed to an employee (accountant's review): Dr TIPS_PAYABLE / Cr the drawer, the bank, or salaries payable."""
    class Method(models.TextChoices):
        CASH = "cash"        # from the open drawer of the branch (counted in its expected cash)
        BANK = "bank"
        PAYROLL = "payroll"  # added to the salary: moved to salaries payable, paid with the payroll

    staff = models.ForeignKey(StaffMember, on_delete=models.PROTECT, related_name="tip_payouts")
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    amount = models.DecimalField(max_digits=18, decimal_places=3)
    method = models.CharField(max_length=8, choices=Method.choices)
    cash_session = models.ForeignKey("pos.CashSession", on_delete=models.PROTECT, null=True, blank=True, related_name="tip_payouts")
    reference = models.CharField(max_length=80, blank=True)
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
