"""The retail catalogue: categories, brands, units, products with variants and barcodes, price lists.
Each endpoint belongs to a feature; a company without it gets feature_disabled, whatever its screens show."""
from datetime import date
from decimal import Decimal
from types import FunctionType

from django.db import IntegrityError, transaction
from django.db.models import Prefetch, ProtectedError, Q, Sum
from django.http import FileResponse, Http404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import get_object_or_404
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services.log import record as audit
from apps.core.dates import day_bounds
from apps.core.errors import DomainError
from apps.core.money import qty_text
from apps.customers.models import Customer, CustomerGroup
from apps.customers.services.groups import has_credit
from apps.features.services import resolve
from apps.inventory.models import (Barcode, Brand, PriceChange, PriceList, PriceListItem, Product, ProductCategory, ProductUnit, ScaleFormat,
                                   StockLevel, Supplier, Unit, Warehouse)
from apps.inventory.services.stock import find_serial
from apps.inventory.services import barcodes, history, pricing, stock
from apps.inventory.services import products as svc
from apps.inventory.services.units import STANDARD, ensure_units
from apps.tenancy.api.base import TenantAPIView, branch_for
from apps.tenancy.context import get_tenant_id
from apps.tenancy.models import Branch

MONEY = dict(max_digits=18, decimal_places=3, min_value=0)
QTY = dict(max_digits=12, decimal_places=3, min_value=0)
EDIT = "inventory.adjust"
PRICES = "catalog.price.change"


class Ref(serializers.PrimaryKeyRelatedField):
    """A reference to another row of the same company; anything else does not exist."""
    def __init__(self, model=None, **kw):
        self.model = model
        if not kw.get("read_only"):
            kw["queryset"] = model.unscoped.none()
        super().__init__(**kw)

    def get_queryset(self):
        return self.model.objects.all() if get_tenant_id() else self.model.unscoped.none()


def _save(s, code):
    """Save a serializer; a clash with a unique rule becomes a readable error."""
    try:
        with transaction.atomic():
            return s.save()
    except IntegrityError:
        raise DomainError(code=code)


def _page(request, qs, serialize):
    def num(key, default, top):
        try:
            return min(max(int(request.query_params.get(key, default)), 1), top)
        except ValueError:
            return default
    page, size = num("page", 1, 100_000), num("page_size", 50, 200)
    return {"count": qs.count(), "page": page, "page_size": size, "results": serialize(qs[(page - 1) * size:page * size])}


def paged(request, qs, one) -> dict:
    """A page of rows, each turned into a dict by `one`."""
    return _page(request, qs, lambda rows: [one(x) for x in rows])


# ---------- simple lists ----------
class ProductCategorySerializer(serializers.ModelSerializer):
    parent = Ref(ProductCategory, required=False, allow_null=True)

    class Meta:
        model = ProductCategory
        fields = ["id", "parent", "name_ar", "name_en", "sort", "is_active"]

    def validate_parent(self, parent):
        seen, cur = {self.instance.id} if self.instance else set(), parent
        while cur is not None:
            if cur.id in seen:
                raise serializers.ValidationError("a category cannot be inside itself")
            seen.add(cur.id)
            cur = cur.parent
        if parent is not None and len(seen) - (1 if self.instance else 0) > 3:
            raise serializers.ValidationError("at most four levels")
        return parent


class BrandSerializer(serializers.ModelSerializer):
    class Meta:
        model = Brand
        fields = ["id", "name_ar", "name_en", "manufacturer", "is_active"]


class UnitSerializer(serializers.ModelSerializer):
    class Meta:
        model = Unit
        fields = ["id", "code", "name_ar", "name_en", "decimals", "size", "is_active"]
        extra_kwargs = {"decimals": {"max_value": 3}, "size": {"min_value": Decimal("0.001")}}

    def validate_decimals(self, v):
        if self.instance and v < self.instance.decimals and Product.objects.filter(base_unit=self.instance).exists():
            raise serializers.ValidationError("products already use this unit")   # stock may hold fractions already
        return v


class GroupSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomerGroup
        fields = ["id", "name_ar", "name_en", "wholesale", "is_active", "credit_limit", "payment_days"]
        extra_kwargs = {"credit_limit": {"min_value": 0}, "payment_days": {"max_value": 365}}

    def validate(self, d):
        """Credit terms and wholesale prices are for whoever may set them; the rest of a group is ordinary customer work."""
        request = self.context.get("request")
        if d.get("wholesale", False) and not getattr(self.instance, "wholesale", False) and (request is None or not request.membership.has_perm(PRICES)):
            raise PermissionDenied(f"Missing permission: {PRICES}")
        if self.instance is not None and has_credit(self.instance) and d.get("is_active", self.instance.is_active) != self.instance.is_active and (
                request is None or not request.membership.has_perm("customers.credit")):
            raise PermissionDenied("Missing permission: customers.credit")      # switched off, the group's limit is gone
        if any(k in d and d[k] != getattr(self.instance, k, None) for k in ("credit_limit", "payment_days")):
            if request is None or not request.membership.has_perm("customers.credit"):
                raise PermissionDenied("Missing permission: customers.credit")
            resolve.require(request.tenant_id, "credit_limits")
        return d


