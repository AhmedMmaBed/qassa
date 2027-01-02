"""Platform subscription plans. Billing collection waits for the payment provider (deferred, see DECISIONS)."""
import uuid

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


def _price(**kw):
    return models.DecimalField(max_digits=18, decimal_places=3, validators=[MinValueValidator(0)], **kw)


class Plan(models.Model):
    class Business(models.TextChoices):
        SALON = "salon"
        SHOP = "shop"

    business = models.CharField(max_length=5, choices=Business.choices, default=Business.SALON)   # who it is offered to
    code = models.SlugField(max_length=30, unique=True)
    name_ar = models.CharField(max_length=60)
    name_en = models.CharField(max_length=60)
    monthly_price = models.DecimalField(max_digits=18, decimal_places=3)
    yearly_months = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(12)])   # months a year costs; 0 = monthly only
    # price a month of one more than the plan has; empty = not sold with this plan
    branch_price = _price(null=True, blank=True)
    register_price = _price(null=True, blank=True)
    pda_price = _price(null=True, blank=True)
    max_branches = models.PositiveSmallIntegerField()
    max_staff = models.PositiveSmallIntegerField()
    custom_domain = models.BooleanField(default=False)  # may serve its PWA on its own domain
    is_active = models.BooleanField(default=True)
    sort = models.PositiveSmallIntegerField(default=0)
    highlight = models.BooleanField(default=False)            # "most popular" on the pricing page
    features_ar = models.JSONField(default=list, blank=True)   # bullet lines on the pricing page
    features_en = models.JSONField(default=list, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(monthly_price__gte=0), name="plan_price_non_negative")]


class Subscription(models.Model):
    class Cycle(models.TextChoices):
        MONTHLY = "monthly"
        YEARLY = "yearly"

    tenant = models.OneToOneField("tenancy.Tenant", on_delete=models.CASCADE, related_name="subscription")
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT)
    started_on = models.DateField()
    current_period_end = models.DateField()
    cycle = models.CharField(max_length=7, choices=Cycle.choices, default=Cycle.MONTHLY)   # of the next invoice
    # bought on top of the plan, at the plan's price for each. Changed only by services/billing.py
    extra_branches = models.PositiveSmallIntegerField(default=0)
    extra_registers = models.PositiveSmallIntegerField(default=0)
    extra_pda = models.PositiveSmallIntegerField(default=0)
    # opened on the site by its owner: without a subscription it is read-only after the trial. Companies we open ourselves are never closed
    trial_closes = models.BooleanField(default=False, db_default=False)
    updated_at = models.DateTimeField(auto_now=True)


class TenantDomain(models.Model):
    """Host names that serve a company's customer PWA. A subdomain of the platform base domain is created at
    onboarding; a custom domain needs a plan that allows it and is activated by platform staff after DNS points
    to us (we terminate TLS and route). Platform-level table: resolved before any tenant context exists."""
    class Kind(models.TextChoices):
        SUBDOMAIN = "subdomain"
        CUSTOM = "custom"

    tenant = models.ForeignKey("tenancy.Tenant", on_delete=models.CASCADE, related_name="domains")
    host = models.CharField(max_length=253, unique=True)  # lower-case, no port
    kind = models.CharField(max_length=10, choices=Kind.choices)
    is_active = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    activated_at = models.DateTimeField(null=True, blank=True)


class PlatformInvoice(models.Model):
    """Subscription invoice from the platform to a company. One per tenant and period, and one for each thing added before the
    period ends; paid manually (bank / KNET outside the system) until an online payment provider is chosen (D-010)."""
    class Kind(models.TextChoices):
        PERIOD = "period"
        ADDED = "added"

    class Status(models.TextChoices):
        ISSUED = "issued"
        PAID = "paid"
        VOID = "void"

    tenant = models.ForeignKey("tenancy.Tenant", on_delete=models.PROTECT, related_name="platform_invoices")
    number = models.CharField(max_length=30, unique=True)
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT)
    period_start = models.DateField()
    period_end = models.DateField()
    kind = models.CharField(max_length=6, choices=Kind.choices, default=Kind.PERIOD)
    lines = models.JSONField(default=list, blank=True)     # what the amount is made of (services/billing.py); empty on older invoices
    amount = models.DecimalField(max_digits=18, decimal_places=3)
    due_on = models.DateField()
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.ISSUED)
    paid_at = models.DateTimeField(null=True, blank=True)
    paid_method = models.CharField(max_length=20, blank=True)
    paid_reference = models.CharField(max_length=80, blank=True)
    recorded_by = models.ForeignKey("identity.User", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["tenant", "period_start"], condition=models.Q(kind="period"), name="uniq_platform_invoice_period"),
                       models.CheckConstraint(condition=models.Q(amount__gte=0), name="platform_invoice_amount_gte_0")]
        ordering = ["-period_start", "-id"]


