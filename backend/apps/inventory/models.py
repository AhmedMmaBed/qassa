"""Products, stock per branch at weighted-average cost, suppliers and purchasing (architecture §6.2 examples 2, 8).
Stock never goes negative (policy default). Moves are immutable; corrections are new moves."""
import uuid

from django.db import models, transaction
from django.db.models import F, Q

from apps.core.money import money
from apps.tenancy.scoping import TenantScopedModel

MONEY = dict(max_digits=18, decimal_places=3)
COST = dict(max_digits=18, decimal_places=6)
QTY = dict(max_digits=12, decimal_places=3)


class ProductCategory(TenantScopedModel):
    parent = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="children")
    name_ar = models.CharField(max_length=80)
    name_en = models.CharField(max_length=80, blank=True)
    sort = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="uniq_prodcat_tenant_id"),
            models.UniqueConstraint(fields=["tenant", "parent", "name_ar"], name="uniq_prodcat_name", nulls_distinct=False),
            models.CheckConstraint(condition=Q(parent__isnull=True) | ~Q(parent=models.F("id")), name="prodcat_not_own_parent"),
        ]


class Brand(TenantScopedModel):
    name_ar = models.CharField(max_length=80)
    name_en = models.CharField(max_length=80, blank=True)
    manufacturer = models.CharField(max_length=120, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_brand_tenant_id"),
                       models.UniqueConstraint(fields=["tenant", "name_ar"], name="uniq_brand_name")]


class Unit(TenantScopedModel):
    """A unit of measurement. `decimals`: how finely it can be sold (0 = whole pieces only, 3 = grams of a kilo)."""
    code = models.CharField(max_length=12)
    name_ar = models.CharField(max_length=40)
    name_en = models.CharField(max_length=40, blank=True)
    decimals = models.PositiveSmallIntegerField(default=0)
    size = models.DecimalField(**QTY, null=True, blank=True)     # how many pieces it usually holds: offered when a product gets this packing, never forced on it
    is_active = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_unit_tenant_id"),
                       models.CheckConstraint(condition=Q(size__isnull=True) | Q(size__gt=0), name="unit_size_positive"),
                       models.UniqueConstraint(fields=["tenant", "code"], name="uniq_unit_code"),
                       models.CheckConstraint(condition=Q(decimals__lte=3), name="unit_decimals_max")]


class Product(TenantScopedModel):
    class Type(models.TextChoices):
        STANDARD = "standard"
        VARIABLE = "variable"    # the model a set of variants belongs to; never sold or stocked itself
        WEIGHTED = "weighted"    # sold by weight or length
        BUNDLE = "bundle"        # sold as one, its components leave the stock
        NONSTOCK = "nonstock"    # sold without counting stock
        DIGITAL = "digital"

    class Kind(models.TextChoices):
        RETAIL = "retail"    # sold to customers
        SUPPLY = "supply"    # used in services (dye, shampoo…)

    sku = models.CharField(max_length=40)
    name_ar = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120, blank=True)
    kind = models.CharField(max_length=6, choices=Kind.choices, default=Kind.RETAIL)
    unit = models.CharField(max_length=20, default="pcs")
    sale_price = models.DecimalField(**MONEY, null=True, blank=True)  # retail only
    open_price = models.BooleanField(default=False)  # the cashier types the price at the till (sale_price, if set, is only a suggestion)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # retail catalogue (all optional: a salon's product never needs them)
    type = models.CharField(max_length=8, choices=Type.choices, default=Type.STANDARD)
    parent = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="variants")
    attributes = models.JSONField(default=dict, blank=True)   # variant: {"size": "M"}; variable: {"size": ["S", "M"]}
    category = models.ForeignKey(ProductCategory, on_delete=models.PROTECT, null=True, blank=True, related_name="products")
    brand = models.ForeignKey(Brand, on_delete=models.PROTECT, null=True, blank=True, related_name="products")
    base_unit = models.ForeignKey(Unit, on_delete=models.PROTECT, null=True, blank=True, related_name="+")   # stock is counted in it
    default_supplier = models.ForeignKey("Supplier", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    description_ar = models.TextField(blank=True)
    description_en = models.TextField(blank=True)
    names = models.JSONField(default=dict, blank=True)        # other languages: {"hi": "..."}
    tags = models.JSONField(default=list, blank=True)
    origin_country = models.CharField(max_length=2, blank=True)
    tax_category = models.CharField(max_length=20, blank=True)
    purchase_price = models.DecimalField(**COST, null=True, blank=True)     # what the supplier asks; the valued cost is StockLevel.avg_cost
    wholesale_price = models.DecimalField(**MONEY, null=True, blank=True)
    min_price = models.DecimalField(**MONEY, null=True, blank=True)         # per base unit, after discounts
    max_discount_percent = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    reorder_level = models.DecimalField(**QTY, null=True, blank=True)
    min_stock = models.DecimalField(**QTY, null=True, blank=True)
    max_stock = models.DecimalField(**QTY, null=True, blank=True)
    track_serial = models.BooleanField(default=False)
    track_batch = models.BooleanField(default=False)
    track_expiry = models.BooleanField(default=False)
    actual_cost = models.BooleanField(default=False, db_default=False)      # each piece leaves at what it cost itself (docs/accounting/ACTUAL_COST_DESIGN.md); locked by the first movement
    warranty_months = models.PositiveSmallIntegerField(default=0)
    restricted = models.CharField(max_length=10, blank=True, choices=[("tobacco", "tobacco"), ("energy", "energy")])   # see features/services/goods.py
    plu = models.CharField(max_length=8, blank=True)          # the item number a scale prints inside its barcode
    image = models.FileField(upload_to="products/", max_length=200, blank=True)
    is_favorite = models.BooleanField(default=False)        # shown first at the till
    image_key = models.UUIDField(null=True, blank=True, unique=True, editable=False)   # unguessable public address
    updated_at = models.DateTimeField(auto_now=True)

    NOT_STOCKED = ("variable", "bundle", "nonstock", "digital")

    @property
    def stocked(self) -> bool:
        return self.type not in self.NOT_STOCKED

    class Meta(TenantScopedModel.Meta):
        indexes = [models.Index(fields=["tenant", "category"]), models.Index(fields=["tenant", "is_active", "name_ar"])]
        constraints = [
            models.UniqueConstraint(fields=["tenant", "plu"], condition=~Q(plu=""), name="uniq_product_plu"),
            models.CheckConstraint(condition=Q(parent__isnull=True) | ~Q(type="variable"), name="product_variant_not_variable"),
            models.CheckConstraint(condition=~Q(track_expiry=True) | Q(track_batch=True), name="product_expiry_needs_batch"),
            models.CheckConstraint(condition=Q(actual_cost=False) | Q(track_serial=True), name="product_actual_cost_needs_serial"),
            models.CheckConstraint(condition=(Q(min_price__isnull=True) | Q(min_price__gte=0)) & (Q(wholesale_price__isnull=True) | Q(wholesale_price__gte=0))
                                   & (Q(max_discount_percent__isnull=True) | Q(max_discount_percent__gte=0, max_discount_percent__lte=100)),
                                   name="product_price_rules"),
            models.UniqueConstraint(fields=["tenant", "id"], name="uniq_product_tenant_id"),
            models.UniqueConstraint(fields=["tenant", "sku"], name="uniq_product_sku"),
            models.CheckConstraint(condition=Q(sale_price__isnull=True) | Q(sale_price__gte=0), name="product_price_non_negative"),
        ]


class ProductUnit(TenantScopedModel):
    """Another unit the product is bought or sold in. 1 of it = `factor` base units (carton = 24)."""
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="units")
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="+")
    factor = models.DecimalField(**QTY)
    price = models.DecimalField(**MONEY, null=True, blank=True)   # empty = base price x factor
    for_sale = models.BooleanField(default=True)
    for_purchase = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_produnit_tenant_id"),
                       models.UniqueConstraint(fields=["product", "unit"], name="uniq_produnit"),
                       models.CheckConstraint(condition=Q(factor__gt=0), name="produnit_factor_positive"),
                       models.CheckConstraint(condition=Q(price__isnull=True) | Q(price__gte=0), name="produnit_price_non_negative")]


