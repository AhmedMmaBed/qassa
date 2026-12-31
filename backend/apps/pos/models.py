"""Point of sale. Money is numeric(18,3). An issued invoice is never edited: corrections are credit notes.
Prices are copied onto the line at issue time, so later price changes never touch it."""
from decimal import ROUND_HALF_UP, Decimal

from django.db import models
from django.db.models import F, Q, Value
from django.db.models.functions import Round

from apps.tenancy.scoping import TenantScopedModel

MONEY = dict(max_digits=18, decimal_places=3)
QTY3 = Decimal("0.001")


class Register(TenantScopedModel):
    """A checkout counter with its own drawer. A branch without registers has one drawer, as before."""
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=60)
    is_active = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_register_tenant_id"),
                       models.UniqueConstraint(fields=["branch", "name"], name="uniq_register_name")]


class CashSession(TenantScopedModel):
    """A drawer shift. One open session per register (or per branch, when it has none); no cash moves without it."""
    class Status(models.TextChoices):
        OPEN = "open"
        CLOSED = "closed"

    class Variance(models.TextChoices):
        NONE = "none"          # counted == expected
        PENDING = "pending"    # waiting for a second person to approve
        APPROVED = "approved"  # approved and posted to CASH_OVER_SHORT

    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    register = models.ForeignKey(Register, on_delete=models.PROTECT, null=True, blank=True, related_name="sessions")
    z_number = models.PositiveIntegerField(null=True, blank=True)   # given once, when the shift is closed: the Z report's number
    status = models.CharField(max_length=6, choices=Status.choices, default=Status.OPEN)
    opened_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    opened_at = models.DateTimeField(auto_now_add=True)
    opening_float = models.DecimalField(**MONEY)
    closed_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)
    expected_cash = models.DecimalField(**MONEY, null=True, blank=True)
    counted_cash = models.DecimalField(**MONEY, null=True, blank=True)
    denominations = models.JSONField(default=dict, blank=True)  # {"20.000": 3, "0.100": 7, …} counted at close
    variance = models.DecimalField(**MONEY, null=True, blank=True)  # counted - expected
    variance_status = models.CharField(max_length=8, choices=Variance.choices, default=Variance.NONE)
    variance_approved_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    notes = models.TextField(blank=True)
    # opening cash against what the drawer held (last count, and what moved since). db_default: the version before this one still inserts
    opening_variance = models.DecimalField(**MONEY, default=0, db_default=0)   # opening_float - what it held
    opening_status = models.CharField(max_length=8, choices=Variance.choices, default=Variance.NONE, db_default=Variance.NONE)
    float_source = models.CharField(max_length=12, blank=True, default="", db_default="")   # where the difference came from or went to
    opening_approved_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    close_approved_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")   # the manager whose card closed it
    opening_denominations = models.JSONField(default=dict, blank=True, db_default=Value({}, models.JSONField()))

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="uniq_cashsession_tenant_id"),
            models.UniqueConstraint(fields=["branch"], condition=Q(status="open", register__isnull=True), name="one_open_session_per_branch"),
            models.UniqueConstraint(fields=["register"], condition=Q(status="open"), name="one_open_session_per_register"),
            models.CheckConstraint(condition=Q(opening_float__gte=0), name="cashsession_float_non_negative"),
        ]


class CashMovement(TenantScopedModel):
    """Notes moved between the drawer and the shop's safe during a shift. Both are the branch's cash, so nothing is posted
    to the ledger; only what must be in the drawer at the count changes. Money that leaves the shop is an expense."""
    class Kind(models.TextChoices):
        DROP = "drop"   # drawer to safe
        ADD = "add"     # safe to drawer (change)

    session = models.ForeignKey(CashSession, on_delete=models.PROTECT, related_name="movements")
    kind = models.CharField(max_length=4, choices=Kind.choices)
    amount = models.DecimalField(**MONEY)
    note = models.CharField(max_length=200, blank=True)
    user = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["id"]
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="cashmovement_positive")]


