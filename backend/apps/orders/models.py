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
        indexes = [models.Index(fields=["tenant", "status", "id"]), models.Index(fields=["tenant", "phone"])]
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="uniq_order_tenant_id"),
            models.UniqueConstraint(fields=["tenant", "number"], name="uniq_order_number"),
            models.UniqueConstraint(fields=["tenant", "attempt"], name="uniq_order_attempt"),
            models.CheckConstraint(condition=Q(total=F("goods_total") + F("delivery_price")) & Q(goods_total__gte=0) & Q(delivery_price__gte=0), name="order_math"),
            models.CheckConstraint(condition=Q(invoice__isnull=False) | ~Q(status__in=["out", "done", "refused"]), name="order_left_has_invoice"),
            models.CheckConstraint(condition=Q(held=[]) | Q(status__in=["new", "preparing", "ready"]), name="order_holds_while_open"),
        ]


class OrderLine(TenantScopedModel):
    """What was ordered, at the price shown when it was confirmed."""
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey("inventory.Product", on_delete=models.PROTECT, related_name="+")
    name_ar = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120, blank=True)
    qty = models.DecimalField(max_digits=12, decimal_places=3)
    unit_price = models.DecimalField(**MONEY)
    total = models.DecimalField(**MONEY)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(condition=Q(qty__gt=0) & Q(unit_price__gte=0) & Q(total__gte=0), name="orderline_amounts")]