class Barcode(TenantScopedModel):
    """Text, never a number: leading zeros count. One code means one thing in the whole company."""
    class Kind(models.TextChoices):
        EAN13 = "ean13"
        EAN8 = "ean8"
        UPCA = "upca"
        CODE128 = "code128"
        CODE39 = "code39"
        QR = "qr"
        INTERNAL = "internal"

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="barcodes")
    product_unit = models.ForeignKey(ProductUnit, on_delete=models.CASCADE, null=True, blank=True, related_name="barcodes")
    code = models.CharField(max_length=64)
    kind = models.CharField(max_length=8, choices=Kind.choices)
    is_primary = models.BooleanField(default=False)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "code"], name="uniq_barcode"),
                       models.UniqueConstraint(fields=["product"], condition=Q(is_primary=True), name="uniq_barcode_primary")]


class ScaleFormat(TenantScopedModel):
    """How the shop's scales build a barcode: prefix + item number + weight or price + check digit."""
    class Holds(models.TextChoices):
        WEIGHT = "weight"
        PRICE = "price"

    prefix = models.CharField(max_length=3)
    item_digits = models.PositiveSmallIntegerField(default=5)
    holds = models.CharField(max_length=6, choices=Holds.choices, default=Holds.WEIGHT)
    value_digits = models.PositiveSmallIntegerField(default=5)
    value_decimals = models.PositiveSmallIntegerField(default=3)
    is_active = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "prefix"], name="uniq_scale_prefix"),
                       models.CheckConstraint(condition=Q(value_decimals__lte=3) & Q(item_digits__gte=3) & Q(value_digits__gte=3), name="scale_digits")]


class BundleItem(TenantScopedModel):
    bundle = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="components")
    component = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="+")
    qty = models.DecimalField(**QTY)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["bundle", "component"], name="uniq_bundle_item"),
                       models.CheckConstraint(condition=Q(qty__gt=0) & ~Q(bundle=models.F("component")), name="bundle_item_valid")]


class SupplierItem(TenantScopedModel):
    supplier = models.ForeignKey("Supplier", on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="supplier_items")
    code = models.CharField(max_length=60, blank=True)
    cost = models.DecimalField(**COST, null=True, blank=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["supplier", "product"], name="uniq_supplier_item")]


class PriceList(TenantScopedModel):
    """Prices for a branch, a customer group, a period, or any mix of them. The highest priority that matches wins."""
    name = models.CharField(max_length=80)
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    customer_group = models.ForeignKey("customers.CustomerGroup", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, null=True, blank=True, related_name="+")   # agreed with one customer
    priority = models.PositiveSmallIntegerField(default=10)
    valid_from = models.DateField(null=True, blank=True)
    valid_to = models.DateField(null=True, blank=True)     # last day included
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_pricelist_tenant_id"),
                       models.UniqueConstraint(fields=["tenant", "name"], name="uniq_pricelist_name"),
                       models.CheckConstraint(condition=Q(valid_from__isnull=True) | Q(valid_to__isnull=True) | Q(valid_to__gte=models.F("valid_from")),
                                              name="pricelist_period")]


class PriceListItem(TenantScopedModel):
    class Method(models.TextChoices):
        FIXED = "fixed"          # value = the price
        PERCENT = "percent"      # value = % off the normal price
        MARKUP = "markup"        # value = % added to the average cost
        MARGIN = "margin"        # value = % of the price that is profit

    price_list = models.ForeignKey(PriceList, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    category = models.ForeignKey(ProductCategory, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    product_unit = models.ForeignKey(ProductUnit, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    min_qty = models.DecimalField(**QTY, default=0)
    method = models.CharField(max_length=8, choices=Method.choices, default=Method.FIXED)
    value = models.DecimalField(**MONEY)

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["price_list", "product", "category", "product_unit", "min_qty"], name="uniq_pricelist_item", nulls_distinct=False),
            models.CheckConstraint(condition=Q(product__isnull=True) | Q(category__isnull=True), name="pricelist_item_one_target"),
            models.CheckConstraint(condition=Q(product_unit__isnull=True) | Q(product__isnull=False), name="pricelist_item_unit_needs_product"),
            models.CheckConstraint(condition=~Q(method="fixed") | Q(product__isnull=False), name="pricelist_item_fixed_needs_product"),
            models.CheckConstraint(condition=Q(value__gte=0) & Q(min_qty__gte=0) & (Q(method__in=["fixed", "markup"]) | Q(method="percent", value__lte=100)
                                   | Q(method="margin", value__lt=100)), name="pricelist_item_value"),
        ]


class PriceChange(TenantScopedModel):
    """Who changed which price, from what to what. Written once, never edited."""
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="price_changes")
    field = models.CharField(max_length=60)          # sale_price, wholesale_price, min_price, unit:<code>, list:<name>
    old = models.DecimalField(**MONEY, null=True)
    new = models.DecimalField(**MONEY, null=True)
    source = models.CharField(max_length=20, default="edit")   # edit, bulk, import
    changed_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, related_name="+")
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        indexes = [models.Index(fields=["tenant", "product", "changed_at"])]


class Warehouse(TenantScopedModel):
    """A place that keeps its own stock, always under a branch (that is whose books the goods are in). The branch's shop floor
    is not a warehouse: it is every level without one, so a company that never adds a warehouse works as before."""
    class Kind(models.TextChoices):
        STORAGE = "storage"
        CENTRAL = "central"          # supplies the other branches
        DAMAGED = "damaged"
        QUARANTINE = "quarantine"
        TRANSIT = "transit"          # made by the system: goods that left this branch and have not arrived
    GOOD = ("storage", "central")

    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="warehouses")
    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.STORAGE)
    is_active = models.BooleanField(default=True)
    receives = models.BooleanField(default=False, db_default=False)      # offered first when goods arrive; none = the shop floor

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_warehouse_tenant_id"),
                       models.UniqueConstraint(fields=["branch"], condition=Q(receives=True), name="uniq_receiving_warehouse"),
                       models.UniqueConstraint(fields=["branch", "name"], name="uniq_warehouse_name"),
                       models.UniqueConstraint(fields=["branch"], condition=Q(kind="transit"), name="uniq_transit_per_branch")]