class Invoice(TenantScopedModel):
    legal_entity = models.ForeignKey("tenancy.LegalEntity", on_delete=models.PROTECT, related_name="+")
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=24)
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    beneficiary = models.ForeignKey("customers.Beneficiary", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    appointment = models.OneToOneField("booking.Appointment", on_delete=models.PROTECT, null=True, blank=True, related_name="invoice")
    cash_session = models.ForeignKey(CashSession, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    subtotal = models.DecimalField(**MONEY)
    discount_total = models.DecimalField(**MONEY)
    total = models.DecimalField(**MONEY)
    tax_total = models.DecimalField(**MONEY, default=0)               # inside `total`: prices include the tax
    tax_number = models.CharField(max_length=40, blank=True)          # the seller's registration when it was issued
    is_credit = models.BooleanField(default=False)  # issued with an unpaid balance (deferred payment)
    business_date = models.DateField(db_index=True)
    issued_at = models.DateTimeField(auto_now_add=True)
    offline_ref = models.CharField(max_length=40, blank=True)        # OFF-<device>-<seq> printed while offline (D-013)
    offline_at = models.DateTimeField(null=True, blank=True)         # when the sale really happened
    issued_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    discount_approved_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    coupon = models.ForeignKey("loyalty.Coupon", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    points_redeemed = models.PositiveIntegerField(default=0)
    note = models.CharField(max_length=300, blank=True)      # printed on the receipt
    # tip for the staff, collected with the payment; not revenue (§6.3) → TIPS_PAYABLE
    tip = models.DecimalField(**MONEY, default=0)
    tip_staff = models.ForeignKey("staff.StaffMember", on_delete=models.PROTECT, null=True, blank=True, related_name="+")

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="uniq_invoice_tenant_id"),
            models.UniqueConstraint(fields=["tenant", "number"], name="uniq_invoice_number"),
            models.CheckConstraint(condition=Q(total=F("subtotal") - F("discount_total")), name="invoice_total_math"),
            models.CheckConstraint(condition=Q(total__gte=0) & Q(discount_total__gte=0), name="invoice_non_negative"),
        ]


class InvoiceLine(TenantScopedModel):
    class Kind(models.TextChoices):
        SERVICE = "service"
        PRODUCT = "product"
        PACKAGE = "package"      # a package sold (prepaid sessions)
        GIFTCARD = "giftcard"    # a gift card sold: money owed in goods, not revenue

    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="lines")
    kind = models.CharField(max_length=8, choices=Kind.choices, default=Kind.SERVICE)
    service = models.ForeignKey("catalog.Service", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    product = models.ForeignKey("inventory.Product", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    package_plan = models.ForeignKey("loyalty.PackagePlan", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    # a service paid by a customer's package: line_total is 0 and revenue comes from the package liability
    redeemed_package = models.ForeignKey("loyalty.CustomerPackage", on_delete=models.PROTECT, null=True, blank=True, related_name="redemptions")
    unit_cost = models.DecimalField(max_digits=18, decimal_places=6, default=0)  # product cost at sale (average)
    staff = models.ForeignKey("staff.StaffMember", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    name_ar = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120, blank=True)
    qty = models.DecimalField(max_digits=12, decimal_places=3)      # in the unit it was sold in
    unit_name = models.CharField(max_length=40, blank=True)         # empty = the product's own unit
    unit_factor = models.DecimalField(max_digits=12, decimal_places=3, default=1)   # stock units in one sold unit
    price_rule = models.JSONField(default=dict, blank=True)         # why this price: the rule the pricing engine applied
    promotions = models.JSONField(default=list, blank=True)         # [{"id", "name_ar", "name_en", "amount"}] offers inside `discount`
    components = models.JSONField(default=list, blank=True)         # a bundle: what left the stock, and at what cost
    batches = models.JSONField(default=list, blank=True)            # [{"id", "number", "expires_on", "qty"}] taken from the shelf
    serials = models.JSONField(default=list, blank=True)            # [{"id", "serial", "serial2", "warranty_until"}]
    unit_price = models.DecimalField(**MONEY)
    discount = models.DecimalField(**MONEY)
    line_total = models.DecimalField(**MONEY)
    tax_code = models.CharField(max_length=12, blank=True)          # the rate in force when it was sold; empty = no tax applied
    tax_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    tax = models.DecimalField(**MONEY, default=0)                   # inside line_total

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="uniq_invline_tenant_id"),
            models.CheckConstraint(condition=Q(qty__gt=0) & Q(unit_factor__gt=0), name="invline_qty_positive"),
            models.CheckConstraint(name="invline_kind_target", condition=(
                Q(kind="service", service__isnull=False, product__isnull=True, package_plan__isnull=True)
                | Q(kind="product", product__isnull=False, service__isnull=True, package_plan__isnull=True)
                | Q(kind="giftcard", service__isnull=True, product__isnull=True, package_plan__isnull=True)
                | Q(kind="package", package_plan__isnull=False, product__isnull=True))),
            models.CheckConstraint(condition=Q(line_total=Round(F("qty") * F("unit_price"), precision=3) - F("discount")), name="invline_math"),
            models.CheckConstraint(condition=Q(discount__gte=0) & Q(line_total__gte=0), name="invline_non_negative"),
            models.CheckConstraint(condition=Q(tax__gte=0) & Q(tax__lte=F("line_total")), name="invline_tax_inside"),
        ]

    @property
    def base_qty(self):
        """What left the shelf, in stock units. `unit_cost` is the cost of one of them."""
        return (self.qty * self.unit_factor).quantize(QTY3, ROUND_HALF_UP)


class CreditNote(TenantScopedModel):
    """A return against an issued invoice (partial or full). Approved by someone with pos.return."""
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="credit_notes")
    number = models.CharField(max_length=24)
    reason = models.CharField(max_length=300)
    total = models.DecimalField(**MONEY)
    business_date = models.DateField()
    issued_at = models.DateTimeField(auto_now_add=True)
    issued_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")   # the manager whose card allowed it
    cash_session = models.ForeignKey(CashSession, on_delete=models.PROTECT, null=True, blank=True, related_name="+")   # the shift it was made in

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="uniq_creditnote_tenant_id"),
            models.UniqueConstraint(fields=["tenant", "number"], name="uniq_creditnote_number"),
            models.CheckConstraint(condition=Q(total__gt=0), name="creditnote_positive"),
        ]


