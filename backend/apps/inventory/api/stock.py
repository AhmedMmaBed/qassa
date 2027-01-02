"""Warehouses, shelves, transfers, counts, batches, serial numbers and warranty."""
from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q, Sum
from django.db.models.functions import Coalesce
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.audit.services.log import record as audit
from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.core.money import money, qty_text
from apps.core.services.infra import idempotent
from apps.features.services import resolve
from apps.inventory.api.retail import Ref, _page, _sees_cost
from apps.inventory.models import (Batch, BatchLevel, BuyingSettings, Product, ProductLocation, Serial, StockCount, StockLevel, StockLocation, StockMove, StockMoveBatch,
                                   StockTransfer, Unit, Warehouse, WarrantyClaim)
from apps.inventory.services import counts, invoices, layers, stock, transfers, warranty
from apps.platform.services.limits import check_limit
from apps.tenancy.api.base import TenantAPIView, branch_for
from apps.tenancy.api.till import whole_company
from apps.tenancy.models import Branch, Membership

QTY = dict(max_digits=12, decimal_places=3)


def SPLIT():      # a new field each time: one shared instance would be bound to one name only
    return serializers.ListField(child=serializers.CharField(max_length=60), required=False, default=list, max_length=2000)


def P(name, kind=str, **kw):
    return OpenApiParameter(name, kind, **kw)


def may_use(request, warehouse_id):
    """A member limited to some places handles goods there only (0 or None is the shop floor)."""
    places = request.membership.place_ids()
    if places is not None and (warehouse_id or 0) not in places:
        raise PermissionDenied("No access to this warehouse")


def my_places(request, field="warehouse") -> Q:
    places = request.membership.place_ids()
    if places is None:
        return Q()
    return Q(**{f"{field}__in": places - {0}}) | (Q(**{f"{field}__isnull": True}) if 0 in places else Q(pk__in=[]))


def warehouse_for(request, branch, pk, *, transit=False, anyone=False) -> Warehouse | None:
    """The warehouse, if it is one of this branch's and the member may handle it; None means the shop floor. anyone: the other end
    of a transfer, which may be a place the member has no business in."""
    if not anyone:
        may_use(request, int(pk) if str(pk).isdigit() else 0)
    if pk in (None, "", 0, "0"):
        return None
    w = Warehouse.objects.filter(id=int(pk) if str(pk).isdigit() else 0, branch=branch).first()
    if w is None or (w.kind == Warehouse.Kind.TRANSIT and not transit):
        raise DomainError(code="warehouse_unknown")
    return w


class BatchIn(serializers.Serializer):
    batch_id = serializers.IntegerField(required=False, allow_null=True)
    number = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    expires_on = serializers.DateField(required=False, allow_null=True)
    made_on = serializers.DateField(required=False, allow_null=True)
    supplier_ref = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    qty = serializers.DecimalField(**QTY, min_value=Decimal("0.001"))


def batch_rows(rows) -> list[dict]:
    out = []
    for r in rows or ():
        r = dict(r)
        if bid := r.pop("batch_id", None):
            r["batch"] = Batch.objects.filter(id=bid).first()
            if r["batch"] is None:
                raise DomainError(code="batch_unknown")
        out.append(r)
    return out


# ---------- warehouses and shelves ----------
class WarehouseSerializer(serializers.ModelSerializer):
    branch_name = serializers.CharField(source="branch.name_ar", read_only=True)
    branch_name_en = serializers.CharField(source="branch.name_en", read_only=True)

    class Meta:
        model = Warehouse
        fields = ["id", "branch", "branch_name", "branch_name_en", "name", "kind", "is_active", "receives"]
        read_only_fields = ["branch"]

    def validate_kind(self, v):
        if v == Warehouse.Kind.TRANSIT:
            raise serializers.ValidationError("made by the system")
        return v

    def validate(self, d):
        """Goods arrive in one good, open place of a branch. A place that stops being one stops receiving."""
        now = lambda k, default: d.get(k, getattr(self.instance, k, default))     # noqa: E731
        if now("kind", "storage") not in Warehouse.GOOD or not now("is_active", True):
            if d.get("receives"):
                raise serializers.ValidationError({"receives": "only an active storage place"})
            d["receives"] = False
        return d


def _only_receiver(branch_id, but=None):
    list(Branch.objects.select_for_update().filter(id=branch_id))      # two people choosing at once wait for each other
    Warehouse.objects.filter(branch_id=branch_id, receives=True).exclude(id=but).update(receives=False)


class NewWarehouse(WarehouseSerializer):
    branch_id = serializers.IntegerField(write_only=True)

    class Meta(WarehouseSerializer.Meta):
        fields = [*WarehouseSerializer.Meta.fields, "branch_id"]


def _count_warehouses():
    return Warehouse.objects.filter(is_active=True).exclude(kind=Warehouse.Kind.TRANSIT).count()


