"""Products, stock per branch at weighted-average cost, suppliers and purchasing (architecture §6.2 examples 2, 8).
Stock never goes negative (policy default). Moves are immutable; corrections are new moves."""
from django.db import models
from django.db.models import Q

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
    is_active = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_unit_tenant_id"),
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
    warranty_months = models.PositiveSmallIntegerField(default=0)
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


class StockLevel(TenantScopedModel):
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="levels")
    qty = models.DecimalField(**QTY, default=0)
    avg_cost = models.DecimalField(**COST, default=0)

    class Meta(TenantScopedModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["branch", "product"], name="uniq_stock_level"),
            models.CheckConstraint(condition=Q(qty__gte=0), name="stock_not_negative"),
        ]


class StockMove(TenantScopedModel):
    class Kind(models.TextChoices):
        RECEIPT = "receipt"
        SALE = "sale"
        RETURN = "return"
        ADJUST = "adjust"
        CONSUME = "consume"

    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="moves")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    qty = models.DecimalField(**QTY)              # + in, − out
    unit_cost = models.DecimalField(**COST)
    value = models.DecimalField(**MONEY)          # qty × unit_cost, signed
    source_type = models.CharField(max_length=40, blank=True)
    source_id = models.CharField(max_length=40, blank=True)
    reason = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(condition=~Q(qty=0), name="stockmove_nonzero")]
        indexes = [models.Index(fields=["tenant", "branch", "product", "created_at"])]


class Supplier(TenantScopedModel):
    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_supplier_tenant_id")]


class GoodsReceipt(TenantScopedModel):
    number = models.CharField(max_length=24)
    branch = models.ForeignKey("tenancy.Branch", on_delete=models.PROTECT, related_name="+")
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="receipts")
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
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="+")
    qty = models.DecimalField(**QTY)
    unit_cost = models.DecimalField(**COST)
    line_total = models.DecimalField(**MONEY)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(condition=Q(qty__gt=0) & Q(unit_cost__gte=0), name="grnline_positive")]


class SupplierBill(TenantScopedModel):
    """The supplier's invoice for a receipt. Its amount must match the received value (price differences are
    an accountant's decision, see ARCHITECTURE §6.2 ex. 8 — not booked automatically)."""
    receipt = models.OneToOneField(GoodsReceipt, on_delete=models.PROTECT, related_name="bill")
    supplier_ref = models.CharField(max_length=60)
    bill_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    amount = models.DecimalField(**MONEY)
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_bill_tenant_id")]


class SupplierPayment(TenantScopedModel):
    class Method(models.TextChoices):
        TRANSFER = "transfer"   # bank / transfer: needs a reference
        CASH = "cash"           # handed out of the branch's open cash drawer (lowers the expected cash)

    bill = models.ForeignKey(SupplierBill, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(**MONEY)
    paid_on = models.DateField()
    method = models.CharField(max_length=8, choices=Method.choices, default=Method.TRANSFER)
    cash_session = models.ForeignKey("pos.CashSession", on_delete=models.PROTECT, null=True, blank=True, related_name="supplier_payments")
    reference = models.CharField(max_length=60, blank=True)
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="supplierpayment_positive"),
                       models.CheckConstraint(condition=~Q(method="cash") | Q(cash_session__isnull=False), name="supplierpay_cash_needs_session"),
                       models.CheckConstraint(condition=Q(method="cash") | ~Q(reference=""), name="supplierpay_transfer_needs_ref")]