class CreditNoteLine(TenantScopedModel):
    credit_note = models.ForeignKey(CreditNote, on_delete=models.PROTECT, related_name="lines")
    invoice_line = models.ForeignKey(InvoiceLine, on_delete=models.PROTECT, related_name="credit_lines")
    amount = models.DecimalField(**MONEY)
    tax = models.DecimalField(**MONEY, default=0)        # inside amount
    restock_qty = models.DecimalField(max_digits=12, decimal_places=3, default=0)  # products returned in sellable condition

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0) & Q(restock_qty__gte=0), name="cnline_positive")]


class BadDebt(TenantScopedModel):
    """What a customer will not pay of one invoice, written off as an expense. The sale stays as it was. Never edited: money that
    comes in later, goods that come back and a cancellation are rows of BadDebtBack."""
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="bad_debts")
    number = models.CharField(max_length=24)
    amount = models.DecimalField(**MONEY)
    reason = models.CharField(max_length=300)
    business_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="uniq_baddebt_tenant_id"),
            models.UniqueConstraint(fields=["tenant", "number"], name="uniq_baddebt_number"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="baddebt_positive"),
        ]


class BadDebtBack(TenantScopedModel):
    """Part of a write-off that is owed again, because it was paid, the goods came back, or the write-off was a mistake."""
    class Kind(models.TextChoices):
        RECOVERED = "recovered"
        RETURNED = "returned"
        CANCELLED = "cancelled"

    bad_debt = models.ForeignKey(BadDebt, on_delete=models.PROTECT, related_name="backs")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    amount = models.DecimalField(**MONEY)
    payment = models.ForeignKey("pos.Payment", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    credit_note = models.ForeignKey(CreditNote, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    reason = models.CharField(max_length=300, blank=True, default="")
    business_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["bad_debt"], condition=Q(kind="cancelled"), name="uniq_baddebt_cancelled"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="baddebtback_positive"),
            models.CheckConstraint(name="baddebtback_document", condition=(
                Q(kind="recovered", payment__isnull=False, credit_note__isnull=True) | Q(kind="returned", payment__isnull=True, credit_note__isnull=False)
                | (Q(kind="cancelled", payment__isnull=True, credit_note__isnull=True) & ~Q(reason="")))),
        ]


class PaymentMethod(TenantScopedModel):
    """A payment method the salon adds itself (e.g. Tabby, Deema, a delivery app). Money taken with it is owed by
    that provider until it settles: it goes to the 'other payment methods' clearing account."""
    name_ar = models.CharField(max_length=40)
    name_en = models.CharField(max_length=40, blank=True)
    needs_reference = models.BooleanField(default=False)   # ask the cashier for a transaction number
    is_active = models.BooleanField(default=True)
    sort = models.PositiveSmallIntegerField(default=0)

    class Meta(TenantScopedModel.Meta):
        ordering = ["sort", "id"]
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_paymethod_tenant_id")]

    def __str__(self):
        return self.name_ar