class ScaleFormatSerializer(serializers.ModelSerializer):
    class Meta:
        model = ScaleFormat
        fields = ["id", "prefix", "item_digits", "holds", "value_digits", "value_decimals", "is_active"]

    def validate(self, d):
        get = lambda k, default: d.get(k, getattr(self.instance, k, default) if self.instance else default)   # noqa: E731
        prefix = get("prefix", "")
        if not (prefix.isdigit() and prefix.isascii()) or prefix[:1] != "2" or prefix.startswith(barcodes.INTERNAL_PREFIX):
            raise serializers.ValidationError({"prefix": "scale labels start with 20 to 28"})
        if len(prefix) + get("item_digits", 5) + get("value_digits", 5) != 12:
            raise serializers.ValidationError({"value_digits": "prefix, item and value must make 12 digits"})
        return d


class _ListView(TenantAPIView):
    model = serializer = None
    order = ("name_ar",)
    exists_code = "name_exists"

    def get(self, request):
        return Response(self.serializer(self.model.objects.order_by(*self.order), many=True).data)

    def post(self, request):
        s = self.serializer(data=request.data, context={"request": request})
        s.is_valid(raise_exception=True)
        return Response(self.serializer(_save(s, self.exists_code)).data, status=status.HTTP_201_CREATED)


class _ItemView(TenantAPIView):
    model = serializer = None
    exists_code = "name_exists"

    def patch(self, request, pk):
        s = self.serializer(get_object_or_404(self.model.objects.all(), pk=pk), data=request.data, partial=True, context={"request": request})
        s.is_valid(raise_exception=True)
        return Response(self.serializer(_save(s, self.exists_code)).data)

    def delete(self, request, pk):
        obj = get_object_or_404(self.model.objects.all(), pk=pk)
        try:
            with transaction.atomic():
                obj.delete()
        except (ProtectedError, IntegrityError):
            raise DomainError(code="in_use")     # switch it off instead
        return Response(status=status.HTTP_204_NO_CONTENT)


def _own(fn):
    """A copy of the method, so each view documents itself."""
    return FunctionType(fn.__code__, fn.__globals__, fn.__name__, fn.__defaults__, fn.__closure__)


def _crud(name, model_, ser, feature, write=EDIT, read="inventory.view", order_=("name_ar",), code="name_exists"):
    """The two views (list + one) of a small table."""
    base = dict(__module__=__name__, model=model_, serializer=ser, required_feature=feature, exists_code=code)
    lst = type(f"{name}ListView", (_ListView,), base | {
        "order": order_, "required_permissions": {"GET": read, "POST": write},
        "get": extend_schema(responses=ser(many=True), operation_id=f"retail_{name.lower()}_list")(_own(_ListView.get)),
        "post": extend_schema(request=ser, responses={201: ser})(_own(_ListView.post))})
    one = type(f"{name}ItemView", (_ItemView,), base | {
        "required_permissions": {"PATCH": write, "DELETE": write},
        "patch": extend_schema(request=ser, responses=ser)(_own(_ItemView.patch)), "delete": extend_schema(responses={204: None})(_own(_ItemView.delete))})
    return lst, one


CategoriesView, CategoryView = _crud("Category", ProductCategory, ProductCategorySerializer, "product_catalogue", order_=("sort", "name_ar"))
BrandsView, BrandView = _crud("Brand", Brand, BrandSerializer, "product_catalogue")
UnitsView, UnitView = _crud("Unit", Unit, UnitSerializer, "product_catalogue", order_=("id",))
GroupsView, GroupView = _crud("Group", CustomerGroup, GroupSerializer, "customer_groups", write="customers.manage", read="customers.view")
ScaleFormatsView, ScaleFormatView = _crud("ScaleFormat", ScaleFormat, ScaleFormatSerializer, "weighed_products", order_=("prefix",), code="prefix_exists")


class StandardUnitsView(TenantAPIView):
    """Add the usual units (piece, carton, kilo…) that are not there yet."""
    required_feature = "product_catalogue"
    required_permissions = {"POST": EDIT}

    @extend_schema(request=None, responses={201: UnitSerializer(many=True)})
    def post(self, request):
        ensure_units(STANDARD)
        return Response(UnitSerializer(Unit.objects.order_by("id"), many=True).data, status=status.HTTP_201_CREATED)


# ---------- products ----------
class BarcodeIn(serializers.Serializer):
    code = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")    # empty = make one
    kind = serializers.ChoiceField(choices=Barcode.Kind.choices, required=False, allow_null=True)
    unit_id = serializers.IntegerField(required=False, allow_null=True)


class UnitRowIn(serializers.Serializer):
    unit = Ref(Unit)
    factor = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001"))
    price = serializers.DecimalField(**MONEY, required=False, allow_null=True)
    for_sale = serializers.BooleanField(default=True)
    for_purchase = serializers.BooleanField(default=True)


class ComponentIn(serializers.Serializer):
    component = Ref(Product)
    qty = serializers.DecimalField(**QTY)


class SupplierItemIn(serializers.Serializer):
    supplier = Ref(Supplier)
    code = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    cost = serializers.DecimalField(max_digits=18, decimal_places=6, min_value=0, required=False, allow_null=True)


NEEDS = {"units": "units", "track_serial": "serials", "track_batch": "batches", "track_expiry": "expiry", "warranty_months": "warranty",
         "wholesale_price": "wholesale_pricing", "plu": "weighed_products", "barcodes": "barcode"}


