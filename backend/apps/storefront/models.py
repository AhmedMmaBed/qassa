"""A company's online shop. Products, prices and stock stay where they are (inventory): only what the shop adds to them is kept here."""
from django.core.validators import MaxValueValidator, MinValueValidator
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


class Design(TenantScopedModel):
    """How the shop looks: a theme, the look and the sections of the home page (services/design.py says what may be in them). The row without
    `published_at` is the draft, one at most. The newest published one is what visitors see; older ones are kept to go back to."""
    KEPT = 20

    theme = models.CharField(max_length=40)
    look = models.JSONField(default=dict)            # colour, font, corners: every theme follows them
    options = models.JSONField(default=dict)         # {theme: {option: value}}: what was chosen in one theme is there again after trying another
    sections = models.JSONField(default=list)        # [{id, type, on, values}]: belongs to the shop, so a change of theme loses nothing
    revision = models.PositiveIntegerField(default=1)      # goes up with every save: two people editing do not undo each other unseen
    published_at = models.DateTimeField(null=True, blank=True)
    made_by = models.ForeignKey("identity.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant"], condition=models.Q(published_at__isnull=True), name="one_design_draft_per_tenant")]


class Picture(TenantScopedModel):
    """A picture the company uploaded for its sections."""
    MOST = 40

    image = models.FileField(upload_to="shops/", max_length=200)
    key = models.UUIDField(unique=True, editable=False)

    class Meta(TenantScopedModel.Meta):
        pass


class Preview(TenantScopedModel):
    """Opens the draft on the shop's address for a short while. The shops' service holds no secret and cannot write, so the key is a row and not a signature."""
    HOURS = 4

    key = models.UUIDField(unique=True, editable=False)
    origin = models.CharField(max_length=200)        # the back-office's address, the only page that may show it in a frame
    until = models.DateTimeField()

    class Meta(TenantScopedModel.Meta):
        pass