class BuyingSettings(TenantScopedModel):
    """How a shop buys and keeps stock. Every default is what the system did before there was a choice; no row means the defaults."""
    class Pay(models.TextChoices):
        LATER = "later"
        CASH = "cash"
        TRANSFER = "transfer"

    pay_first = models.CharField(max_length=8, choices=Pay.choices, default=Pay.LATER)      # chosen when a quick purchase opens
    ref_required = models.BooleanField(default=False)             # a quick purchase needs the supplier's invoice number
    expiry_days = models.PositiveSmallIntegerField(default=30)    # how long before its date a batch counts as near expiry
    invoice_approval = models.BooleanField(default=False, db_default=False)     # supplier invoices wait for a stock and an accounting approval
    cash_limit = models.DecimalField(**MONEY, null=True, blank=True)            # with it: cash handed to one supplier in a day before the accounting approval
    cash_day_limit = models.DecimalField(**MONEY, null=True, blank=True)        # and to all suppliers together in a day, for each branch
    count_blind = models.BooleanField(default=True)               # a new count starts with the recorded quantity hidden
    base_unit = models.ForeignKey(Unit, on_delete=models.PROTECT, null=True, blank=True, related_name="+")     # a new product starts with it
    reorder_level = models.DecimalField(**QTY, null=True, blank=True)                                          # and with this
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def current(cls):
        """The company's own, or the defaults (not saved)."""
        return cls.objects.select_related("base_unit").first() or cls()

    def new_product(self) -> dict:
        """What a product added on the way starts with."""
        return {"base_unit": self.base_unit if self.base_unit and self.base_unit.is_active else None, "reorder_level": self.reorder_level}

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant"], name="uniq_buying_settings"),
                       models.CheckConstraint(condition=Q(expiry_days__gte=1) & Q(expiry_days__lte=365), name="buying_expiry_days"),
                       models.CheckConstraint(condition=Q(cash_limit__isnull=True) | Q(cash_limit__gte=0), name="buying_cash_limit_non_negative"),
                       models.CheckConstraint(condition=Q(invoice_approval=False) | Q(cash_limit__isnull=False), name="buying_approval_needs_limit"),
                       models.CheckConstraint(condition=Q(cash_day_limit__isnull=True) | Q(cash_day_limit__gte=0), name="buying_cash_day_limit_non_negative"),
                       models.CheckConstraint(condition=Q(invoice_approval=False) | Q(cash_day_limit__isnull=False), name="buying_approval_needs_day_limit"),
                       models.CheckConstraint(condition=Q(reorder_level__isnull=True) | Q(reorder_level__gte=0), name="buying_reorder_non_negative")]


class StockLocation(TenantScopedModel):
    """An aisle, shelf or bin: where to find a product. Quantities are kept per warehouse, not per shelf."""
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, null=True, blank=True, related_name="locations")   # empty = shop floor
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=80, blank=True)
    products = models.ManyToManyField(Product, through="ProductLocation", related_name="locations")

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_location_tenant_id"),
                       models.UniqueConstraint(fields=["branch", "warehouse", "code"], name="uniq_location_code", nulls_distinct=False)]


class ProductLocation(TenantScopedModel):
    location = models.ForeignKey(StockLocation, on_delete=models.CASCADE, related_name="+")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="+")

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["location", "product"], name="uniq_product_location")]


class StockLevel(TenantScopedModel):
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, null=True, blank=True, related_name="levels")      # empty = shop floor
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="levels")
    qty = models.DecimalField(**QTY, default=0)
    reserved = models.DecimalField(**QTY, default=0)     # promised to a transfer: still here, not for sale
    avg_cost = models.DecimalField(**COST, default=0)     # what one piece costs when it leaves
    value = models.DecimalField(**MONEY, default=0, db_default=0)   # what the shelf is worth in the ledger, to the fils
    layered = models.BooleanField(default=False, db_default=False)  # costed by layers: first in, first out, or piece by piece. Set by the database from the legal entity's stock_method and the product's actual_cost

    @property
    def available(self):
        return self.qty - self.reserved

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["branch", "product", "warehouse"], name="uniq_stock_level", nulls_distinct=False),
            models.CheckConstraint(condition=Q(qty__gte=0), name="stock_not_negative"),
            models.CheckConstraint(condition=Q(reserved__gte=0) & Q(reserved__lte=F("qty")), name="stock_reserved_valid"),
            models.CheckConstraint(condition=Q(value__gte=0) & (Q(qty__gt=0) | Q(value=0)), name="stock_empty_is_worth_nothing"),
        ]


class StockMove(TenantScopedModel):
    class Kind(models.TextChoices):
        RECEIPT = "receipt"
        SALE = "sale"
        RETURN = "return"
        ADJUST = "adjust"
        CONSUME = "consume"
        TRANSFER = "transfer"
        DAMAGE = "damage"
        EXPIRY = "expiry"
        SUPPLIER = "supplier"        # back to the supplier

    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, null=True, blank=True, related_name="moves")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="moves")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    qty = models.DecimalField(**QTY)              # + in, − out
    unit_cost = models.DecimalField(**COST)
    value = models.DecimalField(**MONEY)          # signed; the exact amount posted, so value and not qty × unit_cost is what adds up
    source_type = models.CharField(max_length=40, blank=True)
    source_id = models.CharField(max_length=40, blank=True)
    reason = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(condition=~Q(qty=0), name="stockmove_nonzero"),
                       models.UniqueConstraint(fields=["tenant", "id"], name="uniq_stockmove_tenant_id")]
        indexes = [models.Index(fields=["tenant", "branch", "product", "created_at"])]


class StockValueChange(TenantScopedModel):
    """The value of a place changed without any piece moving: late freight, a bill price difference, what a return to the supplier
    left behind in the average, or a write-down to what the goods can be sold for. With the movements it explains every stock value."""
    class Kind(models.TextChoices):
        LANDED = "landed"
        BILL = "bill"
        RETURN = "return"
        WRITE_DOWN = "writedown"

    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="value_changes")
    kind = models.CharField(max_length=9, choices=Kind.choices)
    amount = models.DecimalField(**MONEY)         # + worth more, − worth less
    source = models.CharField(max_length=60, blank=True)
    reason = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(condition=~Q(amount=0), name="stockvaluechange_nonzero")]
        indexes = [models.Index(fields=["tenant", "product", "created_at"])]


class StockLayer(TenantScopedModel):
    """First in, first out: pieces of one receipt in one place, and what they are worth (docs/accounting/FIFO_COSTING_DESIGN.md).
    The layers of a level add up to its qty and value. Written by services/layers.py only."""
    level = models.ForeignKey(StockLevel, on_delete=models.PROTECT, related_name="layers")
    root = models.ForeignKey(StockMove, on_delete=models.PROTECT, related_name="+")        # brought the goods in first: their age, kept through transfers and returns
    entered = models.ForeignKey(StockMove, on_delete=models.PROTECT, related_name="layers")  # made this row
    restored = models.ForeignKey("LayerUse", on_delete=models.PROTECT, null=True, blank=True, related_name="restored_by")   # a customer's return: the use it undoes
    stands_for = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="+")     # an exchange put these pieces where that layer's were
    came_qty = models.DecimalField(**QTY)              # as the row was made; these never change
    came_value = models.DecimalField(**MONEY)
    came_written_down = models.DecimalField(**MONEY, default=0)
    qty = models.DecimalField(**QTY)                   # what is left
    value = models.DecimalField(**MONEY)
    unit_cost = models.DecimalField(**COST)            # changes with a change of value, not when pieces leave
    written_down = models.DecimalField(**MONEY, default=0)     # loss already booked on the pieces left
    floor = models.DecimalField(**MONEY, null=True, blank=True)   # what a piece was written down to
    serial = models.ForeignKey("Serial", on_delete=models.PROTECT, null=True, blank=True, related_name="layers")       # actual cost: this very piece
    late = models.DecimalField(**MONEY, default=0, db_default=0)   # actual cost: later costs charged to cost of sales after the piece had left. They come back with it

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="uniq_stocklayer_tenant_id"),
            models.CheckConstraint(condition=Q(came_qty__gt=0, came_value__gte=0, came_written_down__gte=0), name="stocklayer_came_with_something"),
            models.CheckConstraint(condition=Q(qty__gte=0, value__gte=0, written_down__gte=0, unit_cost__gte=0) & Q(qty__lte=F("came_qty")), name="stocklayer_not_negative"),
            models.CheckConstraint(condition=Q(qty__gt=0) | Q(value=0, written_down=0), name="stocklayer_empty_is_worth_nothing"),
            models.CheckConstraint(condition=Q(serial__isnull=True, late=0) | Q(serial__isnull=False, came_qty=1), name="stocklayer_serial_is_one_piece"),
            models.UniqueConstraint(fields=["serial"], condition=Q(qty__gt=0), name="uniq_stocklayer_open_serial"),
        ]
        indexes = [models.Index(fields=["level", "root", "id"], condition=Q(qty__gt=0), name="stocklayer_open")]