class RetailProductIn(serializers.ModelSerializer):
    category = Ref(ProductCategory, required=False, allow_null=True)
    brand = Ref(Brand, required=False, allow_null=True)
    base_unit = Ref(Unit, required=False, allow_null=True)
    default_supplier = Ref(Supplier, required=False, allow_null=True)
    sku = serializers.CharField(max_length=40, required=False, allow_blank=True)
    names = serializers.DictField(child=serializers.CharField(max_length=120), required=False)
    tags = serializers.ListField(child=serializers.CharField(max_length=40), required=False, max_length=30)
    attributes = serializers.DictField(child=serializers.CharField(max_length=60), required=False)
    barcodes = BarcodeIn(many=True, required=False)
    units = UnitRowIn(many=True, required=False)
    components = ComponentIn(many=True, required=False)
    supplier_items = SupplierItemIn(many=True, required=False)

    class Meta:
        model = Product
        fields = ["sku", "name_ar", "name_en", "names", "type", "kind", "attributes", "category", "brand", "base_unit", "default_supplier",
                  "description_ar", "description_en", "tags", "origin_country", "tax_category", "sale_price", "open_price", "purchase_price",
                  "wholesale_price", "min_price", "max_discount_percent", "reorder_level", "min_stock", "max_stock", "track_serial",
                  "track_batch", "track_expiry", "warranty_months", "restricted", "plu", "is_favorite", "is_active", "barcodes", "units", "components", "supplier_items"]
        extra_kwargs = {"sale_price": {"min_value": 0}, "wholesale_price": {"min_value": 0}, "min_price": {"min_value": 0}, "purchase_price": {"min_value": 0},
                        "reorder_level": {"min_value": 0}, "min_stock": {"min_value": 0}, "max_stock": {"min_value": 0},
                        "max_discount_percent": {"min_value": 0, "max_value": 100}}

    def validate_attributes(self, v):
        if self.instance is not None and self.instance.type == "variable":
            raise serializers.ValidationError("change the variants instead")
        return v

    def validate_plu(self, v):
        if v and not (v.isascii() and v.isdigit()):
            raise serializers.ValidationError("digits only")
        return v


def _products():
    return (Product.objects.select_related("category", "brand", "base_unit", "default_supplier")
            .prefetch_related(Prefetch("units", ProductUnit.objects.filter(is_active=True).select_related("unit")), "barcodes",
                              "components__component", "supplier_items__supplier", "levels__warehouse", "variants"))


def product_out(p: Product, *, branch_id=None, cost=False, full=False) -> dict:
    s = lambda v: str(v) if v is not None else None     # noqa: E731
    here = [lv for lv in p.levels.all() if branch_id is None or lv.branch_id == branch_id]
    levels = [lv for lv in here if lv.warehouse_id is None]                         # the shelf: what a till can sell
    stored = [lv for lv in here if lv.warehouse_id and lv.warehouse.kind in Warehouse.GOOD]
    out = {"id": p.id, "sku": p.sku, "name_ar": p.name_ar, "name_en": p.name_en, "type": p.type, "kind": p.kind, "parent": p.parent_id,
           "attributes": p.attributes, "category": p.category_id, "category_name": p.category.name_ar if p.category_id else "",
           "category_name_en": (p.category.name_en or p.category.name_ar) if p.category_id else "",
           "brand": p.brand_id, "brand_name": p.brand.name_ar if p.brand_id else "", "base_unit": p.base_unit_id,
           "unit_name": p.base_unit.name_ar if p.base_unit_id else "", "unit_name_en": (p.base_unit.name_en or p.base_unit.name_ar) if p.base_unit_id else "",
           "decimals": p.base_unit.decimals if p.base_unit_id else 0, "sale_price": s(p.sale_price), "open_price": p.open_price,
           "is_active": p.is_active, "stocked": p.stocked, "stock": qty_text(sum((lv.available for lv in levels), Decimal("0"))) if p.stocked else None,
           "stored": qty_text(sum((lv.qty for lv in stored), Decimal("0"))) if p.stocked else None, "track_serial": p.track_serial, "track_batch": p.track_batch,
           "is_favorite": p.is_favorite, "reorder_level": s(p.reorder_level), "image_url": f"/api/v1/public/product-images/{p.image_key}" if p.image_key else "",
           "barcodes": [{"id": b.id, "code": b.code, "kind": b.kind, "product_unit": b.product_unit_id, "is_primary": b.is_primary}
                        for b in sorted(p.barcodes.all(), key=lambda b: (not b.is_primary, b.id))],
           "units": [{"id": u.id, "unit": u.unit_id, "name_ar": u.unit.name_ar, "name_en": u.unit.name_en or u.unit.name_ar, "factor": qty_text(u.factor),
                      "decimals": u.unit.decimals, "price": s(u.price), "for_sale": u.for_sale, "for_purchase": u.for_purchase} for u in p.units.all()],
           "variant_count": len(p.variants.all()) if p.type == "variable" else 0}
    if cost:
        out |= {"purchase_price": s(p.purchase_price), "avg_cost": s(stock.average(here))}
    if full:
        out |= {"names": p.names, "tags": p.tags, "description_ar": p.description_ar, "description_en": p.description_en,
                "origin_country": p.origin_country, "tax_category": p.tax_category, "default_supplier": p.default_supplier_id,
                "wholesale_price": s(p.wholesale_price), "min_price": s(p.min_price), "max_discount_percent": s(p.max_discount_percent),
                "min_stock": s(p.min_stock), "max_stock": s(p.max_stock),
                "track_expiry": p.track_expiry, "warranty_months": p.warranty_months, "restricted": p.restricted, "plu": p.plu,
                "components": [{"component": c.component_id, "name_ar": c.component.name_ar, "qty": qty_text(c.qty)} for c in p.components.all()],
                "supplier_items": [{"supplier": x.supplier_id, "name": x.supplier.name, "code": x.code, **({"cost": s(x.cost)} if cost else {})}
                                   for x in p.supplier_items.all()]}
    return out