def shot_path(ticket, _name):
    """A name nobody can guess, in a folder the backup leaves out (deploy/backup/qassa_backup.py, NOT_COPIED)."""
    return f"support/{ticket.tenant_id}/{uuid.uuid4().hex}.jpg"


class SupportTicket(models.Model):
    class Status(models.TextChoices):
        OPEN = "open"          # waiting for the platform
        PENDING = "pending"    # waiting for the salon
        CLOSED = "closed"

    class Priority(models.TextChoices):
        LOW = "low"
        MID = "mid"
        HIGH = "high"

    tenant = models.ForeignKey("tenancy.Tenant", on_delete=models.CASCADE, related_name="tickets")
    subject = models.CharField(max_length=200)
    priority = models.CharField(max_length=4, choices=Priority.choices, default=Priority.MID)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.OPEN)
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    branch = models.ForeignKey("tenancy.Branch", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # from the help button: page, version, device, the check's result and the last errors as codes (services/tickets.py, DetailsIn).
    # Never free text, so no customer's data or password can be in it
    details = models.JSONField(default=dict, db_default={}, blank=True)
    shot = models.FileField(upload_to=shot_path, max_length=200, blank=True, default="", db_default="")      # a picture of the page (services/shots.py)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]


class TicketMessage(models.Model):
    ticket = models.ForeignKey(SupportTicket, on_delete=models.CASCADE, related_name="messages")
    author = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    from_platform = models.BooleanField(default=False)
    body = models.TextField(max_length=5000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]


class Lead(models.Model):
    """'Contact us' requests from the public site; platform staff open the account (D-010)."""
    class Status(models.TextChoices):
        NEW = "new"
        CONTACTED = "contacted"
        CONVERTED = "converted"
        REJECTED = "rejected"
        SUSPECT = "suspect"       # looks sent by a program: kept for a person to look at, and nobody is messaged

    class ContactMethod(models.TextChoices):
        PHONE = "phone"
        WHATSAPP = "whatsapp"
        EMAIL = "email"

    INDUSTRIES = ("salon_men", "salon_women", "salon_kids", "retail", "supermarket", "restaurant", "wholesale", "other")
    PRODUCTS = ("pos", "inventory", "accounting", "loyalty", "analytics", "business", "stock")

    salon_name = models.CharField(max_length=120)
    contact_name = models.CharField(max_length=120)
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True)
    business_type = models.CharField(max_length=8, default="kids")
    branches = models.PositiveSmallIntegerField(default=1)
    plan_code = models.CharField(max_length=30, blank=True)
    city = models.CharField(max_length=60, blank=True)
    message = models.TextField(max_length=2000, blank=True)
    industry = models.CharField(max_length=20, blank=True)          # one of INDUSTRIES; "" on requests older than KUW1
    product = models.CharField(max_length=20, blank=True)           # one of PRODUCTS; "" = the whole platform
    current_system = models.CharField(max_length=80, blank=True)
    contact_method = models.CharField(max_length=10, choices=ContactMethod.choices, blank=True)
    language = models.CharField(max_length=2, blank=True)           # of the page they wrote from: call them in it
    # where the request came from; listed in the privacy policy (frontend/public/legal/privacy.html)
    source_page = models.CharField(max_length=200, blank=True)       # page of the form, or the blog article before it
    source_referrer = models.CharField(max_length=100, blank=True)   # name of the site the visitor came from
    source_campaign = models.CharField(max_length=160, blank=True)   # utm_source / utm_medium / utm_campaign
    source_landing = models.CharField(max_length=200, blank=True)    # first page of the visit
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.NEW)
    notes = models.TextField(blank=True)
    tenant = models.ForeignKey("tenancy.Tenant", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")   # they opened it themselves on the site
    ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]


class SupportAccess(models.Model):
    """Time-limited access to one tenant, with a written reason: a platform staff member's is read-only (view); the platform
    accountant's may also correct the books (books)."""
    class Kind(models.TextChoices):
        VIEW = "view", "Read-only"
        BOOKS = "books", "Accounts"

    staff = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    tenant = models.ForeignKey("tenancy.Tenant", on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=5, choices=Kind.choices, default=Kind.VIEW)
    reason = models.CharField(max_length=300)
    started_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)


