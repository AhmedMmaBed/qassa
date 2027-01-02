"""Online payments (D-017, D-026). Each salon is its own merchant at the payment company it chose: own credentials, own dashboard
there, own webhook. Which companies there are: services/gateways.py. For KlickPay the platform opens the merchant account on the salon's
behalf (KYC documents reviewed here) and enters the credentials; for the others the salon enters the keys of the account it has, and
the platform switches it on. The platform sets the commission it takes."""
import uuid

from django.db import models

from apps.tenancy.scoping import TenantScopedModel

MONEY = dict(max_digits=18, decimal_places=3)


def kyc_path(instance, filename):
    ext = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    return f"kyc/{instance.tenant_id}/{uuid.uuid4().hex}{ext}"


class GatewayAccount(TenantScopedModel):
    class Status(models.TextChoices):
        NOT_STARTED = "not_started"      # nothing uploaded yet
        COLLECTING = "collecting"        # uploading documents
        CONTRACT = "contract"            # KlickPay's contract sent to the salon: download, sign, upload it back
        UNDER_REVIEW = "under_review"    # submitted; platform is reviewing / KlickPay is opening the account
        NEEDS_CHANGES = "needs_changes"  # one or more documents missing or wrong
        ACTIVE = "active"                # credentials entered, payments allowed
        SUSPENDED = "suspended"

    class Env(models.TextChoices):
        STAGING = "staging"
        PRODUCTION = "production"

    provider = models.CharField(max_length=20, default="klickpay", db_default="klickpay")      # services/gateways.py
    chosen = models.BooleanField(default=True, db_default=True)      # the one new links are made with; the others only finish what they started
    status = models.CharField(max_length=14, choices=Status.choices, default=Status.NOT_STARTED)
    environment = models.CharField(max_length=10, choices=Env.choices, default=Env.STAGING)
    client_id = models.CharField(max_length=200, blank=True)
    client_secret_enc = models.TextField(blank=True)       # apps.core.secrets
    webhook_secret_enc = models.TextField(blank=True)
    webhook_token = models.CharField(max_length=40, unique=True, null=True, blank=True)  # path part of our webhook URL
    merchant_token = models.CharField(max_length=200, blank=True)  # KlickPay's id for the merchant, when known
    # what the platform takes from this salon's successful online payments
    commission_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    commission_fixed = models.DecimalField(**MONEY, default=0)      # per successful payment
    review_note = models.CharField(max_length=500, blank=True)
    # booking deposit (customer app), set by the salon
    deposit_mode = models.CharField(max_length=7, choices=[("off", "off"), ("fixed", "fixed"), ("percent", "percent")], default="off")
    deposit_value = models.DecimalField(**MONEY, default=0)          # KWD, or % of the booking price
    deposit_refund_hours = models.PositiveSmallIntegerField(default=24)  # cancel at least this long before: refunded; later or no-show: kept
    deposit_hold_minutes = models.PositiveSmallIntegerField(default=15)  # unpaid this long after booking: the booking is released
    contract_file = models.FileField(upload_to=kyc_path, max_length=200, blank=True)   # from KlickPay, uploaded by the platform
    contract_name = models.CharField(max_length=200, blank=True)
    contract_sent_at = models.DateTimeField(null=True, blank=True)
    sent_to_officer_at = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    activated_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_gatewayaccount_tenant_id"),
                       models.UniqueConstraint(fields=["tenant", "provider"], name="one_account_per_provider"),
                       models.UniqueConstraint(fields=["tenant"], condition=models.Q(chosen=True), name="one_chosen_gateway"),
                       models.CheckConstraint(condition=models.Q(commission_percent__gte=0) & models.Q(commission_percent__lte=100)
                                              & models.Q(commission_fixed__gte=0), name="gateway_commission_valid")]


class KycDocumentType(models.Model):
    """Platform-wide list of documents KlickPay asks for. Edited by the platform team (not per salon)."""
    class Stage(models.TextChoices):
        KYC = "kyc"            # uploaded by the salon to open the account
        CONTRACT = "contract"  # the signed KlickPay contract, after the platform sends the contract to sign

    code = models.SlugField(max_length=40, unique=True)
    stage = models.CharField(max_length=8, choices=Stage.choices, default=Stage.KYC)
    name_ar = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120)
    help_ar = models.CharField(max_length=300, blank=True)
    help_en = models.CharField(max_length=300, blank=True)
    required = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    sort = models.PositiveSmallIntegerField(default=0)


class KycDocument(TenantScopedModel):
    class Status(models.TextChoices):
        UPLOADED = "uploaded"
        ACCEPTED = "accepted"
        REJECTED = "rejected"    # the note says what is wrong; the salon uploads again

    doc_type = models.ForeignKey(KycDocumentType, on_delete=models.PROTECT, related_name="+")
    file = models.FileField(upload_to=kyc_path, max_length=200)
    original_name = models.CharField(max_length=200)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.UPLOADED)
    note = models.CharField(max_length=500, blank=True)
    uploaded_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    uploaded_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    is_current = models.BooleanField(default=True)   # a re-upload replaces the previous file for that type

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "doc_type"], condition=models.Q(is_current=True), name="one_current_kyc_doc")]