class LayerUse(TenantScopedModel):
    """Pieces a movement took from a layer, and what they cost. Never changed.
    A return to the supplier can correct an older movement (an exchange): one row takes pieces out of a use (undoes, negative) and
    others put different pieces in. Both name the supplier return's movement and are no part of the older movement's value."""
    move = models.ForeignKey(StockMove, on_delete=models.PROTECT, related_name="layer_uses")
    layer = models.ForeignKey(StockLayer, on_delete=models.PROTECT, related_name="uses")
    qty = models.DecimalField(**QTY)
    value = models.DecimalField(**MONEY)
    written_down = models.DecimalField(**MONEY, default=0)
    exchange = models.ForeignKey(StockMove, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    undoes = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="undone_by")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="uniq_layeruse_tenant_id"),
            models.CheckConstraint(condition=Q(undoes__isnull=True, qty__gt=0, value__gte=0, written_down__gte=0)
                                   | Q(undoes__isnull=False, exchange__isnull=False, qty__lt=0, value__lte=0, written_down__lte=0), name="layeruse_signs"),
        ]


class Supplier(TenantScopedModel):
    FIRST_CODE = 3001
    name = models.CharField(max_length=150)
    code = models.CharField(max_length=6, blank=True)          # their number: what the codes of their products begin with (services/products.next_sku)
    phone = models.CharField(max_length=20, blank=True)
    is_active = models.BooleanField(default=True)
    email = models.EmailField(blank=True)
    contact = models.CharField(max_length=120, blank=True)
    tax_number = models.CharField(max_length=40, blank=True)
    address = models.CharField(max_length=300, blank=True)
    credit_days = models.PositiveSmallIntegerField(null=True, blank=True)     # a bill without a due date is due after so many days
    credit_limit = models.DecimalField(**MONEY, null=True, blank=True)        # what we may owe them at most: a warning, not a lock
    notes = models.CharField(max_length=300, blank=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_supplier_tenant_id"),
                       models.UniqueConstraint(fields=["tenant", "code"], condition=~Q(code=""), name="uniq_supplier_code")]

    def save(self, *args, **kwargs):
        """A new supplier always gets a number: the first free one from 3001."""
        if self._state.adding and not self.code:
            from apps.core.services.infra import lock_number
            from apps.tenancy.context import get_tenant_id
            with transaction.atomic():
                lock_number(self.tenant_id or get_tenant_id(), "supplier_code")        # two people adding at once
                taken, n = set(Supplier.objects.exclude(code="").values_list("code", flat=True)), self.FIRST_CODE
                while str(n) in taken:
                    n += 1
                self.code = str(n)
                return super().save(*args, **kwargs)
        return super().save(*args, **kwargs)


class GoodsReceipt(TenantScopedModel):
    number = models.CharField(max_length=24)
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="receipts")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    order = models.ForeignKey("PurchaseOrder", on_delete=models.PROTECT, null=True, blank=True, related_name="receipts")
    received_on = models.DateField()
    total = models.DecimalField(**MONEY)
    notes = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_grn_tenant_id"),
                       models.UniqueConstraint(fields=["tenant", "number"], name="uniq_grn_number")]


class GoodsReceiptLine(TenantScopedModel):
    receipt = models.ForeignKey(GoodsReceipt, on_delete=models.PROTECT, related_name="lines")
    order_line = models.ForeignKey("PurchaseOrderLine", on_delete=models.PROTECT, null=True, blank=True, related_name="receipt_lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="+")
    qty = models.DecimalField(**QTY)
    unit_cost = models.DecimalField(**COST)
    line_total = models.DecimalField(**MONEY)
    move = models.ForeignKey(StockMove, on_delete=models.PROTECT, null=True, blank=True, related_name="+")     # its stock movement; empty on older receipts

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(condition=Q(qty__gt=0) & Q(unit_cost__gte=0), name="grnline_positive"),
                       models.UniqueConstraint(fields=["tenant", "id"], name="uniq_grnline_tenant_id")]


class SupplierBill(TenantScopedModel):
    """The supplier's invoice for a receipt. Its amount must match the received value (price differences are
    an accountant's decision, see ARCHITECTURE §6.2 ex. 8 — not booked automatically).
    A bill without a receipt is for the cost of bringing goods in (LandedCost); it names its supplier and branch itself."""
    receipt = models.OneToOneField(GoodsReceipt, on_delete=models.PROTECT, null=True, blank=True, related_name="bill")
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, null=True, blank=True, related_name="cost_bills")
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    invoice = models.ForeignKey("PurchaseInvoice", on_delete=models.PROTECT, null=True, blank=True, related_name="bills")     # the paper it is a part of
    supplier_ref = models.CharField(max_length=60)
    bill_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    amount = models.DecimalField(**MONEY)
    tax = models.DecimalField(**MONEY, default=0)      # input tax inside amount, claimed back from the tax authority
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_bill_tenant_id"),
                       models.CheckConstraint(condition=Q(tax__gte=0) & Q(tax__lte=models.F("amount")), name="bill_tax_inside"),
                       models.CheckConstraint(condition=Q(receipt__isnull=False, supplier__isnull=True, branch__isnull=True)
                                              | Q(receipt__isnull=True, supplier__isnull=False, branch__isnull=False), name="bill_goods_or_costs")]

    @property
    def party(self) -> Supplier:
        return self.receipt.supplier if self.receipt_id else self.supplier

    @property
    def place(self):
        return self.receipt.branch if self.receipt_id else self.branch


class SupplierPayment(TenantScopedModel):
    class Method(models.TextChoices):
        TRANSFER = "transfer"   # bank / transfer: needs a reference
        CASH = "cash"           # handed out of the branch's open cash drawer (lowers the expected cash)
        DEBIT = "debit"         # settled with a debit note (SupplierReturn): no money moves and nothing is posted here

    bill = models.ForeignKey(SupplierBill, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(**MONEY)
    paid_on = models.DateField()
    method = models.CharField(max_length=8, choices=Method.choices, default=Method.TRANSFER)
    cash_session = models.ForeignKey("pos.CashSession", on_delete=models.PROTECT, null=True, blank=True, related_name="supplier_payments")
    reference = models.CharField(max_length=60, blank=True)
    supplier_return = models.ForeignKey("SupplierReturn", on_delete=models.PROTECT, null=True, blank=True, related_name="applied")
    part_of = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="parts")      # one payment of an invoice with several bills
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_supplierpayment_tenant_id"),
                       models.CheckConstraint(condition=Q(amount__gt=0), name="supplierpayment_positive"),
                       models.CheckConstraint(condition=Q(method="debit", supplier_return__isnull=False) | (~Q(method="debit") & Q(supplier_return__isnull=True)),
                                              name="supplierpay_debit_needs_return"),
                       models.CheckConstraint(condition=~Q(method="cash") | Q(cash_session__isnull=False), name="supplierpay_cash_needs_session"),
                       models.CheckConstraint(condition=Q(method="cash") | ~Q(reference=""), name="supplierpay_transfer_needs_ref")]