# purchase documents show what the salon pays: for whoever records purchases or may see costs
SEE_PURCHASES = ("inventory.purchase", "report.view.cost_profit")


def _sees_cost(request) -> bool:
    """What goods cost is for those who order them and those who see profit. Keeping stock or selling needs neither."""
    return any(request.membership.has_perm(p) for p in ("report.view.cost_profit", "inventory.order", "inventory.order.approve"))


def _allowed(request, data: dict, product=None):
    """Fields that belong to a feature the company does not have, and prices for someone who may not change them."""
    usable = resolve.anywhere(request.tenant_id)
    for key, feature in NEEDS.items():
        if data.get(key) and feature not in usable:
            resolve.require(request.tenant_id, feature)
    kind = {"weighted": "weighed_products", "variable": "variants"}.get(data.get("type"))
    if kind and kind not in usable:
        resolve.require(request.tenant_id, kind)
    if product is not None and not request.membership.has_perm(PRICES):
        changed = [f for f in (*svc.PRICE_FIELDS, "open_price", "max_discount_percent") if f in data and data[f] != getattr(product, f)]
        if "units" in data:
            have, rows = {u.unit_id: u for u in product.units.all()}, data["units"] or ()
            kept = {r["unit"].id for r in rows}
            if any(svc.reprices(have.get(r["unit"].id), r) for r in rows) or any(u.is_active and u.unit_id not in kept for u in have.values()):
                changed.append("units")
        if changed:
            raise PermissionDenied("Changing prices needs the price permission")


def filter_products(params):
    qs = _products()
    if q := params.get("q", "").strip():
        qs = qs.filter(Q(name_ar__icontains=q) | Q(name_en__icontains=q) | Q(sku__icontains=q)
                       | Q(id__in=Barcode.objects.filter(code__startswith=q).values("product_id")))
    if (cat := params.get("category", "")).isdigit():
        ids, todo = set(), [int(cat)]
        while todo:
            ids |= set(todo)
            todo = list(ProductCategory.objects.filter(parent_id__in=todo).exclude(id__in=ids).values_list("id", flat=True))
        qs = qs.filter(category_id__in=ids)
    if params.get("brand", "").isdigit():
        qs = qs.filter(brand_id=params["brand"])
    if params.get("type") in Product.Type.values:
        qs = qs.filter(type=params["type"])
    if params.get("active", "true") in ("true", "false"):
        qs = qs.filter(is_active=params.get("active", "true") == "true")
    if params.get("favorite") == "true":
        qs = qs.filter(is_favorite=True)
    if params.get("till") == "true":          # what a till can put in a cart; models only where their variants can be chosen
        priced = Q(sale_price__isnull=False) | Q(open_price=True)
        qs = qs.filter(priced | Q(type="variable") if params.get("models") == "true" else priced & ~Q(type="variable"), kind="retail")
    if params.get("parent", "").isdigit():
        qs = qs.filter(parent_id=params["parent"])
    elif params.get("models") == "true":       # the catalogue screen: variants are shown under their model
        qs = qs.filter(parent__isnull=True)
    return qs


class RetailProductsView(TenantAPIView):
    required_feature = "product_catalogue"
    required_permissions = {"GET": "inventory.view", "POST": EDIT}

    @extend_schema(operation_id="retail_products_list", parameters=[OpenApiParameter(n, t) for n, t in (
        ("q", str), ("category", int), ("brand", int), ("type", str), ("active", bool), ("parent", int), ("models", bool), ("branch_id", int), ("favorite", bool), ("till", bool),
        ("page", int), ("page_size", int))], responses=dict)
    def get(self, request):
        b = request.query_params.get("branch_id")
        branch_id = branch_for(request, b).id if b else None
        cost = _sees_cost(request)
        return Response(_page(request, filter_products(request.query_params).order_by("name_ar", "id"),
                              lambda rows: [product_out(p, branch_id=branch_id, cost=cost) for p in rows]))

    @extend_schema(request=RetailProductIn, responses={201: dict})
    def post(self, request):
        s = RetailProductIn(data=request.data)
        s.is_valid(raise_exception=True)
        _allowed(request, s.validated_data)
        p = svc.save(None, s.validated_data, user=request.user)
        return Response(product_out(_products().get(id=p.id), cost=_sees_cost(request), full=True), status=status.HTTP_201_CREATED)