class KycAccessLink(TenantScopedModel):
    """A revocable, short-lived grant that lets KlickPay's external accounts officer open ONE KYC document
    without a platform login (F5). The URL carries only this row's opaque random token — not a signed blob —
    so a grant can be revoked before it expires and every opening is attributable to it. A WhatsApp/scanner
    link preview (GET/HEAD) only renders a confirmation page and consumes nothing; the document is streamed
    solely on the explicit POST confirmation, which is what `confirmed_at`/`views` record."""
    token = models.CharField(max_length=64, unique=True)
    doc = models.ForeignKey(KycDocument, on_delete=models.CASCADE, related_name="access_links")
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)   # first genuine (POST-confirmed) view
    views = models.PositiveIntegerField(default=0)

    class Meta(TenantScopedModel.Meta):
        indexes = [models.Index(fields=["token"])]

    def is_live(self, now) -> bool:
        return self.revoked_at is None and self.expires_at > now


class OnlinePayment(TenantScopedModel):
    class Status(models.TextChoices):
        CREATED = "created"      # link issued, nothing paid yet
        PAID = "paid"            # confirmed with /payments/status and recorded on the invoice
        DECLINED = "declined"
        FAILED = "failed"
        VOIDED = "voided"
        NEEDS_REVIEW = "review"  # paid at KlickPay but could not be applied (amount mismatch / invoice already settled)

    # money may still arrive: a declined card is tried again on the same link, a deposit is paid after its hold ended
    PAYABLE = (Status.CREATED, Status.DECLINED, Status.FAILED, Status.VOIDED)

    class Purpose(models.TextChoices):
        INVOICE = "invoice"
        DEPOSIT = "deposit"   # booking deposit from the customer app

    reference = models.CharField(max_length=40, unique=True)   # our transction_reference (KlickPay echoes it back)
    purpose = models.CharField(max_length=8, choices=Purpose.choices, default=Purpose.INVOICE)
    invoice = models.ForeignKey("pos.Invoice", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    appointment = models.ForeignKey("booking.Appointment", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    amount = models.DecimalField(**MONEY)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.CREATED)
    account = models.ForeignKey(GatewayAccount, on_delete=models.PROTECT, null=True, blank=True, related_name="+")   # empty: KlickPay's (old rows)
    gateway_id = models.CharField(max_length=200, blank=True, db_index=True)   # the payment's name at the payment company
    gateway_order = models.CharField(max_length=80, blank=True, db_default="")   # its order number there, when refunds need it
    payment_url = models.URLField(max_length=1000, blank=True)
    method = models.CharField(max_length=30, blank=True)       # as reported by KlickPay (KNET, CREDIT_DEBIT_CARD, ...)
    detail = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")  # empty: the customer (app)
    created_at = models.DateTimeField(auto_now_add=True)
    settled_at = models.DateTimeField(null=True, blank=True)
    payment = models.OneToOneField("pos.Payment", on_delete=models.PROTECT, null=True, blank=True, related_name="+")

    class Meta(TenantScopedModel.Meta):
        indexes = [models.Index(fields=["tenant", "status", "created_at"])]
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_onlinepayment_tenant_id"),
                       models.CheckConstraint(condition=(models.Q(purpose="invoice") & models.Q(invoice__isnull=False))
                                              | (models.Q(purpose="deposit") & models.Q(appointment__isnull=False)), name="online_payment_target")]


class OnlineRefund(TenantScopedModel):
    """Money sent back through KlickPay. Written as a refund (and posted) only when KlickPay reports success."""
    class Status(models.TextChoices):
        REQUESTED = "requested"
        SUCCESS = "success"
        PENDING_BALANCE = "pending"   # salon's KlickPay wallet too low: KlickPay retries once it is funded
        FAILED = "failed"

    online_payment = models.ForeignKey(OnlinePayment, on_delete=models.PROTECT, related_name="refunds")
    amount = models.DecimalField(**MONEY)
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.REQUESTED)
    refund_reference = models.CharField(max_length=80, blank=True, db_index=True)
    reason = models.CharField(max_length=200)
    detail = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    settled_at = models.DateTimeField(null=True, blank=True)
    payment = models.OneToOneField("pos.Payment", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    # Durable dedupe: a retried refund request with the same key returns the first refund instead of making another.
    idempotency_key = models.CharField(max_length=80, blank=True, default="")

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["online_payment", "idempotency_key"],
                                               condition=models.Q(idempotency_key__gt=""),
                                               name="uniq_refund_idempotency")]


class GatewayEvent(TenantScopedModel):
    """Every webhook delivery we accepted (signature verified), kept for audit and to ignore re-deliveries."""
    event_type = models.CharField(max_length=40)
    ref = models.CharField(max_length=80)   # payment / refund reference
    body = models.JSONField()
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "event_type", "ref"], name="uniq_gateway_event")]