# ---------- batches ----------
class Batch(TenantScopedModel):
    class Status(models.TextChoices):
        ACTIVE = "active"
        BLOCKED = "blocked"      # held back, e.g. waiting for a check
        RECALLED = "recalled"

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="batches")
    number = models.CharField(max_length=60)
    supplier_ref = models.CharField(max_length=60, blank=True)
    supplier = models.ForeignKey("Supplier", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    made_on = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True)
    unit_cost = models.DecimalField(**COST, null=True, blank=True)     # what this batch was bought for; stock is valued at the average cost
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.ACTIVE)
    status_reason = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_batch_tenant_id"),
                       models.UniqueConstraint(fields=["product", "number"], name="uniq_batch_number"),
                       models.CheckConstraint(condition=Q(made_on__isnull=True) | Q(expires_on__isnull=True) | Q(expires_on__gte=F("made_on")),
                                              name="batch_dates_order")]
        indexes = [models.Index(fields=["tenant", "expires_on"])]


class BatchLevel(TenantScopedModel):
    """How much of a level is of this batch. The rest of the level (stock from before batches were tracked) has none."""
    level = models.ForeignKey(StockLevel, on_delete=models.PROTECT, related_name="batches")
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, related_name="levels")
    qty = models.DecimalField(**QTY, default=0)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["level", "batch"], name="uniq_batch_level"),
                       models.CheckConstraint(condition=Q(qty__gte=0), name="batch_not_negative")]


class StockMoveBatch(TenantScopedModel):
    move = models.ForeignKey(StockMove, on_delete=models.PROTECT, related_name="batches")
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, related_name="moves")
    qty = models.DecimalField(**QTY)      # signed like the move

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(condition=~Q(qty=0), name="movebatch_nonzero")]


# ---------- serial numbers and warranty ----------
class Serial(TenantScopedModel):
    class Status(models.TextChoices):
        IN_STOCK = "in_stock"
        SOLD = "sold"
        OUT = "out"              # damaged, lost or sent back to the supplier

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="serials")
    serial = models.CharField(max_length=60)
    serial2 = models.CharField(max_length=60, blank=True)      # a phone's second IMEI
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.IN_STOCK)
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")            # where it is, or was last
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    sold_line = models.ForeignKey("pos.InvoiceLine", on_delete=models.PROTECT, null=True, blank=True, related_name="serial_items")
    sold_on = models.DateField(null=True, blank=True)
    warranty_until = models.DateField(null=True, blank=True)
    bought_back = models.BooleanField(default=False, db_default=False)      # this row's story is over and its number is free: sold and bought again (the piece goes on in a new row), or a buy-back that was cancelled (out)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_serial_tenant_id"),
                       models.UniqueConstraint(fields=["tenant", "serial"], condition=Q(bought_back=False), name="uniq_serial"),
                       models.UniqueConstraint(fields=["tenant", "serial2"], condition=~Q(serial2="") & Q(bought_back=False), name="uniq_serial2"),
                       models.CheckConstraint(condition=Q(bought_back=False) | Q(status__in=["sold", "out"]), name="serial_bought_back_is_gone")]
        indexes = [models.Index(fields=["tenant", "product", "status"])]


class StockMoveSerial(TenantScopedModel):
    move = models.ForeignKey(StockMove, on_delete=models.PROTECT, related_name="serials")
    serial = models.ForeignKey(Serial, on_delete=models.PROTECT, related_name="moves")

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["move", "serial"], name="uniq_move_serial")]


class WarrantyClaim(TenantScopedModel):
    class Status(models.TextChoices):
        OPEN = "open"
        REPAIR = "repair"        # with the workshop or the provider
        DONE = "done"

    class Outcome(models.TextChoices):
        REPAIRED = "repaired"
        REPLACED = "replaced"
        REFUNDED = "refunded"
        REJECTED = "rejected"

    number = models.CharField(max_length=24)
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    serial = models.ForeignKey(Serial, on_delete=models.PROTECT, related_name="claims")
    problem = models.CharField(max_length=300)
    in_warranty = models.BooleanField()
    status = models.CharField(max_length=6, choices=Status.choices, default=Status.OPEN)
    outcome = models.CharField(max_length=8, choices=Outcome.choices, blank=True)
    replacement = models.ForeignKey(Serial, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_claim_tenant_id"),
                       models.UniqueConstraint(fields=["tenant", "number"], name="uniq_claim_number"),
                       models.UniqueConstraint(fields=["serial"], condition=~Q(status="done"), name="uniq_open_claim"),
                       models.CheckConstraint(condition=Q(status="done", closed_at__isnull=False) & ~Q(outcome="") | ~Q(status="done") & Q(outcome=""),
                                              name="claim_outcome_when_done")]


class WarrantyEvent(TenantScopedModel):
    claim = models.ForeignKey(WarrantyClaim, on_delete=models.PROTECT, related_name="events")
    status = models.CharField(max_length=6)
    note = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["id"]


# ---------- transfers ----------
class StockTransfer(TenantScopedModel):
    class Status(models.TextChoices):
        REQUESTED = "requested"
        APPROVED = "approved"        # the goods are reserved
        SENT = "sent"                # in transit
        REVIEW = "review"            # arrived with a difference
        DONE = "done"
        CANCELLED = "cancelled"

    number = models.CharField(max_length=24)
    from_branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    from_warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    to_branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    to_warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.REQUESTED)
    note = models.CharField(max_length=300, blank=True)
    requested_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    requested_at = models.DateTimeField(auto_now_add=True)
    approved_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, related_name="+")
    approved_at = models.DateTimeField(null=True)
    sent_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, related_name="+")
    sent_at = models.DateTimeField(null=True)
    received_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, related_name="+")
    received_at = models.DateTimeField(null=True)
    closed_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, related_name="+")
    closed_at = models.DateTimeField(null=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_transfer_tenant_id"),
                       models.UniqueConstraint(fields=["tenant", "number"], name="uniq_transfer_number")]
        indexes = [models.Index(fields=["tenant", "status"])]


class StockTransferLine(TenantScopedModel):
    transfer = models.ForeignKey(StockTransfer, on_delete=models.PROTECT, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="+")
    qty = models.DecimalField(**QTY)                       # asked for
    approved = models.DecimalField(**QTY, default=0)       # reserved until it is sent
    sent = models.DecimalField(**QTY, default=0)
    received = models.DecimalField(**QTY, default=0)
    lost = models.DecimalField(**QTY, default=0)           # written off after review
    returned = models.DecimalField(**QTY, default=0)       # went back to the sender after review

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_transferline_tenant_id"),
                       models.UniqueConstraint(fields=["transfer", "product"], name="uniq_transfer_product"),
                       models.CheckConstraint(condition=Q(qty__gt=0) & Q(approved__gte=0) & Q(received__gte=0) & Q(lost__gte=0) & Q(returned__gte=0)
                                              & Q(sent__gte=F("received") + F("lost") + F("returned")), name="transferline_quantities")]


# ---------- counting ----------
class StockCount(TenantScopedModel):
    class Scope(models.TextChoices):
        FULL = "full"
        CATEGORY = "category"
        LOCATION = "location"
        PRODUCTS = "products"
        CYCLE = "cycle"              # the products counted longest ago

    class Status(models.TextChoices):
        COUNTING = "counting"
        REVIEW = "review"
        APPROVED = "approved"
        CANCELLED = "cancelled"

    number = models.CharField(max_length=24)
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    scope = models.CharField(max_length=8, choices=Scope.choices, default=Scope.FULL)
    blind = models.BooleanField(default=True)      # the people counting do not see what the system expects
    note = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.COUNTING)
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, related_name="+")
    submitted_at = models.DateTimeField(null=True)
    closed_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, related_name="+")
    closed_at = models.DateTimeField(null=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_count_tenant_id"),
                       models.UniqueConstraint(fields=["tenant", "number"], name="uniq_count_number")]