class Payment(TenantScopedModel):
    """Money in (receipt) or out (refund) against an invoice. Cash always belongs to an open drawer session."""
    class Direction(models.TextChoices):
        IN = "in"
        OUT = "out"

    class Method(models.TextChoices):
        CASH = "cash"
        KNET = "knet"          # card terminal, not integrated: the cashier types the approval code
        TRANSFER = "transfer"  # bank transfer / link, confirmed manually
        ONLINE = "online"      # KlickPay payment link, confirmed by the gateway (D-017)
        DEPOSIT = "deposit"    # a booking deposit already paid online, applied at checkout
        STORE = "store"        # the customer's store credit, or goods given back in an exchange
        GIFT = "gift"          # a gift card
        CUSTOM = "custom"      # one of the salon's own methods (custom_method)

    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="payments")
    credit_note = models.ForeignKey(CreditNote, on_delete=models.PROTECT, null=True, blank=True, related_name="refunds")
    direction = models.CharField(max_length=3, choices=Direction.choices)
    method = models.CharField(max_length=8, choices=Method.choices)
    custom_method = models.ForeignKey(PaymentMethod, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    amount = models.DecimalField(**MONEY)       # the money that moved: for cash, what entered or left the drawer
    rounding = models.DecimalField(**MONEY, default=Decimal("0"), db_default=Decimal("0"))    # part of `amount` that is cash rounding, signed
    reference = models.CharField(max_length=60, blank=True)
    cash_session = models.ForeignKey(CashSession, on_delete=models.PROTECT, null=True, blank=True, related_name="payments")
    business_date = models.DateField()
    received_at = models.DateTimeField(auto_now_add=True)
    received_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="uniq_payment_tenant_id"),
            # zero only for the last fils of a refund that rounding never took: no cash moves, the invoice closes
            models.CheckConstraint(condition=Q(amount__gt=0) | Q(amount=0, direction="out", rounding__lt=0), name="payment_positive"),
            models.CheckConstraint(condition=Q(rounding=0) | Q(method="cash", rounding__gt=Decimal("-0.005"), rounding__lt=Decimal("0.005")), name="rounding_cash_only"),
            models.CheckConstraint(condition=~Q(method="cash") | Q(cash_session__isnull=False), name="cash_needs_session"),
            # KNET may come without an approval number when the salon turned it off (SalonSettings.knet_reference)
            models.CheckConstraint(condition=Q(method__in=["cash", "knet", "custom"]) | ~Q(reference=""), name="noncash_needs_reference"),
            models.CheckConstraint(condition=Q(method="custom", custom_method__isnull=False) | Q(~Q(method="custom"), custom_method__isnull=True),
                                   name="custom_method_iff_custom"),
        ]

    @property
    def settled(self):
        """What it pays (or gives back) of the invoice."""
        return self.amount - self.rounding

    @property
    def method_key(self) -> str:
        """How reports group it: the method, or custom:<id> for a salon's own method."""
        return f"custom:{self.custom_method_id}" if self.method == "custom" else self.method