class WarehousesView(TenantAPIView):
    required_feature = "warehouses"
    required_permissions = {"GET": "inventory.view", "POST": "org.manage"}

    @extend_schema(parameters=[P("branch_id", int)], responses=WarehouseSerializer(many=True))
    def get(self, request):
        qs, b, mine = Warehouse.objects.select_related("branch").order_by("branch_id", "id"), request.query_params.get("branch_id"), request.membership.branch_ids()
        qs = qs.filter(branch=branch_for(request, b)) if b else qs if mine is None else qs.filter(branch_id__in=mine)
        qs = qs.filter(my_places(request, "id"))
        return Response(WarehouseSerializer(qs, many=True).data)

    @extend_schema(request=NewWarehouse, responses={201: WarehouseSerializer})
    def post(self, request):
        s = NewWarehouse(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        branch = branch_for(request, v.pop("branch_id"))
        try:
            with transaction.atomic():
                check_limit(request.tenant_id, "warehouses", _count_warehouses)
                if v.get("receives"):
                    _only_receiver(branch.id)
                w = Warehouse.objects.create(branch=branch, **v)
                audit("inventory.warehouse_added", tenant_id=w.tenant_id, actor=request.user, obj=w, data={"name": w.name, "kind": w.kind})
        except IntegrityError:
            raise DomainError(code="name_exists")
        return Response(WarehouseSerializer(w).data, status=status.HTTP_201_CREATED)


class WarehouseView(TenantAPIView):
    required_feature = "warehouses"
    required_permissions = {"PATCH": "org.manage"}

    @extend_schema(request=WarehouseSerializer, responses=WarehouseSerializer)
    def patch(self, request, pk):
        w = get_object_or_404(Warehouse.objects.exclude(kind=Warehouse.Kind.TRANSIT), pk=pk)
        branch_for(request, w.branch_id)
        s = WarehouseSerializer(w, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        try:
            with transaction.atomic():
                if v.get("is_active") is False and w.is_active:
                    transfers.close_warehouse_check(w)
                if v.get("is_active") and not w.is_active:
                    check_limit(request.tenant_id, "warehouses", _count_warehouses)
                if v.get("receives"):
                    _only_receiver(w.branch_id, but=w.id)
                s.save()
                audit("inventory.warehouse_changed", tenant_id=w.tenant_id, actor=request.user, obj=w, data=dict(v))
        except IntegrityError:
            raise DomainError(code="name_exists")
        return Response(s.data)


class BuyingSettingsSerializer(serializers.ModelSerializer):
    base_unit = Ref(Unit, required=False, allow_null=True)
    costing = serializers.SerializerMethodField()          # average, fifo or mixed: shown here, chosen elsewhere

    def get_costing(self, _) -> str:
        return layers.costing()

    class Meta:
        model = BuyingSettings
        fields = ["costing", "pay_first", "ref_required", "expiry_days", "count_blind", "base_unit", "reorder_level", "invoice_approval", "cash_limit", "cash_day_limit"]
        extra_kwargs = {"expiry_days": {"min_value": 1, "max_value": 365}, "reorder_level": {"min_value": 0}, "cash_limit": {"min_value": 0},
                        "cash_day_limit": {"min_value": 0}}

    def validate_base_unit(self, v):
        if v is not None and not v.is_active:
            raise serializers.ValidationError("switched off")
        return v


class BuyingSettingsView(TenantAPIView):
    """The shop's choices for buying, stock and new products. Read by the screens that start from them."""
    required_feature = "product_catalogue"
    required_permissions = {"GET": "inventory.view", "PATCH": "org.manage"}

    @extend_schema(responses=BuyingSettingsSerializer)
    def get(self, request):
        return Response(BuyingSettingsSerializer(BuyingSettings.current()).data)

    @extend_schema(request=BuyingSettingsSerializer, responses=BuyingSettingsSerializer)
    def patch(self, request):
        whole_company(request, "buying_settings_company")
        s = BuyingSettingsSerializer(data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        with transaction.atomic():
            obj = BuyingSettings.objects.get_or_create(tenant_id=request.tenant_id)[0]
            obj = BuyingSettings.objects.select_for_update().get(id=obj.id)
            was = BuyingSettingsSerializer(obj).data
            for k, v in s.validated_data.items():
                setattr(obj, k, v)
            if obj.invoice_approval and None in (obj.cash_limit, obj.cash_day_limit):
                raise DomainError(code="invoice_cash_limit_needed")
            if obj.invoice_approval and not was["invoice_approval"] and "purchase_orders" not in resolve.anywhere(request.tenant_id):
                resolve.require(request.tenant_id, "purchase_orders")         # says why
            if was["invoice_approval"] and not obj.invoice_approval:
                invoices.may_switch_off()
            obj.save()
            now = BuyingSettingsSerializer(obj).data
            audit("inventory.buying_settings", tenant_id=request.tenant_id, actor=request.user, obj=obj, data={k: [was[k], now[k]] for k in now if was[k] != now[k]})
        return Response(now)


class PlacesView(TenantAPIView):
    """Everywhere goods can be asked from or sent to: names only, also of branches the member does not work in."""
    required_feature = "stock_transfers"
    required_permissions = {"GET": "inventory.transfer"}

    @extend_schema(responses=dict)
    def get(self, request):
        mine, out = request.membership.branch_ids(), []
        for b in Branch.objects.filter(is_active=True).prefetch_related("warehouses").order_by("id"):
            base = {"branch_id": b.id, "branch_name": b.name_ar, "branch_name_en": b.name_en, "entity": b.legal_entity_id, "mine": mine is None or b.id in mine}
            out.append({**base, "warehouse_id": None, "name": "", "kind": "floor"})
            out += [{**base, "warehouse_id": w.id, "name": w.name, "kind": w.kind} for w in b.warehouses.all() if w.is_active and w.kind != "transit"]
        return Response(out)


class LocationSerializer(serializers.ModelSerializer):
    product_ids = serializers.ListField(child=serializers.IntegerField(), required=False, write_only=True, max_length=5000)
    products = serializers.SerializerMethodField()

    class Meta:
        model = StockLocation
        fields = ["id", "branch", "warehouse", "code", "name", "products", "product_ids"]
        read_only_fields = ["branch", "warehouse"]

    def get_products(self, obj) -> list[dict]:
        return [{"id": p.id, "sku": p.sku, "name_ar": p.name_ar, "name_en": p.name_en} for p in obj.products.all()]


class NewLocation(LocationSerializer):
    branch_id = serializers.IntegerField(write_only=True)
    warehouse_id = serializers.IntegerField(write_only=True, required=False, allow_null=True)

    class Meta(LocationSerializer.Meta):
        fields = [*LocationSerializer.Meta.fields, "branch_id", "warehouse_id"]


def _place_products(loc, ids):
    found = list(Product.objects.filter(id__in=ids))
    if len(found) != len(set(ids)):
        raise DomainError(code="product_unknown")
    ProductLocation.objects.filter(location=loc).exclude(product_id__in=ids).delete()
    have = set(ProductLocation.objects.filter(location=loc).values_list("product_id", flat=True))
    ProductLocation.objects.bulk_create([ProductLocation(tenant_id=loc.tenant_id, location=loc, product=p) for p in found if p.id not in have])


class LocationsView(TenantAPIView):
    required_feature = "warehouses"
    required_permissions = {"GET": "inventory.view", "POST": "inventory.adjust"}

    @extend_schema(parameters=[P("branch_id", int, required=True), P("warehouse_id", int)], responses=LocationSerializer(many=True))
    def get(self, request):
        branch = branch_for(request, request.query_params.get("branch_id"))
        qs = StockLocation.objects.filter(branch=branch, warehouse=warehouse_for(request, branch, request.query_params.get("warehouse_id")))
        return Response(LocationSerializer(qs.prefetch_related("products").order_by("code"), many=True).data)

    @extend_schema(request=NewLocation, responses={201: LocationSerializer})
    def post(self, request):
        s = NewLocation(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        branch, ids = branch_for(request, v.pop("branch_id")), v.pop("product_ids", [])
        wh = warehouse_for(request, branch, v.pop("warehouse_id", None))
        try:
            with transaction.atomic():
                loc = StockLocation.objects.create(branch=branch, warehouse=wh, **v)
                _place_products(loc, ids)
        except IntegrityError:
            raise DomainError(code="name_exists")
        return Response(LocationSerializer(loc).data, status=status.HTTP_201_CREATED)


class LocationView(TenantAPIView):
    required_feature = "warehouses"
    required_permissions = {"PATCH": "inventory.adjust", "DELETE": "inventory.adjust"}

    def _get(self, request, pk):
        loc = get_object_or_404(StockLocation.objects.all(), pk=pk)
        branch_for(request, loc.branch_id)
        may_use(request, loc.warehouse_id)
        return loc

    @extend_schema(request=LocationSerializer, responses=LocationSerializer)
    def patch(self, request, pk):
        loc = self._get(request, pk)
        s = LocationSerializer(loc, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        ids = s.validated_data.pop("product_ids", None)
        try:
            with transaction.atomic():
                s.save()
                if ids is not None:
                    _place_products(loc, ids)
        except IntegrityError:
            raise DomainError(code="name_exists")
        return Response(LocationSerializer(loc).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        self._get(request, pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class StockView(TenantAPIView):
    """What is where: on hand, reserved, available, and the value for people who see costs."""
    required_permissions = {"GET": "inventory.view"}
    required_feature = "product_catalogue"

    @extend_schema(operation_id="stock_levels", parameters=[P("branch_id", int), P("warehouse_id", str), P("product_id", int), P("q"), P("page", int), P("page_size", int)],
                   responses=dict)
    def get(self, request):
        q, mine = request.query_params, request.membership.branch_ids()
        qs = StockLevel.objects.filter(qty__gt=0).select_related("branch", "warehouse", "product__base_unit").order_by("product__name_ar", "branch_id", "warehouse_id")
        if q.get("branch_id"):
            branch = branch_for(request, q["branch_id"])
            qs = qs.filter(branch=branch)
            if q.get("warehouse_id") not in (None, "", "all"):
                qs = qs.filter(warehouse=warehouse_for(request, branch, q["warehouse_id"], transit=True))
        elif mine is not None:
            qs = qs.filter(branch_id__in=mine)
        qs = qs.filter(my_places(request))
        if q.get("product_id", "").isdigit():
            qs = qs.filter(product_id=q["product_id"])
        if text := q.get("q", "").strip():
            qs = qs.filter(Q(product__name_ar__icontains=text) | Q(product__name_en__icontains=text) | Q(product__sku__icontains=text)
                           | Q(product__barcodes__code=text)).distinct()
        cost = _sees_cost(request)
        out = _page(request, qs, lambda rows: [
            {"id": x.id, "product_id": x.product_id, "sku": x.product.sku, "name_ar": x.product.name_ar, "name_en": x.product.name_en,
             "branch_id": x.branch_id, "branch_name": x.branch.name_ar, "branch_name_en": x.branch.name_en, "warehouse_id": x.warehouse_id, "place": x.warehouse.name if x.warehouse_id else "",
             "kind": x.warehouse.kind if x.warehouse_id else "floor", "qty": qty_text(x.qty), "reserved": qty_text(x.reserved), "available": qty_text(x.available),
             "track_batch": x.product.track_batch, "track_serial": x.product.track_serial, **({"value": str(x.value)} if cost else {})} for x in rows])
        if cost:
            out["value"] = str(money(StockLevel.objects.filter(id__in=qs.values("id")).aggregate(s=Sum("value"))["s"] or 0))
        return Response(out)


# ---------- transfers ----------
class PieceLineIn(serializers.Serializer):
    product_id = serializers.IntegerField()
    qty = serializers.DecimalField(**QTY, min_value=Decimal("0.001"))
    batches = BatchIn(many=True, required=False, default=list)
    serials = SPLIT()


class RelocateIn(serializers.Serializer):
    branch_id = serializers.IntegerField()
    from_warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    to_warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    reason = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    lines = PieceLineIn(many=True, allow_empty=False, max_length=500)


class RelocateView(TenantAPIView):
    """Move goods at once between the shelf and the warehouses of one branch."""
    required_feature = "warehouses"
    required_permissions = {"POST": "inventory.transfer"}

    @extend_schema(request=RelocateIn, responses={201: dict})
    @idempotent
    def post(self, request):
        s = RelocateIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        branch = branch_for(request, v["branch_id"])
        ref = transfers.relocate(branch=branch, src=warehouse_for(request, branch, v.get("from_warehouse_id")), dst=warehouse_for(request, branch, v.get("to_warehouse_id"), anyone=True),
                                 lines=[transfers.LineIn(x["product_id"], x["qty"], batch_rows(x["batches"]), x["serials"]) for x in v["lines"]],
                                 user=request.user, reason=v["reason"])
        return Response({"number": ref}, status=status.HTTP_201_CREATED)


class TransferLineIn(serializers.Serializer):
    product_id = serializers.IntegerField()
    qty = serializers.DecimalField(**QTY, min_value=Decimal("0.001"))


class TransferIn(serializers.Serializer):
    from_branch_id = serializers.IntegerField()
    from_warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    to_branch_id = serializers.IntegerField()
    to_warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    lines = TransferLineIn(many=True, allow_empty=False, max_length=500)


class TransferStepLine(serializers.Serializer):
    line_id = serializers.IntegerField()
    qty = serializers.DecimalField(**QTY, min_value=0, required=False)
    batches = BatchIn(many=True, required=False, default=list)
    serials = SPLIT()
    found = serializers.DecimalField(**QTY, min_value=0, default=Decimal("0"))
    returned = serializers.DecimalField(**QTY, min_value=0, default=Decimal("0"))
    lost = serializers.DecimalField(**QTY, min_value=0, default=Decimal("0"))
    lost_serials = SPLIT()
    returned_serials = SPLIT()


class TransferStepIn(serializers.Serializer):
    lines = TransferStepLine(many=True, required=False, allow_null=True)
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


def _transfers():
    return (StockTransfer.objects.select_related("from_branch", "to_branch", "from_warehouse", "to_warehouse", "requested_by", "approved_by", "sent_by", "received_by", "closed_by")
            .prefetch_related("lines__product").order_by("-id"))


def transfer_out(t, mine=None) -> dict:
    step = lambda who: {"by": getattr(t, f"{who}_by").full_name, "at": getattr(t, f"{who}_at")} if getattr(t, f"{who}_by_id") else None     # noqa: E731
    side = lambda x: {"branch_id": getattr(t, f"{x}_branch_id"), "branch_name": getattr(t, f"{x}_branch").name_ar,      # noqa: E731
                      "branch_name_en": getattr(t, f"{x}_branch").name_en, "warehouse_id": getattr(t, f"{x}_warehouse_id"),
                      "place": getattr(t, f"{x}_warehouse").name if getattr(t, f"{x}_warehouse_id") else "",
                      "mine": mine is None or getattr(t, f"{x}_branch_id") in mine}
    return {"id": t.id, "number": t.number, "status": t.status, "note": t.note, "from": side("from"), "to": side("to"),
            **{w: step(w) for w in ("requested", "approved", "sent", "received", "closed")},
            "lines": [{"id": ln.id, "product_id": ln.product_id, "sku": ln.product.sku, "name_ar": ln.product.name_ar, "name_en": ln.product.name_en,
                       "track_batch": ln.product.track_batch, "track_serial": ln.product.track_serial,
                       **{k: qty_text(getattr(ln, k)) for k in ("qty", "approved", "sent", "received", "lost", "returned")}} for ln in t.lines.all()]}


def _any_branch(tenant_id, pk) -> Branch:
    """The other end of a transfer: any open branch of the company, even one the member does not work in."""
    b = Branch.objects.select_related("legal_entity").filter(id=pk, is_active=True).first()
    if b is None:
        raise DomainError(code="branch_unknown")
    resolve.require(tenant_id, "stock_transfers", branch_id=b.id)
    return b


class TransfersView(TenantAPIView):
    required_feature = "stock_transfers"
    required_permissions = {"GET": "inventory.view", "POST": "inventory.transfer"}

    @extend_schema(operation_id="stock_transfers_list", parameters=[P("status"), P("branch_id", int), P("page", int), P("page_size", int)], responses=dict)
    def get(self, request):
        qs, mine = _transfers(), request.membership.branch_ids()
        if request.query_params.get("branch_id"):
            b = branch_for(request, request.query_params["branch_id"]).id
            qs = qs.filter(Q(from_branch=b) | Q(to_branch=b))
        elif mine is not None:
            qs = qs.filter(Q(from_branch__in=mine) | Q(to_branch__in=mine))
        qs = qs.filter(my_places(request, "from_warehouse") | my_places(request, "to_warehouse"))
        st = request.query_params.get("status", "")
        if st == "open":
            qs = qs.exclude(status__in=["done", "cancelled"])
        elif st in StockTransfer.Status.values:
            qs = qs.filter(status=st)
        return Response(_page(request, qs, lambda rows: [transfer_out(t, mine) for t in rows]))

    @extend_schema(request=TransferIn, responses={201: dict})
    @idempotent
    def post(self, request):
        s = TransferIn(data=request.data)
        s.is_valid(raise_exception=True)
        v, mine = s.validated_data, request.membership.branch_ids()
        a, b = _any_branch(request.tenant_id, v["from_branch_id"]), _any_branch(request.tenant_id, v["to_branch_id"])
        if mine is not None and a.id not in mine and b.id not in mine:
            raise PermissionDenied("No access to this branch")
        ends, places = [(a, v.get("from_warehouse_id")), (b, v.get("to_warehouse_id"))], request.membership.place_ids()
        if places is not None and not any((mine is None or br.id in mine) and (wh or 0) in places for br, wh in ends):
            raise PermissionDenied("No access to this warehouse")
        t = transfers.request(from_branch=a, from_warehouse=warehouse_for(request, a, v.get("from_warehouse_id"), anyone=True), to_branch=b, to_warehouse=warehouse_for(request, b, v.get("to_warehouse_id"), anyone=True),
                              lines=[transfers.LineIn(**x) for x in v["lines"]], user=request.user, note=v["note"])
        return Response(transfer_out(_transfers().get(id=t.id), mine), status=status.HTTP_201_CREATED)


def _transfer(request, pk):
    t, mine = get_object_or_404(_transfers(), pk=pk), request.membership.branch_ids()
    if mine is not None and t.from_branch_id not in mine and t.to_branch_id not in mine:
        raise PermissionDenied("No access to this branch")
    places = request.membership.place_ids()
    if places is not None and (t.from_warehouse_id or 0) not in places and (t.to_warehouse_id or 0) not in places:
        raise PermissionDenied("No access to this warehouse")
    return t


class TransferView(TenantAPIView):
    required_feature = "stock_transfers"
    required_permissions = {"GET": "inventory.view"}

    @extend_schema(operation_id="stock_transfers_one", responses=dict)
    def get(self, request, pk):
        return Response(transfer_out(_transfer(request, pk), request.membership.branch_ids()))


class TransferStepView(TenantAPIView):
    """approve, send (the sender's branch), receive (the receiver's), settle a difference, cancel."""
    required_feature = "stock_transfers"
    required_permissions = {"POST": "inventory.transfer"}

    @extend_schema(operation_id="stock_transfers_step", request=TransferStepIn, responses=dict)
    @idempotent
    def post(self, request, pk, action):
        t = _transfer(request, pk)
        s = TransferStepIn(data=request.data)
        s.is_valid(raise_exception=True)
        v, user = s.validated_data, request.user
        rows = v.get("lines")
        if action in ("approve", "settle") and not request.membership.has_perm("inventory.transfer.approve"):
            raise PermissionDenied("Missing permission: inventory.transfer.approve")
        if action in ("approve", "send"):
            branch_for(request, t.from_branch_id)
            may_use(request, t.from_warehouse_id)
        if action == "receive":
            branch_for(request, t.to_branch_id)
            may_use(request, t.to_warehouse_id)
        if action == "cancel" and t.requested_by_id != user.id:
            branch_for(request, t.from_branch_id)
            may_use(request, t.from_warehouse_id)
        if action == "settle":       # each side decides about its own stock: the sender about what is lost or came back, the receiver about what turned up
            if any(r["lost"] or r["returned"] for r in rows or ()):
                branch_for(request, t.from_branch_id)
                may_use(request, t.from_warehouse_id)
            if any(r["found"] for r in rows or ()):
                branch_for(request, t.to_branch_id)
                may_use(request, t.to_warehouse_id)
        picks = None if rows is None else {r["line_id"]: transfers.LineIn(0, r.get("qty", 0), batch_rows(r["batches"]), r["serials"]) for r in rows}
        if action == "approve":
            transfers.approve(t, user=user, qtys=None if rows is None else {r["line_id"]: r.get("qty", 0) for r in rows})
        elif action == "send":
            transfers.send(t, user=user, picks=picks)
        elif action == "receive":
            transfers.receive(t, user=user, got=picks)
        elif action == "settle":
            transfers.settle(t, user=user, reason=v["reason"], lines={r["line_id"]: {
                "found": r["found"], "returned": r["returned"], "lost": r["lost"],
                "serials": {"found": r["serials"], "returned": r["returned_serials"], "lost": r["lost_serials"]}} for r in rows or ()})
        elif action == "cancel":
            transfers.cancel(t, user=user, reason=v["reason"])
        else:
            raise DomainError(code="bad_action")
        return Response(transfer_out(_transfers().get(id=t.id), request.membership.branch_ids()))


# ---------- counting ----------
class CountIn(serializers.Serializer):
    branch_id = serializers.IntegerField()
    warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    scope = serializers.ChoiceField(choices=StockCount.Scope.choices, default="full")
    blind = serializers.BooleanField(default=True)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    category_ids = serializers.ListField(child=serializers.IntegerField(), required=False, default=list, max_length=500)
    location_ids = serializers.ListField(child=serializers.IntegerField(), required=False, default=list, max_length=500)
    product_ids = serializers.ListField(child=serializers.IntegerField(), required=False, default=list, max_length=5000)
    membership_ids = serializers.ListField(child=serializers.IntegerField(), required=False, default=list, max_length=100)
    size = serializers.IntegerField(min_value=1, max_value=1000, default=50)


def _counts():
    return (StockCount.objects.select_related("branch", "warehouse", "created_by", "submitted_by", "closed_by").prefetch_related("members__membership__user")
            .annotate(line_count=Count("lines"), done_count=Count("lines", filter=Q(lines__counted__isnull=False)),
                      diff_count=Count("lines", filter=Q(lines__counted__isnull=False) & ~Q(lines__counted=F("lines__expected")))).order_by("-id"))


def _sees_expected(request, c) -> bool:
    return not c.blind or (request.membership.has_perm("inventory.count.approve") and c.status != StockCount.Status.COUNTING) or c.status == StockCount.Status.APPROVED


def count_out(c, sees) -> dict:
    who = lambda u: u.full_name if u else ""      # noqa: E731
    return {"id": c.id, "number": c.number, "branch_id": c.branch_id, "branch_name": c.branch.name_ar, "branch_name_en": c.branch.name_en, "warehouse_id": c.warehouse_id,
            "place": c.warehouse.name if c.warehouse_id else "", "scope": c.scope, "blind": c.blind, "note": c.note, "status": c.status,
            "created_by": who(c.created_by), "created_at": c.created_at, "submitted_by": who(c.submitted_by), "submitted_at": c.submitted_at,
            "closed_by": who(c.closed_by), "closed_at": c.closed_at, "lines": c.line_count, "counted": c.done_count,
            "differences": c.diff_count if sees else None, "members": [{"id": m.membership_id, "name": m.membership.user.full_name} for m in c.members.all()]}


def count_line_out(ln, sees, cost=None) -> dict:
    out = {"id": ln.id, "product_id": ln.product_id, "sku": ln.product.sku, "name_ar": ln.product.name_ar, "name_en": ln.product.name_en,
           "batch_id": ln.batch_id, "batch": ln.batch.number if ln.batch_id else "", "track_batch": ln.product.track_batch, "track_serial": ln.product.track_serial,
           "round": ln.round, "counted": qty_text(ln.counted) if ln.counted is not None else None, "counted_at": ln.counted_at}
    if sees:
        diff = ln.counted - ln.expected if ln.counted is not None else None
        out |= {"expected": qty_text(ln.expected) if ln.expected is not None else None, "difference": qty_text(diff) if diff is not None else None, "moved": ln.moved,
                "adjusted": qty_text(ln.adjusted) if ln.adjusted is not None else None}
        if cost is not None and diff is not None:
            out["value"] = str(money(diff * cost.get(ln.product_id, Decimal("0"))))
    return out


def _count(request, pk) -> StockCount:
    c = get_object_or_404(_counts(), pk=pk)
    branch_for(request, c.branch_id)
    may_use(request, c.warehouse_id)
    return c


class CountsView(TenantAPIView):
    required_feature = "stocktaking"
    required_permissions = {"GET": "inventory.count", "POST": "inventory.count"}

    @extend_schema(operation_id="stock_counts_list", parameters=[P("branch_id", int), P("status"), P("page", int), P("page_size", int)], responses=dict)
    def get(self, request):
        qs, mine = _counts(), request.membership.branch_ids()
        if request.query_params.get("branch_id"):
            qs = qs.filter(branch=branch_for(request, request.query_params["branch_id"]))
        elif mine is not None:
            qs = qs.filter(branch_id__in=mine)
        qs = qs.filter(my_places(request))
        if request.query_params.get("status") == "open":
            qs = qs.filter(status__in=["counting", "review"])
        return Response(_page(request, qs, lambda rows: [count_out(c, _sees_expected(request, c)) for c in rows]))

    @extend_schema(request=CountIn, responses={201: dict})
    @idempotent
    def post(self, request):
        s = CountIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        branch = branch_for(request, v.pop("branch_id"))
        if Membership.objects.filter(id__in=v["membership_ids"], tenant_id=request.tenant_id, is_active=True).count() != len(set(v["membership_ids"])):
            raise DomainError(code="member_unknown")
        c = counts.start(branch=branch, warehouse=warehouse_for(request, branch, v.pop("warehouse_id", None), transit=False), user=request.user, **v)
        c = _counts().get(id=c.id)
        return Response(count_out(c, _sees_expected(request, c)), status=status.HTTP_201_CREATED)


class CountView(TenantAPIView):
    required_feature = "stocktaking"
    required_permissions = {"GET": "inventory.count"}

    @extend_schema(operation_id="stock_counts_one", parameters=[P("show"), P("q"), P("page", int), P("page_size", int)], responses=dict)
    def get(self, request, pk):
        c = _count(request, pk)
        sees, show, q = _sees_expected(request, c), request.query_params.get("show", ""), request.query_params.get("q", "").strip()
        lines = c.lines.select_related("product", "batch").order_by("product__name_ar", "id")
        if show == "left":
            lines = lines.filter(counted__isnull=True)
        elif show == "counted":
            lines = lines.filter(counted__isnull=False).order_by("-counted_at")
        elif show == "differences" and sees:
            lines = lines.filter(counted__isnull=False).exclude(counted=F("expected"))
        if q:
            lines = lines.filter(Q(product__name_ar__icontains=q) | Q(product__name_en__icontains=q) | Q(product__sku__icontains=q))
        cost = None
        if sees and _sees_cost(request):
            cost = dict(StockLevel.objects.filter(branch=c.branch_id, warehouse=c.warehouse_id).values_list("product_id", "avg_cost"))
        return Response({**count_out(c, sees), "items": _page(request, lines, lambda rows: [count_line_out(ln, sees, cost) for ln in rows])})


class CountEntryIn(serializers.Serializer):
    client_id = serializers.UUIDField()
    code = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")
    product_id = serializers.IntegerField(required=False, allow_null=True)
    qty = serializers.DecimalField(**QTY, required=False, allow_null=True)
    batch_id = serializers.IntegerField(required=False, allow_null=True)
    batch_number = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")


class CountEntriesIn(serializers.Serializer):
    entries = CountEntryIn(many=True, allow_empty=False, max_length=200)


class CountEntriesView(TenantAPIView):
    """Scans from one device, in order. Each is answered on its own, so one unknown barcode does not hold back the rest."""
    required_feature = "stocktaking"
    required_permissions = {"POST": "inventory.count"}

    @extend_schema(request=CountEntriesIn, responses=dict)
    def post(self, request, pk):
        c = _count(request, pk)
        s = CountEntriesIn(data=request.data)
        s.is_valid(raise_exception=True)
        sees, out = _sees_expected(request, c), []
        for e in s.validated_data["entries"]:
            try:
                line, new = counts.add(c, user=request.user, membership=request.membership, **e)
                out.append({"client_id": e["client_id"], "ok": True, "new": new, "line": count_line_out(line, sees)})
            except DomainError as err:
                out.append({"client_id": e["client_id"], "ok": False, "code": err.code, "details": err.details})
        return Response({"results": out})


class CountStepIn(serializers.Serializer):
    line_ids = serializers.ListField(child=serializers.IntegerField(), required=False, default=list, max_length=5000)
    uncounted = serializers.ChoiceField(choices=["keep", "zero"], default="keep")
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class CountStepView(TenantAPIView):
    """submit, recount, approve (corrects the stock and the ledger), cancel."""
    required_feature = "stocktaking"
    required_permissions = {"POST": "inventory.count"}

    @extend_schema(operation_id="stock_counts_step", request=CountStepIn, responses=dict)
    @idempotent
    def post(self, request, pk, action):
        c = _count(request, pk)
        s = CountStepIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        if action in ("approve", "recount", "cancel") and not request.membership.has_perm("inventory.count.approve"):
            raise PermissionDenied("Missing permission: inventory.count.approve")
        if action == "submit":
            counts.submit(c, user=request.user)
        elif action == "recount":
            counts.recount(c, line_ids=v["line_ids"], user=request.user)
        elif action == "approve":
            counts.approve(c, user=request.user, uncounted=v["uncounted"])
        elif action == "cancel":
            counts.cancel(c, user=request.user, reason=v["reason"])
        else:
            raise DomainError(code="bad_action")
        c = _counts().get(id=c.id)
        return Response(count_out(c, _sees_expected(request, c)))


# ---------- batches ----------
def batch_out(b, today, qty=None) -> dict:
    return {"id": b.id, "product_id": b.product_id, "sku": b.product.sku, "name_ar": b.product.name_ar, "name_en": b.product.name_en, "number": b.number,
            "supplier_ref": b.supplier_ref, "supplier": b.supplier.name if b.supplier_id else "", "made_on": b.made_on, "expires_on": b.expires_on,
            "days_left": (b.expires_on - today).days if b.expires_on else None, "status": b.status, "status_reason": b.status_reason,
            "qty": qty_text(qty if qty is not None else getattr(b, "here", None) or 0)}


def _here(request):
    mine, b = request.membership.branch_ids(), request.query_params.get("branch_id")
    if b:
        branch, wh = branch_for(request, b), request.query_params.get("warehouse_id")
        return my_places(request, "levels__level__warehouse") & Q(levels__level__branch=branch) & (Q() if wh in (None, "", "all") else Q(levels__level__warehouse=warehouse_for(request, branch, wh)))
    return my_places(request, "levels__level__warehouse") & (Q() if mine is None else Q(levels__level__branch__in=mine))


class BatchesView(TenantAPIView):
    required_feature = "batches"
    required_permissions = {"GET": "inventory.view"}

    @extend_schema(operation_id="batches_list", parameters=[P("branch_id", int), P("warehouse_id"), P("product_id", int), P("q"), P("show"), P("days", int), P("page", int), P("page_size", int)],
                   responses=dict)
    def get(self, request):
        q, today = request.query_params, business_date()
        qs = (Batch.objects.select_related("product", "supplier").annotate(here=Coalesce(Sum("levels__qty", filter=_here(request)), Decimal("0")))
              .order_by(F("expires_on").asc(nulls_last=True), "id"))
        if q.get("product_id", "").isdigit():
            qs = qs.filter(product_id=q["product_id"])
        if text := q.get("q", "").strip():
            qs = qs.filter(Q(number__icontains=text) | Q(product__name_ar__icontains=text) | Q(product__name_en__icontains=text) | Q(product__sku__icontains=text))
        show, days = q.get("show", "stock"), int(q["days"]) if q.get("days", "").isdigit() else BuyingSettings.current().expiry_days
        if show != "all":
            qs = qs.filter(here__gt=0)
        if show == "near":
            qs = qs.filter(expires_on__gte=today, expires_on__lte=today + timedelta(days=min(days, 3650)))
        elif show == "expired":
            qs = qs.filter(expires_on__lt=today)
        elif show == "held":
            qs = qs.exclude(status=Batch.Status.ACTIVE)
        return Response(_page(request, qs, lambda rows: [batch_out(b, today) for b in rows]))


class BatchStatusIn(serializers.Serializer):
    status = serializers.ChoiceField(choices=Batch.Status.choices)
    reason = serializers.CharField(max_length=200)


class BatchView(TenantAPIView):
    """One batch: where it is, how it moved and which invoices it went out on; blocking or recalling it stops its sale at once."""
    required_feature = "batches"
    required_permissions = {"GET": "inventory.view", "PATCH": "inventory.adjust"}

    @extend_schema(operation_id="batches_one", responses=dict)
    def get(self, request, pk):
        from apps.pos.models import Invoice
        b, mine = get_object_or_404(Batch.objects.select_related("product", "supplier"), pk=pk), request.membership.branch_ids()
        levels = BatchLevel.objects.filter(batch=b, qty__gt=0).select_related("level__branch", "level__warehouse")
        moves = StockMoveBatch.objects.filter(batch=b).select_related("move__branch", "move__warehouse").order_by("-id")
        if mine is not None:
            levels, moves = levels.filter(level__branch_id__in=mine), moves.filter(move__branch_id__in=mine)
        levels, moves = levels.filter(my_places(request, "level__warehouse")), moves.filter(my_places(request, "move__warehouse"))
        sold = {}
        for x in moves.filter(move__source_type="pos.invoice")[:1000]:
            sold[int(x.move.source_id)] = sold.get(int(x.move.source_id), Decimal("0")) - x.qty
        names = request.membership.has_perm("customers.view")
        buyers = [{"invoice_id": i.id, "number": i.number, "date": i.business_date, "qty": qty_text(sold[i.id]),
                   **({"customer": i.customer.full_name if i.customer_id else "", "phone": i.customer.phone if i.customer_id else ""} if names else {})}
                  for i in Invoice.objects.select_related("customer").filter(id__in=sold).order_by("-id")]
        return Response({**batch_out(b, business_date(), sum((x.qty for x in levels), Decimal("0"))),
                         "places": [{"branch": x.level.branch.name_ar, "branch_en": x.level.branch.name_en, "place": x.level.warehouse.name if x.level.warehouse_id else "", "qty": qty_text(x.qty)} for x in levels],
                         "moves": [{"id": x.id, "kind": x.move.kind, "qty": qty_text(x.qty), "branch": x.move.branch.name_ar, "branch_en": x.move.branch.name_en,
                                    "place": x.move.warehouse.name if x.move.warehouse_id else "", "at": x.move.created_at, "reason": x.move.reason} for x in moves[:200]],
                         "sold_on": buyers})

    @extend_schema(request=BatchStatusIn, responses=dict)
    def patch(self, request, pk):
        b = get_object_or_404(Batch.objects.select_related("product", "supplier"), pk=pk)
        s = BatchStatusIn(data=request.data)
        s.is_valid(raise_exception=True)
        here = BatchLevel.objects.filter(batch=b, qty__gt=0).values_list("level__branch_id", "level__warehouse_id")
        ids, places = request.membership.branch_ids(), request.membership.place_ids()
        if any((ids is not None and br not in ids) or (places is not None and (wh or 0) not in places) for br, wh in here):
            raise PermissionDenied("Other branches hold this batch: ask someone who manages them all")
        before, b.status, b.status_reason = b.status, s.validated_data["status"], s.validated_data["reason"]
        with transaction.atomic():
            b.save(update_fields=["status", "status_reason"])
            audit("inventory.batch_status", tenant_id=b.tenant_id, actor=request.user, obj=b, reason=b.status_reason, data={"batch": b.number, "from": before, "to": b.status})
        return Response(batch_out(b, business_date()))


class AssignIn(serializers.Serializer):
    branch_id = serializers.IntegerField()
    warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    product_id = serializers.IntegerField()


class AssignBatchIn(AssignIn):
    number = serializers.CharField(max_length=60)
    qty = serializers.DecimalField(**QTY, min_value=Decimal("0.001"))
    expires_on = serializers.DateField(required=False, allow_null=True)
    made_on = serializers.DateField(required=False, allow_null=True)


class AssignSerialsIn(AssignIn):
    serials = serializers.ListField(child=serializers.CharField(max_length=60), allow_empty=False, max_length=2000)


def _assign_level(request, v):
    branch = branch_for(request, v.pop("branch_id"))
    lvl = StockLevel.objects.filter(branch=branch, warehouse=warehouse_for(request, branch, v.pop("warehouse_id", None)), product_id=v.pop("product_id")).first()
    if lvl is None:
        raise DomainError(code="stock_insufficient", details={"available": "0"})
    return lvl


class AssignBatchView(TenantAPIView):
    """Say which batch the stock already on the shelf belongs to. Nothing moves."""
    required_feature = "batches"
    required_permissions = {"POST": "inventory.adjust"}

    @extend_schema(request=AssignBatchIn, responses={201: dict})
    @idempotent
    def post(self, request):
        s = AssignBatchIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = dict(s.validated_data)
        b = stock.assign_batch(level=_assign_level(request, v), user=request.user, **v)
        audit("inventory.batch_assigned", tenant_id=b.tenant_id, actor=request.user, obj=b, data={"batch": b.number, "qty": str(v["qty"])})
        return Response({"id": b.id}, status=status.HTTP_201_CREATED)


# ---------- serial numbers ----------
def serial_out(s) -> dict:
    return {"id": s.id, "serial": s.serial, "serial2": s.serial2, "product_id": s.product_id, "sku": s.product.sku, "name_ar": s.product.name_ar, "name_en": s.product.name_en,
            "status": s.status, "branch": s.branch.name_ar, "branch_en": s.branch.name_en, "place": s.warehouse.name if s.warehouse_id else "", "sold_on": s.sold_on, "warranty_until": s.warranty_until,
            "in_warranty": bool(s.warranty_until and s.warranty_until >= business_date() and not s.bought_back), "bought_back": s.bought_back and s.status == Serial.Status.SOLD}


def _serials():
    return Serial.objects.select_related("product", "branch", "warehouse")


class SerialsView(TenantAPIView):
    required_feature = "serials"
    required_permissions = {"GET": "inventory.view", "POST": "inventory.adjust"}

    @extend_schema(operation_id="serials_list", parameters=[P("q"), P("status"), P("product_id", int), P("branch_id", int), P("warehouse_id"), P("page", int), P("page_size", int)], responses=dict)
    def get(self, request):
        q, mine = request.query_params, request.membership.branch_ids()
        qs = _serials().order_by("-id")
        if q.get("branch_id"):
            branch = branch_for(request, q["branch_id"])
            qs = qs.filter(branch=branch, **({} if q.get("warehouse_id") in (None, "", "all") else {"warehouse": warehouse_for(request, branch, q["warehouse_id"])}))
        elif mine is not None:
            qs = qs.filter(branch_id__in=mine)
        qs = qs.filter(my_places(request))
        if text := q.get("q", "").strip().upper():
            qs = qs.filter(Q(serial__startswith=text) | Q(serial2__startswith=text) | Q(product__sku__iexact=text) | Q(product__name_ar__icontains=text) | Q(product__name_en__icontains=text))
        if q.get("status") in Serial.Status.values:
            qs = qs.filter(status=q["status"])
        if q.get("product_id", "").isdigit():
            qs = qs.filter(product_id=q["product_id"])
        return Response(_page(request, qs, lambda rows: [serial_out(s) for s in rows]))

    @extend_schema(request=AssignSerialsIn, responses={201: dict})
    @idempotent
    def post(self, request):
        """Write down the numbers of pieces that are already on the shelf."""
        s = AssignSerialsIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = dict(s.validated_data)
        lvl = _assign_level(request, v)
        made = stock.assign_serials(level=lvl, serials=v["serials"], user=request.user)
        audit("inventory.serials_assigned", tenant_id=lvl.tenant_id, actor=request.user, obj=lvl, data={"count": len(made), "first": made[0].serial})
        return Response({"created": len(made)}, status=status.HTTP_201_CREATED)


class SerialView(TenantAPIView):
    """The whole life of one piece: every move, the invoice, the warranty and its claims."""
    required_feature = "serials"
    required_permissions = {"GET": "inventory.view"}

    @extend_schema(operation_id="serials_one", responses=dict)
    def get(self, request, pk):
        s, mine = get_object_or_404(_serials().filter(my_places(request)).select_related("sold_line__invoice__customer"), pk=pk), request.membership.branch_ids()
        if mine is not None and s.branch_id not in mine:
            raise PermissionDenied("No access to this branch")
        inv = s.sold_line.invoice if s.sold_line_id else None
        names = request.membership.has_perm("customers.view")
        return Response({**serial_out(s),
                         "invoice": {"id": inv.id, "number": inv.number, **({"customer": inv.customer.full_name, "phone": inv.customer.phone} if names and inv.customer_id else {})} if inv else None,
                         "moves": [{"id": x.id, "kind": x.move.kind, "in": x.move.qty > 0, "branch": x.move.branch.name_ar, "branch_en": x.move.branch.name_en,
                                    "place": x.move.warehouse.name if x.move.warehouse_id else "", "at": x.move.created_at, "reason": x.move.reason}
                                   for x in s.moves.select_related("move__branch", "move__warehouse").order_by("-id")[:200]],
                         "claims": [claim_out(c) for c in _claims().filter(serial=s)]})


class ClaimIn(serializers.Serializer):
    branch_id = serializers.IntegerField()
    serial = serializers.CharField(max_length=60)
    problem = serializers.CharField(max_length=300)


class ClaimStepIn(serializers.Serializer):
    status = serializers.ChoiceField(choices=WarrantyClaim.Status.choices)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    outcome = serializers.ChoiceField(choices=WarrantyClaim.Outcome.choices, required=False, allow_blank=True, default="")
    replacement = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")


def _claims():
    return WarrantyClaim.objects.select_related("serial__product", "replacement", "branch", "created_by").prefetch_related("events__created_by").order_by("-id")


def claim_out(c) -> dict:
    return {"id": c.id, "number": c.number, "branch_id": c.branch_id, "serial_id": c.serial_id, "serial": c.serial.serial, "name_ar": c.serial.product.name_ar,
            "name_en": c.serial.product.name_en, "problem": c.problem, "in_warranty": c.in_warranty, "status": c.status, "outcome": c.outcome,
            "replacement": c.replacement.serial if c.replacement_id else "", "created_at": c.created_at, "closed_at": c.closed_at, "created_by": c.created_by.full_name,
            "events": [{"status": e.status, "note": e.note, "by": e.created_by.full_name, "at": e.created_at} for e in c.events.all()]}


class ClaimsView(TenantAPIView):
    required_feature = "warranty"
    required_permissions = {"GET": "inventory.view", "POST": "pos.sell"}

    @extend_schema(operation_id="warranty_claims_list", parameters=[P("branch_id", int), P("status"), P("page", int), P("page_size", int)], responses=dict)
    def get(self, request):
        qs, mine = _claims(), request.membership.branch_ids()
        if request.query_params.get("branch_id"):
            qs = qs.filter(branch=branch_for(request, request.query_params["branch_id"]))
        elif mine is not None:
            qs = qs.filter(branch_id__in=mine)
        if request.query_params.get("status") == "open":
            qs = qs.exclude(status="done")
        return Response(_page(request, qs, lambda rows: [claim_out(c) for c in rows]))

    @extend_schema(request=ClaimIn, responses={201: dict})
    @idempotent
    def post(self, request):
        s = ClaimIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        serial = stock.find_serial(v["serial"])
        if serial is None:
            raise DomainError(code="serial_unknown", details={"serial": v["serial"]})
        c = warranty.open_claim(branch=branch_for(request, v["branch_id"]), serial=serial, problem=v["problem"], user=request.user)
        return Response(claim_out(_claims().get(id=c.id)), status=status.HTTP_201_CREATED)


class ClaimView(TenantAPIView):
    required_feature = "warranty"
    required_permissions = {"PATCH": "pos.return"}

    @extend_schema(request=ClaimStepIn, responses=dict)
    def patch(self, request, pk):
        c = get_object_or_404(_claims(), pk=pk)
        branch_for(request, c.branch_id)
        s = ClaimStepIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = dict(s.validated_data)
        text, repl = v.pop("replacement"), None
        if text:
            repl = stock.find_serial(text)
            if repl is None:
                raise DomainError(code="serial_unknown", details={"serial": text})
            branch_for(request, repl.branch_id)
            may_use(request, repl.warehouse_id)
        warranty.update_claim(c, user=request.user, replacement=repl, **v)
        return Response(claim_out(_claims().get(id=c.id)))


# ---------- what needs attention ----------
class StockAlertsView(TenantAPIView):
    """Counts for the stock screen: expired and near-expiry batches, held batches, low stock, transfers and counts waiting."""
    required_feature = "product_catalogue"
    required_permissions = {"GET": "inventory.view"}

    @extend_schema(parameters=[P("days", int)], responses=dict)
    def get(self, request):
        usable, mine, today = resolve.anywhere(request.tenant_id), request.membership.branch_ids(), business_date()
        days, out = int(request.query_params["days"]) if request.query_params.get("days", "").isdigit() else BuyingSettings.current().expiry_days, {}
        at = Q() if mine is None else Q(level__branch__in=mine)
        if "batches" in usable:
            here = BatchLevel.objects.filter(at, qty__gt=0)
            out |= {"expired": here.filter(batch__expires_on__lt=today).values("batch").distinct().count(),
                    "near_days": days, "near": here.filter(batch__expires_on__gte=today, batch__expires_on__lte=today + timedelta(days=min(days, 3650))).values("batch").distinct().count(),
                    "held": here.exclude(batch__status="active").values("batch").distinct().count()}
        good = StockLevel.objects.filter(Q(warehouse=None) | Q(warehouse__kind__in=Warehouse.GOOD), **({} if mine is None else {"branch__in": mine}))
        have = dict(good.values_list("product_id").annotate(s=Sum("qty")))
        out["low"] = sum(1 for pid, lvl in Product.objects.filter(is_active=True, reorder_level__isnull=False).exclude(type__in=Product.NOT_STOCKED)
                         .values_list("id", "reorder_level") if have.get(pid, Decimal("0")) <= lvl)
        if "stock_transfers" in usable:
            sides = Q() if mine is None else Q(from_branch__in=mine) | Q(to_branch__in=mine)
            out["transfers"] = StockTransfer.objects.filter(sides).exclude(status__in=["done", "cancelled"]).count()
        if "stocktaking" in usable:
            out["counts"] = StockCount.objects.filter(status__in=["counting", "review"], **({} if mine is None else {"branch__in": mine})).count()
        return Response(out)