class PlatformSettings(models.Model):
    """Single row: what the public site shows and the trial length (reference v-p-set). Edited by platform staff."""
    support_email = models.EmailField(blank=True)
    sales_whatsapp = models.CharField(max_length=20, blank=True)
    lead_numbers = models.JSONField(default=list, db_default=[], blank=True)   # more WhatsApp numbers told about each request from the site; never shown in public
    support_numbers = models.JSONField(default=list, db_default=[], blank=True)   # WhatsApp numbers told about each support ticket; none = the sales number
    # conversations on the platform's WhatsApp number (services/site_chat.py)
    chat_on = models.BooleanField(default=False, db_default=False)
    chat_number = models.CharField(max_length=20, blank=True, db_default="")       # that number itself, learned from the gateway
    chat_facts = models.TextField(max_length=6000, blank=True, db_default="")      # what the suggested replies may say beside the public prices
    headline_ar = models.CharField(max_length=200, blank=True)
    headline_en = models.CharField(max_length=200, blank=True)
    sub_ar = models.CharField(max_length=400, blank=True)
    sub_en = models.CharField(max_length=400, blank=True)
    trial_days = models.PositiveSmallIntegerField(default=30)
    klickpay_officer_whatsapp = models.CharField(max_length=20, blank=True)   # KlickPay's accounts officer: receives salons' documents
    # sales above this take no cash at all, not even part of it (Kuwait: KWD 10 for salons, decisions 32 and 220 of 2026). 0 = no limit
    cash_limit = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    signup_open = models.BooleanField(default=False, db_default=False)          # owners may open a company themselves on the site
    signup_daily_limit = models.PositiveSmallIntegerField(default=20, db_default=20)
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(id=1)
        return obj


class SignUp(models.Model):
    """An owner opening a company on the site (services/signup.py). Found only by the secret given to their browser, never by number
    or phone. One that is not finished is deleted after a week (the privacy policy says so)."""
    secret_hash = models.CharField(max_length=64, unique=True)
    phone = models.CharField(max_length=20)
    full_name = models.CharField(max_length=120)
    business_name = models.CharField(max_length=120)
    activity = models.CharField(max_length=40)
    email = models.EmailField(blank=True)                    # as typed: nobody proved it, so it signs nobody in
    wanted_name = models.CharField(max_length=40, blank=True)   # of the company's address; given by our team, not by this form
    branch_name = models.CharField(max_length=120, blank=True, default="", db_default="")
    tools_off = models.JSONField(default=list, blank=True, db_default=[])    # of services/signup.py TOOLS: what the owner does not want to start with
    language = models.CharField(max_length=2, default="ar")
    terms_version = models.CharField(max_length=10)
    ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    phone_proven_at = models.DateTimeField(null=True, blank=True)
    tenant = models.OneToOneField("tenancy.Tenant", null=True, blank=True, on_delete=models.CASCADE, related_name="signup")
    completed_at = models.DateTimeField(null=True, blank=True)


class SignUpCode(models.Model):
    """A code sent for a sign-up, written before it is sent so that every attempt counts towards the limits. Hash only."""
    signup = models.ForeignKey(SignUp, on_delete=models.CASCADE, related_name="codes")
    phone = models.CharField(max_length=20, db_index=True)
    code_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    consumed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)


class SiteChat(models.Model):
    """One person writing to the platform's own WhatsApp number (not a salon's customer)."""
    phone = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=80, blank=True)              # as they call themselves on WhatsApp
    next_at = models.DateTimeField(null=True, blank=True, db_index=True)   # when to tell the team; empty = nothing waiting
    last_at = models.DateTimeField(default=timezone.now, db_index=True)


class SiteChatMessage(models.Model):
    class Kind(models.TextChoices):
        TEXT = "text", "نص"
        AUDIO = "audio", "رسالة صوتية"
        IMAGE = "image", "صورة"
        VIDEO = "video", "فيديو"
        FILE = "file", "ملف"
        OTHER = "other", "مرفق"

    chat = models.ForeignKey(SiteChat, on_delete=models.CASCADE, related_name="messages")
    wa_id = models.CharField(max_length=100, unique=True, null=True)
    incoming = models.BooleanField()
    kind = models.CharField(max_length=8, choices=Kind.choices, default=Kind.TEXT)
    body = models.TextField(blank=True)
    draft = models.TextField(blank=True)                            # the suggested reply; sent only when a person says so
    asked_at = models.DateTimeField(null=True, blank=True, db_index=True)   # when Claude was asked, for the limit on paid calls
    answered = models.BooleanField(default=False)
    by = models.CharField(max_length=20, blank=True)                # the team's number that answered
    created_at = models.DateTimeField(auto_now_add=True)


class SiteChatAlert(models.Model):
    """A visitor's message as shown to one of the team: replying to it answers that visitor."""
    message = models.ForeignKey(SiteChatMessage, on_delete=models.CASCADE, related_name="alerts")
    to = models.CharField(max_length=20)
    wa_id = models.CharField(max_length=100, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