class PosDevice(TenantScopedModel):
    """A browser registered for offline selling. The secret signs every offline receipt (HMAC-SHA256)."""
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    register = models.ForeignKey(Register, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    name = models.CharField(max_length=60)
    secret = models.CharField(max_length=64)
    registered_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    is_active = models.BooleanField(default=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_posdevice_tenant_id")]


class OfflineSale(TenantScopedModel):
    """A receipt made without internet, kept exactly as received, and what became of it (D-013)."""
    class Status(models.TextChoices):
        SYNCED = "synced"        # posted, nothing to look at
        REVIEW = "review"        # posted, but something differed (price, coupon, points…) — a manager must acknowledge
        CONFLICT = "conflict"    # could not be posted (stock, closed period…) — fix and retry

    device = models.ForeignKey(PosDevice, on_delete=models.PROTECT, related_name="sales")
    uuid = models.UUIDField()
    seq = models.PositiveIntegerField()
    created_at_client = models.DateTimeField()
    payload = models.JSONField()
    signature = models.CharField(max_length=64)
    status = models.CharField(max_length=8, choices=Status.choices)
    flags = models.JSONField(default=list)
    error = models.CharField(max_length=60, blank=True)
    invoice = models.OneToOneField(Invoice, null=True, blank=True, on_delete=models.PROTECT, related_name="offline_sale")
    cashier = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    received_at = models.DateTimeField(auto_now_add=True)
    reviewed_by = models.ForeignKey("identity.User", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_offlinesale_tenant_id"),
                       models.UniqueConstraint(fields=["tenant", "uuid"], name="uniq_offline_sale_uuid"),
                       models.UniqueConstraint(fields=["device", "seq"], name="uniq_offline_sale_seq")]
        ordering = ["device_id", "seq"]


class LateCash(TenantScopedModel):
    """The cash of an offline sale received after its drawer was counted, taken off the drawer once (services/late_cash.py)."""
    class Status(models.TextChoices):
        PENDING = "pending"      # nothing says the count had it: a second person approves
        MATCHED = "matched"      # the shift's overage covered it: posted by itself
        APPROVED = "approved"

    sale = models.OneToOneField(OfflineSale, on_delete=models.PROTECT, related_name="late_cash")
    session = models.ForeignKey(CashSession, on_delete=models.PROTECT, related_name="late_cash")
    amount = models.DecimalField(**MONEY)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    posted_on = models.DateField(null=True, blank=True)      # accounting date of its entry
    posted_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey("identity.User", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="latecash_amount_gt_0")]


class InstallmentPlan(TenantScopedModel):
    """An unpaid invoice balance split into dated instalments. No interest and no fees: it only schedules what is owed
    and reminds the customer. Payments are ordinary invoice payments; they settle the instalments oldest first."""
    invoice = models.OneToOneField(Invoice, on_delete=models.PROTECT, related_name="installment_plan")
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="+")
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Installment(TenantScopedModel):
    plan = models.ForeignKey(InstallmentPlan, on_delete=models.CASCADE, related_name="items")
    seq = models.PositiveSmallIntegerField()
    due_date = models.DateField(db_index=True)
    amount = models.DecimalField(**MONEY)

    class Meta(TenantScopedModel.Meta):
        ordering = ["seq"]
        constraints = [models.UniqueConstraint(fields=["plan", "seq"], name="uniq_installment_seq"),
                       models.CheckConstraint(condition=Q(amount__gt=0), name="installment_amount_positive")]


class StoreCreditEntry(TenantScopedModel):
    """What the shop owes a customer in goods: one row per change, never edited. The balance is the sum, per legal entity,
    and it equals the CUSTOMER_WALLET account."""
    legal_entity = models.ForeignKey("tenancy.LegalEntity", on_delete=models.PROTECT, related_name="+")
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="store_credit")
    amount = models.DecimalField(**MONEY)       # + given, - used
    payment = models.OneToOneField(Payment, on_delete=models.PROTECT, null=True, blank=True, related_name="store_credit_entry")
    note = models.CharField(max_length=80, blank=True)      # why, when no payment moved it (two customers joined)
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["id"]
        constraints = [models.CheckConstraint(condition=~Q(amount=0), name="storecredit_not_zero"),
                       models.CheckConstraint(condition=Q(payment__isnull=False) | ~Q(note=""), name="storecredit_has_reason")]


class GiftCard(TenantScopedModel):
    """Whoever holds the code can spend it, so the code itself is readable for a day only; after that its hash and last four characters remain.
    The balance is the sum of its entries, and all balances together equal the GIFT_CARDS account."""
    class Status(models.TextChoices):
        ACTIVE = "active"
        BLOCKED = "blocked"      # lost or under question; can be opened again
        VOID = "void"            # returned, or replaced by another card

    legal_entity = models.ForeignKey("tenancy.LegalEntity", on_delete=models.PROTECT, related_name="+")
    code_hash = models.CharField(max_length=64)
    last4 = models.CharField(max_length=4)
    code_enc = models.TextField(blank=True)           # encrypted, emptied after a day (gift_cards.forget_codes)
    digital = models.BooleanField(default=True)       # False: a printed card with its own number
    amount = models.DecimalField(**MONEY)             # what it was sold for
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.ACTIVE)
    expires_on = models.DateField(null=True, blank=True)     # last day it can be spent
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, null=True, blank=True, related_name="gift_cards")
    recipient = models.CharField(max_length=120, blank=True)
    message = models.CharField(max_length=300, blank=True)
    sold_on_line = models.OneToOneField(InvoiceLine, on_delete=models.PROTECT, null=True, blank=True, related_name="gift_card")
    replaces = models.OneToOneField("self", on_delete=models.PROTECT, null=True, blank=True, related_name="replaced_by")
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_giftcard_tenant_id"),
                       models.UniqueConstraint(fields=["tenant", "code_hash"], name="uniq_giftcard_code"),
                       models.CheckConstraint(condition=Q(amount__gt=0), name="giftcard_positive"),
                       models.CheckConstraint(condition=Q(sold_on_line__isnull=False) | Q(replaces__isnull=False), name="giftcard_has_origin")]


