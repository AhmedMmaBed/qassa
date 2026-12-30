"""One WhatsApp number per company (D-002), and a log of every message attempt (content of login codes is never
stored)."""
from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.tenancy.scoping import TenantScopedModel


class WhatsAppChannel(TenantScopedModel):
    class State(models.TextChoices):
        NEW = "new"                # instance not created yet
        CONNECTING = "connecting"  # waiting for the QR to be scanned
        OPEN = "open"              # connected, can send
        CLOSE = "close"            # disconnected / logged out

    instance_name = models.CharField(max_length=80, unique=True)
    state = models.CharField(max_length=12, choices=State.choices, default=State.NEW)
    phone = models.CharField(max_length=20, blank=True)  # the connected number, when known
    checked_at = models.DateTimeField(null=True, blank=True)
    connected_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant"], name="one_whatsapp_channel_per_tenant")]


class PlatformNumber(models.Model):
    """One of the platform's own numbers (notifications/numbers.py). No company owns it, so it is not tenant data."""
    class Purpose(models.TextChoices):
        CODES = "codes"      # sign-in codes, invitations, notices to the team: used in turn
        CHAT = "chat"        # the site's visitors: only one

    label = models.CharField(max_length=60)
    purpose = models.CharField(max_length=8, choices=Purpose.choices, default=Purpose.CODES)
    is_active = models.BooleanField(default=True)
    per_day = models.PositiveIntegerField(default=200)
    instance_name = models.CharField(max_length=80, unique=True)
    state = models.CharField(max_length=12, choices=WhatsAppChannel.State.choices, default=WhatsAppChannel.State.NEW)
    phone = models.CharField(max_length=20, blank=True)
    approved_phone = models.CharField(max_length=20, blank=True)    # the one linked on a superuser's word: any other is not used
    link_until = models.DateTimeField(null=True, blank=True)        # a superuser asked to link: the phone that comes before this is approved
    checked_at = models.DateTimeField(null=True, blank=True)
    connected_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["purpose"], condition=models.Q(purpose="chat"), name="one_platform_chat_number")]


class WhatsAppMessage(TenantScopedModel):
    class Status(models.TextChoices):
        SENT = "sent"
        FAILED = "failed"

    to = models.CharField(max_length=20)
    kind = models.CharField(max_length=30)       # otp, booking.confirmed, receipt …
    preview = models.CharField(max_length=160, blank=True)  # empty for login codes
    status = models.CharField(max_length=8, choices=Status.choices)
    error = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)


class MessagingSettings(TenantScopedModel):
    """Which automatic service messages a salon sends from its own WhatsApp number (D-012).
    Only to customers with whatsapp_opt_in; never marketing."""
    booking_confirmation = models.BooleanField(default=True)
    reminder = models.BooleanField(default=True)
    reminder_hours = models.PositiveSmallIntegerField(default=3)
    receipt = models.BooleanField(default=False)
    feedback = models.BooleanField(default=False)          # rating link ~2 hours after a paid visit
    google_review_url = models.URLField(blank=True)        # happy customers (4–5 stars) are invited to review here
    # marketing: only to customers with marketing_opt_in as well as whatsapp_opt_in
    winback = models.BooleanField(default=False)
    winback_days = models.PositiveSmallIntegerField(default=45)
    winback_coupon = models.CharField(max_length=30, blank=True)
    # instalment reminders (a service message about money owed: WhatsApp consent is enough)
    installment_reminder = models.BooleanField(default=True)
    installment_days_before = models.PositiveSmallIntegerField(default=2)
    rebook = models.BooleanField(default=False)   # "time for the next cut" on each service's rebook_days (marketing consent)
    # the receipt message's wording, per language; blank = the built-in text. Placeholders: see auto.RECEIPT_FIELDS
    receipt_template_ar = models.TextField(blank=True, max_length=1000)
    receipt_template_en = models.TextField(blank=True, max_length=1000)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant"], name="uniq_messaging_settings"),
                       models.CheckConstraint(condition=models.Q(reminder_hours__gte=1) & models.Q(reminder_hours__lte=48),
                                              name="reminder_hours_range"),
                       models.CheckConstraint(condition=models.Q(winback_days__gte=14) & models.Q(winback_days__lte=365),
                                              name="winback_days_range"),
                       models.CheckConstraint(condition=models.Q(installment_days_before__lte=14), name="installment_days_before_range")]


class Feedback(TenantScopedModel):
    """One rating request per invoice; the link carries an unguessable token and works until rated."""
    invoice = models.OneToOneField("pos.Invoice", on_delete=models.PROTECT, related_name="+")
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="+")
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    token = models.CharField(max_length=32, unique=True)
    rating = models.PositiveSmallIntegerField(null=True, blank=True)
    comment = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    rated_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(condition=models.Q(rating__isnull=True) | (models.Q(rating__gte=1) & models.Q(rating__lte=5)),
                                              name="feedback_rating_1_5")]
        indexes = [models.Index(fields=["tenant", "rated_at"])]


class Alert(TenantScopedModel):
    """Something in the company that someone should know about, for the management app (notifications/alerts.py). Never an amount of money
    and never a customer's name: it may end up on a locked phone. Who sees it is decided when it is read, from what they may do then."""
    kind = models.CharField(max_length=30)
    severity = models.CharField(max_length=8, choices=[("info", "Info"), ("action", "Action"), ("urgent", "Urgent")])
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    place = models.BigIntegerField(null=True, blank=True)       # the warehouse it is about, 0 for the shop floor; empty: no place in particular
    member = models.ForeignKey("tenancy.Membership", on_delete=models.CASCADE, null=True, blank=True, related_name="+")   # for this person alone
    by_user_ids = ArrayField(models.BigIntegerField(), default=list, blank=True)   # who wrote it: they are not told about their own work
    object_id = models.BigIntegerField(null=True, blank=True)
    data = models.JSONField(default=dict)                       # number, count, date
    dedupe_key = models.CharField(max_length=120)
    created_at = models.DateTimeField(auto_now_add=True)
    settled_at = models.DateTimeField(null=True, blank=True)    # decided or done meanwhile

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_alert_tenant_id"),
                       models.UniqueConstraint(fields=["tenant", "dedupe_key"], name="uniq_alert_dedupe")]
        indexes = [models.Index(fields=["tenant", "-created_at"], name="alert_recent"),
                   models.Index(fields=["kind"], condition=models.Q(settled_at__isnull=True), name="alert_open")]


class AlertRead(TenantScopedModel):
    alert = models.ForeignKey(Alert, on_delete=models.CASCADE, related_name="reads")
    user = models.ForeignKey("identity.User", on_delete=models.CASCADE, related_name="+")
    read_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["alert", "user"], name="uniq_alert_read")]


class AlertPreference(TenantScopedModel):
    user = models.ForeignKey("identity.User", on_delete=models.CASCADE, related_name="+")
    muted = ArrayField(models.CharField(max_length=30), default=list, blank=True)      # kinds this person does not want
    push = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "user"], name="uniq_alert_preference")]