class StockCountMember(TenantScopedModel):
    """Who was asked to count. Nobody listed = anyone allowed to count."""
    count = models.ForeignKey(StockCount, on_delete=models.CASCADE, related_name="members")
    membership = models.ForeignKey("tenancy.Membership", on_delete=models.PROTECT, related_name="+")

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["count", "membership"], name="uniq_count_member")]


class StockCountLine(TenantScopedModel):
    """One product (or one batch of it) to count. `expected` is what the system held at the moment of the last entry, so a sale
    during the count does not turn into a difference: the correction is counted − expected, applied to whatever is there then."""
    count = models.ForeignKey(StockCount, on_delete=models.PROTECT, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="+")
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    round = models.PositiveSmallIntegerField(default=1)      # a recount starts a new round; older entries stay as history
    counted = models.DecimalField(**QTY, null=True)
    expected = models.DecimalField(**QTY, null=True)
    moved = models.BooleanField(default=False)               # stock moved between its first and last entry: worth a recount
    counted_at = models.DateTimeField(null=True)
    adjusted = models.DecimalField(**QTY, null=True)         # what the approval changed

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_countline_tenant_id"),
                       models.UniqueConstraint(fields=["count", "product", "batch"], name="uniq_count_line", nulls_distinct=False)]


class StockCountEntry(TenantScopedModel):
    """One thing somebody typed or scanned. Never changed: a mistake is corrected by a minus entry or a recount."""
    line = models.ForeignKey(StockCountLine, on_delete=models.PROTECT, related_name="entries")
    round = models.PositiveSmallIntegerField()
    qty = models.DecimalField(**QTY)
    system_qty = models.DecimalField(**QTY)
    serial = models.ForeignKey(Serial, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    client_id = models.UUIDField()                           # made by the device: the same scan sent twice counts once
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "client_id"], name="uniq_count_entry_client"),
                       models.UniqueConstraint(fields=["line", "round", "serial"], condition=Q(serial__isnull=False), name="uniq_count_serial"),
                       models.CheckConstraint(condition=~Q(qty=0), name="countentry_nonzero")]


# ---------- procurement ----------
def _by(null=True):
    return models.ForeignKey("identity.User", on_delete=models.PROTECT, null=null, related_name="+")


class PurchaseRequest(TenantScopedModel):
    """A branch says what it needs; somebody else agrees; it becomes one or more orders or a request for quotations."""
    class Status(models.TextChoices):
        REQUESTED = "requested"
        APPROVED = "approved"
        REJECTED = "rejected"
        ORDERED = "ordered"
        CANCELLED = "cancelled"

    number = models.CharField(max_length=24)
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.REQUESTED)
    needed_on = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=300, blank=True)
    created_by = _by(null=False)
    created_at = models.DateTimeField(auto_now_add=True)
    decided_by = _by()
    decided_at = models.DateTimeField(null=True)
    decision_note = models.CharField(max_length=200, blank=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_purchreq_tenant_id"),
                       models.UniqueConstraint(fields=["tenant", "number"], name="uniq_purchreq_number")]


class PurchaseRequestLine(TenantScopedModel):
    request = models.ForeignKey(PurchaseRequest, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="+")
    qty = models.DecimalField(**QTY)           # in the product's own unit
    note = models.CharField(max_length=200, blank=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["request", "product"], name="uniq_purchreq_product"),
                       models.CheckConstraint(condition=Q(qty__gt=0), name="purchreqline_positive")]


class Rfq(TenantScopedModel):
    """Request for quotation: the same list sent to several suppliers, whose answers are typed in and compared."""
    class Status(models.TextChoices):
        OPEN = "open"
        AWARDED = "awarded"
        CANCELLED = "cancelled"

    number = models.CharField(max_length=24)
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    request = models.ForeignKey(PurchaseRequest, on_delete=models.PROTECT, null=True, blank=True, related_name="rfqs")
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.OPEN)
    answer_by = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=300, blank=True)
    created_by = _by(null=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_rfq_tenant_id"),
                       models.UniqueConstraint(fields=["tenant", "number"], name="uniq_rfq_number")]


class RfqLine(TenantScopedModel):
    rfq = models.ForeignKey(Rfq, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="+")
    qty = models.DecimalField(**QTY)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["rfq", "product"], name="uniq_rfq_product"),
                       models.UniqueConstraint(fields=["tenant", "id"], name="uniq_rfqline_tenant_id"),
                       models.CheckConstraint(condition=Q(qty__gt=0), name="rfqline_positive")]


class SupplierQuote(TenantScopedModel):
    """One supplier asked in an Rfq, and the answer once it is there."""
    rfq = models.ForeignKey(Rfq, on_delete=models.CASCADE, related_name="quotes")
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="+")
    answered_at = models.DateTimeField(null=True)
    valid_until = models.DateField(null=True, blank=True)
    lead_days = models.PositiveSmallIntegerField(null=True, blank=True)
    note = models.CharField(max_length=300, blank=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["rfq", "supplier"], name="uniq_rfq_supplier"),
                       models.UniqueConstraint(fields=["tenant", "id"], name="uniq_supplierquote_tenant_id")]


class SupplierQuoteLine(TenantScopedModel):
    quote = models.ForeignKey(SupplierQuote, on_delete=models.CASCADE, related_name="lines")
    line = models.ForeignKey(RfqLine, on_delete=models.CASCADE, related_name="offers")
    unit_cost = models.DecimalField(**COST)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["quote", "line"], name="uniq_quote_line"),
                       models.CheckConstraint(condition=Q(unit_cost__gte=0), name="quoteline_positive")]


class PurchaseOrder(TenantScopedModel):
    class Status(models.TextChoices):
        DRAFT = "draft"
        SUBMITTED = "submitted"      # waiting for approval; lines can no longer be changed
        APPROVED = "approved"        # may be sent to the supplier and received
        PARTIAL = "partial"          # something arrived
        RECEIVED = "received"        # everything arrived
        CLOSED = "closed"            # the rest will not come
        CANCELLED = "cancelled"

    number = models.CharField(max_length=24)
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="orders")
    request = models.ForeignKey(PurchaseRequest, on_delete=models.PROTECT, null=True, blank=True, related_name="orders")
    rfq = models.ForeignKey(Rfq, on_delete=models.PROTECT, null=True, blank=True, related_name="orders")
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.DRAFT)
    expected_on = models.DateField(null=True, blank=True)
    discount = models.DecimalField(**MONEY, default=0)       # on the whole order; shared over the lines by value
    total = models.DecimalField(**MONEY, default=0)          # after every discount
    note = models.CharField(max_length=300, blank=True)
    created_by = _by(null=False)
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_by = _by()
    submitted_at = models.DateTimeField(null=True)
    approved_by = _by()
    approved_at = models.DateTimeField(null=True)
    closed_by = _by()
    closed_at = models.DateTimeField(null=True)
    reason = models.CharField(max_length=200, blank=True)    # why it was sent back, closed or cancelled

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_po_tenant_id"),
                       models.UniqueConstraint(fields=["tenant", "number"], name="uniq_po_number"),
                       models.CheckConstraint(condition=Q(discount__gte=0) & Q(total__gte=0), name="po_amounts")]
        indexes = [models.Index(fields=["tenant", "status"])]