class RetailProductView(TenantAPIView):
    required_feature = "product_catalogue"
    required_permissions = {"GET": "inventory.view", "PATCH": EDIT}

    @extend_schema(operation_id="retail_products_one", responses=dict)
    def get(self, request, pk):
        p = get_object_or_404(_products(), pk=pk)
        cost = _sees_cost(request)
        out = product_out(p, cost=cost, full=True)
        out["variants"] = [product_out(v, cost=cost) for v in _products().filter(parent=p).order_by("id")]
        return Response(out)

    @extend_schema(request=RetailProductIn, responses=dict)
    def patch(self, request, pk):
        with transaction.atomic():
            p = get_object_or_404(Product.objects.select_for_update(), pk=pk)
            s = RetailProductIn(p, data=request.data, partial=True)
            s.is_valid(raise_exception=True)
            _allowed(request, s.validated_data, p)
            svc.save(p, s.validated_data, user=request.user)
        return Response(product_out(_products().get(id=pk), cost=_sees_cost(request), full=True))


class VariantsIn(serializers.Serializer):
    axes = serializers.DictField(child=serializers.ListField(child=serializers.CharField(max_length=40), max_length=60))
    sale_price = serializers.DecimalField(**MONEY, required=False, allow_null=True)
    with_barcodes = serializers.BooleanField(default=False)


class VariantsView(TenantAPIView):
    """Make every combination of size, colour… at once. Existing ones stay as they are."""
    required_feature = "variants"
    required_permissions = {"POST": EDIT}

    @extend_schema(request=VariantsIn, responses={201: dict})
    def post(self, request, pk):
        parent = get_object_or_404(Product.objects.all(), pk=pk)
        s = VariantsIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        if v["with_barcodes"]:
            resolve.require(request.tenant_id, "barcode")
        made = svc.generate_variants(parent, v["axes"], user=request.user, sale_price=v.get("sale_price"), with_barcodes=v["with_barcodes"])
        return Response({"created": len(made), "variants": [product_out(x) for x in _products().filter(parent=parent).order_by("id")]},
                        status=status.HTTP_201_CREATED)


class BarcodeAddIn(serializers.Serializer):
    code = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")
    kind = serializers.ChoiceField(choices=Barcode.Kind.choices, required=False, allow_null=True)
    product_unit = Ref(ProductUnit, required=False, allow_null=True)
    primary = serializers.BooleanField(default=False)


class ProductBarcodesView(TenantAPIView):
    """Add a barcode, or leave the code empty to have the shop's own made."""
    required_feature = "barcode"
    required_permissions = {"POST": EDIT}

    @extend_schema(request=BarcodeAddIn, responses={201: dict})
    def post(self, request, pk):
        p = get_object_or_404(Product.objects.all(), pk=pk)
        s = BarcodeAddIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        with transaction.atomic():
            b = svc.add_barcode(p, v["code"], v.get("kind"), v.get("product_unit"), v["primary"])
        audit("inventory.barcode_added", tenant_id=p.tenant_id, actor=request.user, obj=p, data={"barcode": b.code})
        return Response({"id": b.id, "code": b.code, "kind": b.kind, "product_unit": b.product_unit_id, "is_primary": b.is_primary}, status=status.HTTP_201_CREATED)


class BarcodeView(TenantAPIView):
    required_feature = "barcode"
    required_permissions = {"DELETE": EDIT}

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        b = get_object_or_404(Barcode.objects.select_related("product"), pk=pk)
        audit("inventory.barcode_removed", tenant_id=b.tenant_id, actor=request.user, obj=b.product, data={"barcode": b.code})
        b.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ScanView(TenantAPIView):
    """One indexed lookup: what is this code, what does it cost here, how much is left."""
    required_feature = "barcode"
    required_permissions = {"GET": "inventory.view"}

    @extend_schema(parameters=[OpenApiParameter("code", str, required=True), OpenApiParameter("branch_id", int, required=True),
                               OpenApiParameter("customer_id", int)], responses=dict)
    def get(self, request):
        branch = branch_for(request, request.query_params.get("branch_id"))
        resolve.require(request.tenant_id, "barcode", branch_id=branch.id)
        code, serial = request.query_params.get("code"), None
        try:
            hit = barcodes.scan(code)
        except DomainError:
            serial = find_serial(code)            # the piece's own number was scanned instead of the product's barcode
            if serial is None:
                raise
            hit = {"product": serial.product, "unit": None, "qty": None, "price": None}
        cust = request.query_params.get("customer_id", "")
        customer = Customer.objects.select_related("group").filter(id=cust).first() if cust.isdigit() else None
        p, unit = _products().get(id=hit["product"].id), hit["unit"]
        qty = hit["qty"] or Decimal("1")
        price = pricing.Pricer(branch, customer).price(p, qty, unit)
        return Response({"product": product_out(p, branch_id=branch.id), "serial": serial.serial if serial else None,
                         "serial_status": serial.status if serial else None, "unit_id": unit.id if unit else None, "qty": qty_text(hit["qty"]) if hit["qty"] else None,
                         "label_price": str(hit["price"]) if hit["price"] is not None else None,
                         "price": str(price.amount) if price.amount is not None else None, "rule": price.rule if _sees_cost(request) else pricing.public(price.rule)})


class ProductImageView(TenantAPIView):
    parser_classes = [MultiPartParser]
    required_feature = "product_catalogue"
    required_permissions = {"POST": EDIT, "DELETE": EDIT}

    @extend_schema(request={"multipart/form-data": OpenApiTypes.OBJECT}, responses=dict)
    def post(self, request, pk):
        p = get_object_or_404(Product.objects.all(), pk=pk)
        f = request.FILES.get("file")
        if f is None:
            raise DomainError(code="image_invalid")
        svc.store_image(p, f)
        return Response({"image_url": f"/api/v1/public/product-images/{p.image_key}"})

    @extend_schema(responses=dict)
    def delete(self, request, pk):
        svc.remove_image(get_object_or_404(Product.objects.all(), pk=pk))
        return Response({"image_url": ""})