class GiftCardEntry(TenantScopedModel):
    """One change of a card's balance, never edited."""
    class Kind(models.TextChoices):
        SOLD = "sold"
        SPENT = "spent"
        REFUND = "refund"       # goods paid with it came back
        RETURNED = "returned"   # the card itself was returned unused
        MOVED = "moved"         # to or from the card that replaced it

    card = models.ForeignKey(GiftCard, on_delete=models.PROTECT, related_name="entries")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    amount = models.DecimalField(**MONEY)
    payment = models.OneToOneField(Payment, on_delete=models.PROTECT, null=True, blank=True, related_name="gift_entry")
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["id"]
        constraints = [models.CheckConstraint(condition=~Q(amount=0), name="giftentry_not_zero")]


class HeldSale(TenantScopedModel):
    """A cart put aside at the till. Not a document: prices are worked out again when it comes back."""
    class Status(models.TextChoices):
        HELD = "held"
        RESUMED = "resumed"
        CANCELLED = "cancelled"

    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    label = models.CharField(max_length=60, blank=True)
    cart = models.JSONField()
    total = models.DecimalField(**MONEY, default=0)
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.HELD)
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    ended_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    ended_at = models.DateTimeField(null=True, blank=True)


class Quotation(TenantScopedModel):
    """Prices promised to a customer until a date. Selling it charges exactly these prices; it posts nothing before that."""
    class Status(models.TextChoices):
        OPEN = "open"
        SOLD = "sold"
        CANCELLED = "cancelled"

    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=24)
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    customer_name = models.CharField(max_length=120, blank=True)     # someone without an account
    note = models.CharField(max_length=300, blank=True)
    valid_until = models.DateField()
    lines = models.JSONField()      # [{product_id, unit_id, name_ar, name_en, unit_name, qty, unit_price, discount, total}]
    subtotal = models.DecimalField(**MONEY)
    discount_total = models.DecimalField(**MONEY)
    total = models.DecimalField(**MONEY)
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.OPEN)
    approved_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")   # of a discount over the limit
    invoice = models.OneToOneField(Invoice, on_delete=models.PROTECT, null=True, blank=True, related_name="quotation")
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "number"], name="uniq_quotation_number")]


class PosDisplay(TenantScopedModel):
    """A screen turned to the customer. Its link is the only key, and only the hash of it is kept."""
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    register = models.ForeignKey(Register, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    name = models.CharField(max_length=60)
    token_hash = models.CharField(max_length=64, unique=True)
    is_active = models.BooleanField(default=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class HardwareDevice(TenantScopedModel):
    """A printer, scale or scanner of a register (or of the whole branch), and how the till reaches it."""
    class Kind(models.TextChoices):
        RECEIPT = "receipt"
        LABEL = "label"
        SCALE = "scale"
        SCANNER = "scanner"

    class Link(models.TextChoices):
        DIALOG = "dialog"        # the browser's print window
        APP = "app"              # the Qassa tablet app's own printer
        SERIAL = "serial"        # Web Serial: a COM port, or a Bluetooth printer paired as one
        USB = "usb"              # WebUSB
        BRIDGE = "bridge"        # the small Qassa program on the shop's computer
        KEYBOARD = "keyboard"    # a scanner that types

    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    register = models.ForeignKey(Register, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    name = models.CharField(max_length=60)
    kind = models.CharField(max_length=8, choices=Kind.choices)
    link = models.CharField(max_length=8, choices=Link.choices)
    settings = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_hardwaredevice_tenant_id")]


class DeviceEvent(TenantScopedModel):
    """What a device did: tests and failures, for whoever has to find out why the printer is silent."""
    device = models.ForeignKey(HardwareDevice, on_delete=models.CASCADE, related_name="events")
    action = models.CharField(max_length=12)
    ok = models.BooleanField()
    detail = models.CharField(max_length=200, blank=True)
    user = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-id"]
