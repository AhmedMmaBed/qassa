"""A company's online shop. Products, prices and stock stay where they are (inventory): only what the shop adds to them is kept here."""
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models

from apps.tenancy.scoping import TenantScopedModel


class Shop(TenantScopedModel):
    """One per company. Its address is <company's short name>.<SHOP_DOMAIN>."""
    # must be there before the shop opens: the law asks who is selling and how to reach them (docs/ecommerce/PLAN.md, 9)
    NEEDED = ("name_ar", "licence_number", "phone", "address", "returns_ar", "branch_id")

    name_ar = models.CharField(max_length=80, blank=True)
    name_en = models.CharField(max_length=80, blank=True)
    about_ar = models.TextField(max_length=1000, blank=True)
    about_en = models.TextField(max_length=1000, blank=True)
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, null=True, related_name="+")     # whose prices and shelf are shown
    licence_number = models.CharField(max_length=40, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    whatsapp = models.CharField(max_length=15, blank=True)      # with the country code, digits only; empty = no button
    email = models.EmailField(blank=True)
    address = models.CharField(max_length=300, blank=True)
    returns_ar = models.TextField(max_length=3000, blank=True)
    returns_en = models.TextField(max_length=3000, blank=True)
    keep_back = models.PositiveSmallIntegerField(default=0)     # so many of each product are not shown as available: the till may be selling them now
    colour = models.CharField(max_length=7, default="#0b6e4f", validators=[RegexValidator(r"^#[0-9a-fA-F]{6}$")])
    theme = models.CharField(max_length=40, default="basic", editable=False)
    logo = models.FileField(upload_to="shops/", max_length=200, blank=True)
    logo_key = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    is_open = models.BooleanField(default=False)
    # orders (apps/orders). Off, the shop only shows its goods
    sells = models.BooleanField(default=False)
    pickup = models.BooleanField(default=True)                  # the customer comes to the branch and pays there
    delivers = models.BooleanField(default=False)               # to the zones of apps/orders, paid at the door
    cod_max = models.DecimalField(max_digits=18, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(0)])     # the most a driver may collect for one order; empty = no limit of the shop's own
    hold_hours = models.PositiveSmallIntegerField(default=48, validators=[MinValueValidator(1), MaxValueValidator(336)])     # how long goods are kept for an order that waits
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant"], name="one_shop_per_tenant")]


class Listing(TenantScopedModel):
    """This product is shown in the shop. A model is listed as one; its sizes and colours come with it."""
    product = models.OneToOneField("inventory.Product", on_delete=models.CASCADE, related_name="listing")
    featured = models.BooleanField(default=False)       # first on the home page
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        pass


class Photo(TenantScopedModel):
    """More pictures of a product, after its own one."""
    MOST = 8

    product = models.ForeignKey("inventory.Product", on_delete=models.CASCADE, related_name="photos")
    image = models.FileField(upload_to="shops/", max_length=200)
    key = models.UUIDField(unique=True, editable=False)

    class Meta(TenantScopedModel.Meta):
        pass