class PublicProductImageView(APIView):
    """The picture behind an address nobody can guess (a random key, changed with every upload). A suspended company's are hidden."""
    permission_classes = [AllowAny]
    authentication_classes = [SessionAuthentication]      # only to know a company's own people while it waits for approval

    @extend_schema(responses={200: OpenApiTypes.BINARY})
    def get(self, request, key):
        from apps.tenancy.models import Tenant
        from apps.tenancy.services.review import picture_cache
        p = Product.unscoped.filter(image_key=key).exclude(image="").first()
        if p is None or (getattr(request, "domain_tenant_id", None) and p.tenant_id != request.domain_tenant_id):
            raise Http404
        if not Tenant.objects.filter(id=p.tenant_id).exclude(status=Tenant.Status.SUSPENDED).exists():
            raise Http404
        cache = picture_cache(request, p.tenant_id)      # not public until our team has approved a company opened on the site
        r = FileResponse(p.image.open("rb"), content_type="image/jpeg")
        r["Cache-Control"] = cache
        r["X-Content-Type-Options"], r["X-Robots-Tag"] = "nosniff", "noindex"
        return r


# ---------- prices ----------
class PriceHistoryView(TenantAPIView):
    required_feature = "product_catalogue"
    required_permissions = {"GET": PRICES}

    @extend_schema(responses=dict)
    def get(self, request, pk):
        p = get_object_or_404(Product.objects.all(), pk=pk)
        return Response([{"field": c.field, "old": str(c.old) if c.old is not None else None, "new": str(c.new) if c.new is not None else None, "source": c.source,
                          "by": (c.changed_by.full_name or c.changed_by.email) if c.changed_by_id else "", "at": c.changed_at}
                         for c in PriceChange.objects.select_related("changed_by").filter(product=p).order_by("-id")[:200]])


class ProductHistoryView(TenantAPIView):
    """What happened to one product: sales, purchases, corrections, transfers, stocktakes and changes of cost and price, within the
    branches and places of the caller. What it costs is for whoever may see costs, its price changes for whoever sets prices."""
    required_feature = "product_catalogue"
    required_permissions = {"GET": "inventory.view"}

    @extend_schema(parameters=[OpenApiParameter("group", str, enum=history.GROUPS), OpenApiParameter("branch_id", int), OpenApiParameter("from", OpenApiTypes.DATE),
                               OpenApiParameter("to", OpenApiTypes.DATE), OpenApiParameter("page", int), OpenApiParameter("page_size", int)], responses=dict)
    def get(self, request, pk):
        p = get_object_or_404(Product.objects.all(), pk=pk)
        q, me = request.query_params, request.membership
        group = q.get("group") if q.get("group") in history.GROUPS else "all"

        def day(key):
            try:
                return date.fromisoformat(q[key]) if q.get(key) else None
            except ValueError:
                raise DomainError(code="bad_dates")
        since, until = day("from"), day("to")
        h = history.History(p, branches={branch_for(request, q["branch_id"]).id} if q.get("branch_id") else me.branch_ids(), places=me.place_ids(),
                            start=day_bounds(since)[0] if since else None, end=day_bounds(until)[1] if until else None)

        def num(key, default, top):
            return min(max(int(q[key]), 1), top) if q.get(key, "").isdigit() else default
        page, size = num("page", 1, 100_000), num("page_size", 50, 200)
        rows, count = h.page(group, (page - 1) * size, size, invoices=me.has_perm("pos.invoices.view"),
                             purchases=any(me.has_perm(x) for x in SEE_PURCHASES), cost=_sees_cost(request), prices=me.has_perm(PRICES))
        return Response({"count": count, "page": page, "page_size": size, "totals": h.totals(), "results": rows,
                         **({"costs": h.costs()} if _sees_cost(request) else {})})


class BulkPriceIn(serializers.Serializer):
    product_ids = serializers.ListField(child=serializers.IntegerField(), required=False, max_length=5000)
    category = serializers.IntegerField(required=False, allow_null=True)
    brand = serializers.IntegerField(required=False, allow_null=True)
    field = serializers.ChoiceField(choices=svc.PRICE_FIELDS, default="sale_price")
    mode = serializers.ChoiceField(choices=["set", "percent", "amount"])
    value = serializers.DecimalField(max_digits=18, decimal_places=3)
    rounding = serializers.DecimalField(max_digits=6, decimal_places=3, min_value=0, default=Decimal("0.005"))   # Kuwait's smallest coin
    apply = serializers.BooleanField(default=False)     # false = show what would change


class BulkPriceView(TenantAPIView):
    required_feature = "product_catalogue"
    required_permissions = {"POST": PRICES}

    @extend_schema(request=BulkPriceIn, responses=dict)
    def post(self, request):
        s = BulkPriceIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        if not (v.get("product_ids") or v.get("category") or v.get("brand")):
            raise DomainError(code="bulk_price_invalid")
        ids = filter_products({k: str(v[k]) for k in ("category", "brand") if v.get(k)}).values("id")
        qs = Product.objects.filter(id__in=ids).exclude(type="variable").order_by("id")
        if v.get("product_ids"):
            qs = qs.filter(id__in=v["product_ids"])
        with transaction.atomic():
            rows = svc.bulk_prices(qs, field=v["field"], mode=v["mode"], value=v["value"], rounding=v["rounding"], user=request.user)
            if not v["apply"]:
                transaction.set_rollback(True)
        return Response({"applied": v["apply"], "count": len(rows), "changes": rows[:500]})