class PurchaseOrderLine(TenantScopedModel):
    """Ordered by the carton or by the piece. Stock and receipts are always in the product's own unit: base = qty × factor."""
    order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="+")
    unit_name = models.CharField(max_length=40, blank=True)      # empty: the product's own unit
    unit_factor = models.DecimalField(**QTY, default=1)
    qty = models.DecimalField(**QTY)
    unit_cost = models.DecimalField(**COST)                       # per ordered unit, before discounts
    discount = models.DecimalField(**MONEY, default=0)            # on this line
    net = models.DecimalField(**MONEY)                            # after its own discount and its share of the order's
    received = models.DecimalField(**QTY, default=0)              # in the product's own unit

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_poline_tenant_id"),
                       models.CheckConstraint(condition=Q(qty__gt=0) & Q(unit_factor__gt=0) & Q(unit_cost__gte=0) & Q(discount__gte=0) & Q(net__gte=0)
                                              & Q(received__gte=0) & Q(received__lte=F("qty") * F("unit_factor")), name="poline_quantities")]
        ordering = ["id"]

    @property
    def base_qty(self):
        return self.qty * self.unit_factor


class PurchaseInvoice(TenantScopedModel):
    """A supplier's invoice on its way to the books (services/invoices.py). It is no accounting document: stock and ledger know only the
    receipts and bills it leads to, so whatever waits here is in no report."""
    class Status(models.TextChoices):
        DRAFT = "draft"
        COUNTING = "counting"        # waiting for what really came
        ACCOUNTING = "accounting"    # counted; waiting for the accountant
        PARTIAL = "partial"          # what came is approved, the rest is a claim on the supplier
        APPROVED = "approved"
        CLOSED = "closed"            # all of it went back: there is nothing to bill
        CANCELLED = "cancelled"

    number = models.CharField(max_length=24)
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="invoices")
    order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, null=True, blank=True, related_name="invoices")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    version = models.PositiveIntegerField(default=1)            # an approval is of one version
    supplier_ref = models.CharField(max_length=60, blank=True)
    ref_note = models.CharField(max_length=200, blank=True)     # why a number the supplier used in another year is right
    invoice_date = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    discount = models.DecimalField(**MONEY, default=0)          # on the whole invoice; shared over the lines by value
    goods = models.DecimalField(**MONEY, default=0)             # the lines after every discount
    delivery = models.DecimalField(**MONEY, default=0)
    tax = models.DecimalField(**MONEY, default=0)               # on top of goods and delivery
    total = models.DecimalField(**MONEY, default=0)             # what the paper says; equal to goods + delivery + tax once it is sent
    taxed = models.DecimalField(**MONEY, default=0)             # how much of goods + delivery is billed, and the tax that went with it
    tax_billed = models.DecimalField(**MONEY, default=0)
    note = models.CharField(max_length=300, blank=True)
    reason = models.CharField(max_length=200, blank=True)       # why it was sent back or cancelled
    created_by = _by(null=False)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_by = _by()
    sent_at = models.DateTimeField(null=True)
    counted_by = _by()
    counted_at = models.DateTimeField(null=True)
    approved_by = _by()
    approved_at = models.DateTimeField(null=True)
    alone = models.BooleanField(default=False)                  # approved by somebody who also wrote or counted it: nobody else could
    # paid from the drawer when the goods came, before the approval: in the books at once, and looked at afterwards
    cash_paid = models.DecimalField(**MONEY, default=0, db_default=0)
    cash_on = models.DateField(null=True, blank=True)
    cash_by = _by()
    checked_by = _by()
    checked_at = models.DateTimeField(null=True, blank=True)
    cash_problem = models.BooleanField(default=False, db_default=False)
    check_note = models.CharField(max_length=200, blank=True, default="", db_default="")
    settled_by = _by()                                          # the problem was put right: until then it stays on the list
    settled_at = models.DateTimeField(null=True, blank=True)
    settled_note = models.CharField(max_length=200, blank=True, default="", db_default="")

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_purchaseinvoice_tenant_id"),
                       models.UniqueConstraint(fields=["tenant", "number"], name="uniq_purchaseinvoice_number"),
                       models.CheckConstraint(condition=Q(discount__gte=0) & Q(goods__gte=0) & Q(delivery__gte=0) & Q(tax__gte=0) & Q(total__gte=0)
                                              & Q(taxed__gte=0) & Q(tax_billed__gte=0) & Q(tax_billed__lte=F("tax")), name="purchaseinvoice_amounts"),
                       models.CheckConstraint(condition=Q(cash_paid=0, cash_on__isnull=True, cash_by__isnull=True, checked_by__isnull=True, cash_problem=False)
                                              | Q(cash_paid__gt=0, cash_on__isnull=False, cash_by__isnull=False), name="purchaseinvoice_cash"),
                       models.CheckConstraint(condition=Q(cash_problem=False) | (Q(checked_by__isnull=False) & ~Q(check_note="")), name="purchaseinvoice_cash_problem"),
                       models.CheckConstraint(condition=Q(settled_by__isnull=True, settled_at__isnull=True, settled_note="")
                                              | (Q(cash_problem=True, settled_by__isnull=False, settled_at__isnull=False) & ~Q(settled_note="")), name="purchaseinvoice_cash_settled"),
                       models.CheckConstraint(condition=Q(status__in=["draft", "cancelled"]) | (~Q(supplier_ref="") & Q(invoice_date__isnull=False)
                                              & Q(total=F("goods") + F("delivery") + F("tax"))), name="purchaseinvoice_complete")]
        indexes = [models.Index(fields=["tenant", "status"]), models.Index(fields=["supplier"])]


class PurchaseInvoiceLine(TenantScopedModel):
    """What the paper says, and how much of it came, was billed and was given up. All but qty are in the product's own unit."""
    invoice = models.ForeignKey(PurchaseInvoice, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="+")
    order_line = models.ForeignKey(PurchaseOrderLine, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    unit_name = models.CharField(max_length=40, blank=True)
    unit_factor = models.DecimalField(**QTY, default=1)
    qty = models.DecimalField(**QTY)
    unit_cost = models.DecimalField(**COST)
    discount = models.DecimalField(**MONEY, default=0)
    net = models.DecimalField(**MONEY)
    received = models.DecimalField(**QTY, default=0)
    billed = models.DecimalField(**QTY, default=0)               # received less what went back before the approval
    billed_value = models.DecimalField(**MONEY, default=0)       # its part of net in the bills, less what was credited for pieces that are replaced
    dropped = models.DecimalField(**QTY, default=0)              # never came, and is no longer claimed

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_purchaseinvoiceline_tenant_id"),
                       models.CheckConstraint(condition=Q(qty__gt=0) & Q(unit_factor__gt=0) & Q(unit_cost__gte=0) & Q(discount__gte=0) & Q(net__gte=0) & Q(billed__gte=0)
                                              & Q(billed__lte=F("received")) & Q(billed_value__gte=0) & Q(billed_value__lte=F("net")) & Q(dropped__gte=0) & Q(received__lte=F("qty") * F("unit_factor") - F("dropped")),
                                              name="purchaseinvoiceline_quantities")]
        ordering = ["id"]

    @property
    def base_qty(self):
        return self.qty * self.unit_factor

    @property
    def open_qty(self):
        return self.base_qty - self.received - self.dropped

    @property
    def claim(self):
        """What the pieces that have not come are worth on the paper."""
        return money(self.net - self.net * (self.base_qty - self.open_qty) / self.base_qty)


def paper_path(obj, _name):
    """A name nobody can guess; the one it came with is kept in the row."""
    return f"purchases/{obj.tenant_id}/{uuid.uuid4().hex}.{obj.kind}"


