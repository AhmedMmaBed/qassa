"""Orders of the online shop. An order holds goods on the shelf and nothing more: no accounting entry, no sale. The sale is the ordinary
invoice, written when the goods leave the shop (services/work.py)."""
import secrets

from django.db import models
from django.db.models import F, Q

from apps.tenancy.scoping import TenantScopedModel

MONEY = dict(max_digits=18, decimal_places=3)


def new_token() -> str:
    return secrets.token_urlsafe(24)


class DeliveryZone(TenantScopedModel):
    """Where the shop itself delivers, and for how much. An order keeps its own copy, so a zone may change or go at any time."""
    name_ar = models.CharField(max_length=80)
    name_en = models.CharField(max_length=80, blank=True)
    price = models.DecimalField(**MONEY)
    minimum = models.DecimalField(**MONEY, default=0)                    # goods worth less are not delivered there
    free_from = models.DecimalField(**MONEY, null=True, blank=True)      # goods worth this or more: no charge
    is_active = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "name_ar"], name="uniq_zone_name"),
                       models.CheckConstraint(condition=Q(price__gte=0) & Q(minimum__gte=0) & (Q(free_from__isnull=True) | Q(free_from__gte=0)), name="zone_amounts")]


class Slot(TenantScopedModel):
    """A time of the week the shop delivers in. Once there is one, a delivery needs a chosen day and time. An order keeps its own copy."""
    days = models.JSONField(default=list)            # 0 Monday … 6 Sunday
    start = models.TimeField()
    end = models.TimeField()
    most = models.PositiveSmallIntegerField(null=True, blank=True)       # orders in one day's slot; empty = no limit
    is_active = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(condition=Q(end__gt=F("start")), name="slot_times"), models.UniqueConstraint(fields=["tenant", "start", "end"], name="uniq_slot_times")]


class TradeKey(TenantScopedModel):
    """A trade customer's own link into the shop: it shows the prices of that customer. Only the hash of it is kept; deleting the row ends it."""
    customer = models.OneToOneField("customers.Customer", on_delete=models.CASCADE, related_name="+")
    token_hash = models.CharField(max_length=64, unique=True)
    created_by = models.ForeignKey("identity.User", on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        pass


class QuoteRequest(TenantScopedModel):
    """A visitor asks what these goods would cost. It holds nothing; the answer is an ordinary quotation (apps/pos), or a call."""
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    attempt = models.UUIDField()
    name = models.CharField(max_length=80)
    phone = models.CharField(max_length=16)
    note = models.CharField(max_length=300, blank=True)
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, null=True, blank=True, related_name="+")      # came by a trade link
    lines = models.JSONField()                       # [{product, name_ar, name_en, options, qty}]
    is_open = models.BooleanField(default=True)
    quotation = models.OneToOneField("pos.Quotation", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "attempt"], name="uniq_quote_attempt")]
        indexes = [models.Index(fields=["tenant", "is_open", "id"])]