class PriceListItemIn(serializers.Serializer):
    product = Ref(Product, required=False, allow_null=True)
    category = Ref(ProductCategory, required=False, allow_null=True)
    product_unit = Ref(ProductUnit, required=False, allow_null=True)
    min_qty = serializers.DecimalField(**QTY, default=Decimal("0"))
    method = serializers.ChoiceField(choices=PriceListItem.Method.choices, default="fixed")
    value = serializers.DecimalField(**MONEY, allow_null=True)     # null: as it was, for whoever may not see it

    def validate(self, d):
        d.setdefault("min_qty", Decimal("0"))      # a PATCH leaves defaults out, for the rows inside it too
        d.setdefault("method", "fixed")
        p, u = d.get("product"), d.get("product_unit")
        if (p and d.get("category")) or (d["method"] == "fixed" and not p) or (u and (not p or u.product_id != p.id)):
            raise serializers.ValidationError("a fixed price needs one product; a rule is for a product, a category or everything")
        if d["value"] is None:
            return d
        if (d["method"] == "percent" and d["value"] > 100) or (d["method"] == "margin" and d["value"] >= 100):
            raise serializers.ValidationError({"value": "percentage too large"})
        return d


class PriceListSerializer(serializers.ModelSerializer):
    branch = Ref(Branch, required=False, allow_null=True)
    customer_group = Ref(CustomerGroup, required=False, allow_null=True)
    customer = Ref(Customer, required=False, allow_null=True)
    customer_name = serializers.SerializerMethodField()
    items = PriceListItemIn(many=True, required=False, write_only=True)
    item_count = serializers.SerializerMethodField()

    class Meta:
        model = PriceList
        fields = ["id", "name", "branch", "customer_group", "customer", "customer_name", "priority", "valid_from", "valid_to", "is_active", "items", "item_count"]

    def get_customer_name(self, obj) -> str:
        return obj.customer.full_name if obj.customer_id and self.context.get("names") else ""

    def get_item_count(self, obj) -> int:
        return obj.items.count()

    def validate(self, d):
        a, b = (d.get(k, getattr(self.instance, k, None)) for k in ("valid_from", "valid_to"))
        if a and b and b < a:
            raise serializers.ValidationError({"valid_to": "ends before it starts"})
        return d


def _list_items(pl, cost: bool) -> list[dict]:
    """cost: may the reader see costs? A percentage over the cost, with the price beside it, gives the cost away."""
    return [{"id": i.id, "product": i.product_id, "product_name": i.product.name_ar if i.product_id else "", "sku": i.product.sku if i.product_id else "",
             "category": i.category_id, "category_name": i.category.name_ar if i.category_id else "", "product_unit": i.product_unit_id,
             "unit_name": i.product_unit.unit.name_ar if i.product_unit_id else "", "min_qty": qty_text(i.min_qty), "method": i.method,
             "value": str(i.value) if cost or i.method not in ("markup", "margin") else None}
            for i in pl.items.select_related("product", "category", "product_unit__unit").order_by("product__name_ar", "min_qty", "id")]


def _own_list(request, pl):
    """A manager of some branches changes the lists of those branches, not one for the whole company or for another branch."""
    ids = request.membership.branch_ids()
    if pl is not None and ids is not None and pl.branch_id not in ids:
        raise DomainError(code="price_list_own_branches")


def _lists(request):
    ids = request.membership.branch_ids()
    return PriceList.objects.all() if ids is None else PriceList.objects.filter(Q(branch=None) | Q(branch__in=ids))


def _lists_out(request, rows, **kw):
    return PriceListSerializer(rows, context={"names": request.membership.has_perm("customers.view")}, **kw).data


def _write_list(request, s) -> PriceList:
    items = s.validated_data.pop("items", None)
    group = s.validated_data.get("customer_group")
    if group is not None:
        resolve.require(request.tenant_id, "wholesale_pricing" if group.wholesale else "customer_groups")
    if s.validated_data.get("customer"):
        resolve.require(request.tenant_id, "customer_groups")
    if s.validated_data.get("branch"):
        branch_for(request, s.validated_data["branch"].id)
    _own_list(request, s.instance)
    if request.membership.branch_ids() is not None and s.validated_data.get("branch", s.instance.branch if s.instance else None) is None:
        raise DomainError(code="price_list_own_branches")
    with transaction.atomic():
        pl = _save(s, "name_exists")
        if items is not None:
            was = {(i.product_id, i.category_id, i.product_unit_id, i.min_qty, i.method): i.value for i in pl.items.all()}
            for i in items:
                if i["value"] is None:
                    i["value"] = was.get((*(getattr(i.get(k), "id", None) for k in ("product", "category", "product_unit")), i["min_qty"], i["method"]))
                    if i["value"] is None:
                        raise DomainError(code="price_value_missing")
            keys = {(*(getattr(i.get(k), "id", None) for k in ("product", "category", "product_unit")), i["min_qty"]) for i in items}
            if len(keys) != len(items):
                raise DomainError(code="price_list_duplicate")
            old = {(i.product_id, i.product_unit_id, i.min_qty): i.value for i in pl.items.filter(method="fixed")}
            pl.items.all().delete()
            PriceListItem.objects.bulk_create([PriceListItem(tenant_id=pl.tenant_id, price_list=pl, **i) for i in items])
            PriceChange.objects.bulk_create([
                PriceChange(tenant_id=pl.tenant_id, product=i["product"], field=f"list:{pl.name}"[:60], old=was, new=i["value"], changed_by=request.user)
                for i in items if i["method"] == "fixed"
                and (was := old.get((i["product"].id, getattr(i.get("product_unit"), "id", None), i["min_qty"]))) != i["value"]])
        audit("inventory.price_list_saved", tenant_id=pl.tenant_id, actor=request.user, obj=pl, data={"items": len(items) if items is not None else None})
    return pl