class PurchaseInvoiceFile(TenantScopedModel):
    """A picture or a PDF of the supplier's paper (services/papers.py)."""
    class Kind(models.TextChoices):
        JPG = "jpg"
        PDF = "pdf"

    invoice = models.ForeignKey(PurchaseInvoice, on_delete=models.PROTECT, related_name="files")
    file = models.FileField(upload_to=paper_path, max_length=200)
    kind = models.CharField(max_length=3, choices=Kind.choices)
    name = models.CharField(max_length=120)
    size = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64, blank=True)       # of the file as it was sent; empty once its invoice is cancelled, so the paper can be used again
    forget_on = models.DateField(null=True, blank=True)        # set when the invoice is cancelled
    created_by = _by(null=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "sha256"], condition=~Q(sha256=""), name="uniq_invoice_file")]
        indexes = [models.Index(fields=["forget_on"], condition=Q(forget_on__isnull=False), name="invoice_file_forget")]
        ordering = ["id"]


class InvoiceReceipt(TenantScopedModel):
    """Which receipts belong to which paper. Kept apart because a receipt itself never changes, and its invoice can come after it."""
    invoice = models.ForeignKey(PurchaseInvoice, on_delete=models.PROTECT, related_name="links")
    receipt = models.OneToOneField(GoodsReceipt, on_delete=models.PROTECT, related_name="paper")
    extra = models.BooleanField(default=False)      # pieces that came above what the invoice says
    created_at = models.DateTimeField(auto_now_add=True)


class InvoiceReceiptLine(TenantScopedModel):
    receipt_line = models.OneToOneField(GoodsReceiptLine, on_delete=models.PROTECT, related_name="paper")
    invoice_line = models.ForeignKey(PurchaseInvoiceLine, on_delete=models.PROTECT, related_name="came")
    value = models.DecimalField(**MONEY, null=True)      # what the bill charged for it, and for how many pieces; empty until it is billed
    qty = models.DecimalField(**QTY, null=True)
    paper_net = models.DecimalField(**MONEY, null=True)      # the line as it was when its price was taken for these goods; empty: another price was
    paper_qty = models.DecimalField(**QTY, null=True)


class InvoiceReplacement(TenantScopedModel):
    """Goods sent back that the supplier replaces: they are open again on the invoice, and billed when the new ones come."""
    invoice = models.ForeignKey(PurchaseInvoice, on_delete=models.PROTECT, related_name="replacements")
    supplier_return = models.OneToOneField("SupplierReturn", on_delete=models.PROTECT, related_name="replacement")
    created_by = _by(null=False)
    created_at = models.DateTimeField(auto_now_add=True)


class LandedCost(TenantScopedModel):
    """Freight, customs, insurance … on goods already received. It raises the cost of the goods; what is owed for it is an ordinary bill."""
    class Kind(models.TextChoices):
        FREIGHT = "freight"
        CUSTOMS = "customs"
        INSURANCE = "insurance"
        CLEARANCE = "clearance"
        OTHER = "other"

    class Method(models.TextChoices):
        VALUE = "value"
        QTY = "qty"

    number = models.CharField(max_length=24)
    kind = models.CharField(max_length=9, choices=Kind.choices)
    method = models.CharField(max_length=5, choices=Method.choices, default=Method.VALUE)
    bill = models.OneToOneField(SupplierBill, on_delete=models.PROTECT, related_name="landed_cost")
    note = models.CharField(max_length=200, blank=True)
    created_by = _by(null=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_landed_tenant_id"),
                       models.UniqueConstraint(fields=["tenant", "number"], name="uniq_landed_number")]


class LandedCostLine(TenantScopedModel):
    landed_cost = models.ForeignKey(LandedCost, on_delete=models.PROTECT, related_name="lines")
    receipt_line = models.ForeignKey(GoodsReceiptLine, on_delete=models.PROTECT, related_name="landed")
    amount = models.DecimalField(**MONEY)
    to_stock = models.DecimalField(**MONEY)       # the rest went to cost of sales: those pieces were already sold

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(condition=Q(amount__gte=0) & Q(to_stock__gte=0) & Q(to_stock__lte=F("amount")), name="landedline_amounts")]


class SupplierReturn(TenantScopedModel):
    """Goods sent back to the supplier: a debit note at the price paid for them. before_bill: the supplier had not invoiced the
    receipt yet, so the return lowers what the invoice should say instead of what is owed."""
    number = models.CharField(max_length=24)
    receipt = models.ForeignKey(GoodsReceipt, on_delete=models.PROTECT, related_name="returns")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    before_bill = models.BooleanField()
    returned_on = models.DateField()
    total = models.DecimalField(**MONEY)
    tax = models.DecimalField(**MONEY, default=0)      # inside total: the bill's input tax on these goods, given back
    reason = models.CharField(max_length=200)
    created_by = _by(null=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_supplierreturn_tenant_id"),
                       models.UniqueConstraint(fields=["tenant", "number"], name="uniq_supplierreturn_number"),
                       models.CheckConstraint(condition=Q(total__gte=0), name="supplierreturn_positive")]


class SupplierReturnLine(TenantScopedModel):
    supplier_return = models.ForeignKey(SupplierReturn, on_delete=models.PROTECT, related_name="lines")
    receipt_line = models.ForeignKey(GoodsReceiptLine, on_delete=models.PROTECT, related_name="returns")
    qty = models.DecimalField(**QTY)
    amount = models.DecimalField(**MONEY)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(condition=Q(qty__gt=0) & Q(amount__gte=0), name="supplierreturnline_positive")]


class SupplierRefund(TenantScopedModel):
    """Money the supplier gave back for a debit note."""
    class Method(models.TextChoices):
        TRANSFER = "transfer"
        CASH = "cash"

    supplier_return = models.ForeignKey(SupplierReturn, on_delete=models.PROTECT, related_name="refunds")
    amount = models.DecimalField(**MONEY)
    received_on = models.DateField()
    method = models.CharField(max_length=8, choices=Method.choices)
    cash_session = models.ForeignKey("pos.CashSession", on_delete=models.PROTECT, null=True, blank=True, related_name="supplier_refunds")
    reference = models.CharField(max_length=60, blank=True)
    created_by = _by(null=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="supplierrefund_positive"),
                       models.CheckConstraint(condition=Q(method="cash", cash_session__isnull=False) | (~Q(method="cash") & ~Q(reference="")),
                                              name="supplierrefund_source")]


class StockTask(TenantScopedModel):
    """Work handed to someone on the shop floor or in a warehouse: count this, receive that order, check the dates. A task moves no
    stock itself; at most it points at the document to work on."""
    class Kind(models.TextChoices):
        COUNT = "count"
        RECEIVE = "receive"
        TRANSFER = "transfer"
        EXPIRY = "expiry"
        SHELF = "shelf"
        OTHER = "other"

    class Status(models.TextChoices):
        OPEN = "open"
        DONE = "done"
        CANCELLED = "cancelled"

    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    title = models.CharField(max_length=120)
    note = models.CharField(max_length=500, blank=True)
    assigned_to = models.ForeignKey("tenancy.Membership", on_delete=models.PROTECT, null=True, blank=True, related_name="+")   # empty = anyone of the branch
    due_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.OPEN)
    count = models.ForeignKey(StockCount, on_delete=models.PROTECT, null=True, blank=True, related_name="tasks")
    order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, null=True, blank=True, related_name="tasks")
    transfer = models.ForeignKey(StockTransfer, on_delete=models.PROTECT, null=True, blank=True, related_name="tasks")
    result = models.CharField(max_length=300, blank=True)       # what the person wrote when closing it
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    closed_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(condition=Q(status="open", closed_at__isnull=True) | (~Q(status="open") & Q(closed_at__isnull=False)), name="stocktask_closed_when")]
        indexes = [models.Index(fields=["tenant", "branch", "status"])]