class Order(TenantScopedModel):
    class Status(models.TextChoices):
        NEW = "new"                  # waits for the shop
        PREPARING = "preparing"
        READY = "ready"              # waits for the customer, or for the driver
        OUT = "out"                  # with the driver: invoiced, not paid
        DONE = "done"
        CANCELLED = "cancelled"      # before the goods left
        REFUSED = "refused"          # came back with the driver: returned by a credit note

    class How(models.TextChoices):
        PICKUP = "pickup"
        DELIVERY = "delivery"

    class Missing(models.TextChoices):      # what the customer wants when something turns out to be missing
        CALL = "call"
        SIMILAR = "similar"
        REMOVE = "remove"

    HOLDING = (Status.NEW, Status.PREPARING, Status.READY)               # goods are kept for it

    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=20)
    token = models.CharField(max_length=40, unique=True, default=new_token, editable=False)      # the customer's own page
    attempt = models.UUIDField()                                         # pressing the button twice makes one order
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.NEW)
    how = models.CharField(max_length=8, choices=How.choices)
    lang = models.CharField(max_length=2, choices=[("ar", "ar"), ("en", "en")], default="ar")
    name = models.CharField(max_length=80)
    phone = models.CharField(max_length=16)                              # typed by a visitor: nobody checked that it is theirs
    area = models.CharField(max_length=60, blank=True)
    block = models.CharField(max_length=20, blank=True)
    street = models.CharField(max_length=80, blank=True)
    building = models.CharField(max_length=80, blank=True)
    note = models.CharField(max_length=300, blank=True)
    zone_name = models.CharField(max_length=80, blank=True)
    goods_total = models.DecimalField(**MONEY)
    delivery_price = models.DecimalField(**MONEY, default=0)
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, null=True, blank=True, related_name="+")      # came by a trade link, so known; otherwise found by the phone when the goods leave
    day = models.DateField(null=True, blank=True)                        # when to deliver, if the shop has times
    slot_start = models.TimeField(null=True, blank=True)
    slot_end = models.TimeField(null=True, blank=True)
    gift = models.BooleanField(default=False, db_default=False)
    gift_message = models.CharField(max_length=200, blank=True, default="", db_default="")
    wrap_price = models.DecimalField(**MONEY, default=0, db_default=0)
    install = models.BooleanField(default=False, db_default=False)
    install_price = models.DecimalField(**MONEY, default=0, db_default=0)
    missing = models.CharField(max_length=7, blank=True, default="", db_default="", choices=Missing.choices)
    total = models.DecimalField(**MONEY)
    held = models.JSONField(default=list, blank=True)                    # [[product, qty]] kept on the shelf, a set by its parts; empty once let go
    hold_until = models.DateTimeField(null=True, blank=True)             # let go by itself after this, while it waits for the shop or for the customer
    driver = models.CharField(max_length=80, blank=True)
    reason = models.CharField(max_length=300, blank=True)                # why it was cancelled or refused
    ended_by = models.CharField(max_length=8, blank=True, choices=[("customer", "customer"), ("shop", "shop"), ("time", "time")])
    invoice = models.OneToOneField("pos.Invoice", on_delete=models.PROTECT, null=True, blank=True, related_name="online_order")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(TenantScopedModel.Meta):
        indexes = [models.Index(fields=["tenant", "status", "id"]), models.Index(fields=["tenant", "phone"]), models.Index(fields=["tenant", "day"])]
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="uniq_order_tenant_id"),
            models.UniqueConstraint(fields=["tenant", "number"], name="uniq_order_number"),
            models.UniqueConstraint(fields=["tenant", "attempt"], name="uniq_order_attempt"),
            models.CheckConstraint(condition=Q(total=F("goods_total") + F("delivery_price") + F("wrap_price") + F("install_price")) & Q(goods_total__gte=0) & Q(delivery_price__gte=0)
                                   & Q(wrap_price__gte=0) & Q(install_price__gte=0), name="order_math"),
            models.CheckConstraint(condition=Q(invoice__isnull=False) | ~Q(status__in=["out", "done", "refused"]), name="order_left_has_invoice"),
            models.CheckConstraint(condition=Q(held=[]) | Q(status__in=["new", "preparing", "ready"]), name="order_holds_while_open"),
        ]


class OrderLine(TenantScopedModel):
    """What was ordered, at the price shown when it was confirmed. While preparing, the shop may weigh it, take less, or put a similar product in its place."""
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey("inventory.Product", on_delete=models.PROTECT, related_name="+")
    name_ar = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120, blank=True)
    qty = models.DecimalField(max_digits=12, decimal_places=3)
    unit_price = models.DecimalField(**MONEY)
    total = models.DecimalField(**MONEY)
    ordered = models.JSONField(null=True, blank=True)      # {product, name_ar, name_en, qty, total} as the customer ordered it, once the shop changed it

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(condition=Q(qty__gte=0) & Q(unit_price__gte=0) & Q(total__gte=0), name="orderline_amounts")]