class PriceListsView(TenantAPIView):
    required_feature = "price_lists"
    required_permissions = {"GET": "inventory.view", "POST": PRICES}

    @extend_schema(operation_id="retail_price_lists", responses=PriceListSerializer(many=True))
    def get(self, request):
        return Response(_lists_out(request, _lists(request).order_by("-is_active", "-priority", "name"), many=True))

    @extend_schema(request=PriceListSerializer, responses={201: PriceListSerializer})
    def post(self, request):
        s = PriceListSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(_lists_out(request, _write_list(request, s)), status=status.HTTP_201_CREATED)


class PriceListView(TenantAPIView):
    required_feature = "price_lists"
    required_permissions = {"GET": "inventory.view", "PATCH": PRICES, "DELETE": PRICES}

    @extend_schema(operation_id="retail_price_list_one", responses=dict)
    def get(self, request, pk):
        pl = get_object_or_404(_lists(request), pk=pk)
        return Response({**_lists_out(request, pl), "items": _list_items(pl, _sees_cost(request))})

    @extend_schema(request=PriceListSerializer, responses=dict)
    def patch(self, request, pk):
        pl = get_object_or_404(_lists(request), pk=pk)
        s = PriceListSerializer(pl, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        pl = _write_list(request, s)
        return Response({**_lists_out(request, pl), "items": _list_items(pl, _sees_cost(request))})

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        pl = get_object_or_404(_lists(request), pk=pk)
        _own_list(request, pl)
        audit("inventory.price_list_deleted", tenant_id=pl.tenant_id, actor=request.user, obj=pl, data={"name": pl.name})
        pl.delete()        # invoices carry their own copy of the price and the rule
        return Response(status=status.HTTP_204_NO_CONTENT)


class PriceCheckView(TenantAPIView):
    """Why does it cost this? The price for a product here and now, for a quantity, unit, customer and day."""
    required_feature = "product_catalogue"
    required_permissions = {"GET": "inventory.view"}

    @extend_schema(parameters=[OpenApiParameter("branch_id", int, required=True), OpenApiParameter("product_id", int, required=True),
                               OpenApiParameter("unit_id", int), OpenApiParameter("customer_id", int), OpenApiParameter("qty", str),
                               OpenApiParameter("date", OpenApiTypes.DATE)], responses=dict)
    def get(self, request):
        class In(serializers.Serializer):
            product_id = serializers.IntegerField()
            unit_id = serializers.IntegerField(required=False)
            customer_id = serializers.IntegerField(required=False)
            qty = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001"), default="1")
            date = serializers.DateField(required=False)
        branch = branch_for(request, request.query_params.get("branch_id"))
        s = In(data=request.query_params)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        p = get_object_or_404(Product.objects.all(), pk=v["product_id"])
        unit = get_object_or_404(ProductUnit.objects.filter(product=p, is_active=True), pk=v["unit_id"]) if v.get("unit_id") else None
        customer = get_object_or_404(Customer.objects.select_related("group"), pk=v["customer_id"]) if v.get("customer_id") else None
        qty = Decimal(v["qty"])
        price = pricing.Pricer(branch, customer, v.get("date")).price(p, qty, unit)
        return Response({"price": str(price.amount) if price.amount is not None else None, "rule": price.rule if _sees_cost(request) else pricing.public(price.rule)})


class ReorderView(TenantAPIView):
    """Products at or under their reorder level, for the company or one branch."""
    required_feature = "product_catalogue"
    required_permissions = {"GET": "inventory.view"}

    @extend_schema(parameters=[OpenApiParameter("branch_id", int)], responses=dict)
    def get(self, request):
        levels, b, mine = StockLevel.objects.filter(Q(warehouse=None) | Q(warehouse__kind__in=Warehouse.GOOD)), request.query_params.get("branch_id"), request.membership.branch_ids()
        if b:
            levels = levels.filter(branch=branch_for(request, b))
        elif mine is not None:
            levels = levels.filter(branch_id__in=mine)
        have = dict(levels.values_list("product_id").annotate(s=Sum("qty")))
        rows = [p for p in Product.objects.filter(is_active=True, reorder_level__isnull=False).exclude(type__in=Product.NOT_STOCKED).order_by("name_ar")
                if have.get(p.id, Decimal("0")) <= p.reorder_level]
        return Response([{"id": p.id, "sku": p.sku, "name_ar": p.name_ar, "name_en": p.name_en, "stock": qty_text(have.get(p.id, 0)),
                          "reorder_level": qty_text(p.reorder_level), "max_stock": qty_text(p.max_stock) if p.max_stock is not None else None} for p in rows])
