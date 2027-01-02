from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Q
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.generics import get_object_or_404
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.accounting.api.banks import BankIn
from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.core.services.infra import idempotent
from apps.features.services import resolve
from apps.inventory.api.retail import SEE_PURCHASES
from apps.inventory.api.stock import BatchIn, batch_rows, my_places, warehouse_for
from apps.inventory.models import GoodsReceipt, Product, StockLevel, StockMove, Supplier, SupplierBill
from apps.inventory.services import invoices, products, purchasing
from apps.tenancy.api.base import TenantAPIView, branch_for


class ProductSerializer(serializers.ModelSerializer):
    stock = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = ["id", "sku", "name_ar", "name_en", "kind", "unit", "sale_price", "open_price", "is_active", "track_batch", "track_expiry", "track_serial", "stock"]
        read_only_fields = ["track_batch", "track_expiry", "track_serial"]
        validators = []

    def get_stock(self, obj) -> dict:
        """Quantity (and average cost for people allowed to see costs) at the requested branch."""
        branch_id = self.context.get("branch_id")
        lvl = next((x for x in obj.levels.all() if x.branch_id == branch_id and x.warehouse_id is None), None) if branch_id else None
        out = {"qty": str(lvl.qty if lvl else 0)}
        if self.context.get("show_cost"):
            out["avg_cost"] = str(lvl.avg_cost if lvl else 0)
        return out


class ProductsView(TenantAPIView):
    required_permissions = {"GET": "inventory.view", "POST": "inventory.purchase"}

    @extend_schema(parameters=[OpenApiParameter("branch_id", int)], responses=ProductSerializer(many=True))
    def get(self, request):
        branch_id = int(request.query_params["branch_id"]) if request.query_params.get("branch_id") else None
        if branch_id:
            branch_for(request, branch_id)
        qs = Product.objects.exclude(type="variable").order_by("kind", "name_ar")
        levels = {p: (q, c) for p, q, c in StockLevel.objects.filter(branch_id=branch_id, warehouse=None).values_list("product_id", "qty", "avg_cost")} if branch_id else {}
        cost, same = request.membership.has_perm("report.view.cost_profit"), [f for f in ProductSerializer.Meta.fields if f not in ("sale_price", "stock")]

        def stock_of(pk):
            qty, avg = levels.get(pk, (0, 0))
            return {"qty": str(qty), **({"avg_cost": str(avg)} if cost else {})}
        # the serializer's own shape, without building a field object for every value: a till asks for the whole list
        return Response([{**x, "sale_price": None if x["sale_price"] is None else str(x["sale_price"]), "stock": stock_of(x["id"])} for x in qs.values(*same, "sale_price").iterator(5000)])

    @extend_schema(request=ProductSerializer, responses={201: ProductSerializer})
    def post(self, request):
        s = ProductSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                products.check_limit(request.tenant_id)
                p = s.save()
                products.log_prices(p, {}, request.user)
        except IntegrityError:
            raise DomainError(code="sku_exists")
        return Response(ProductSerializer(p).data, status=status.HTTP_201_CREATED)


class ProductDetailView(TenantAPIView):
    """Recording purchases at the till is not enough to edit a product, and its price needs the price permission itself."""
    required_permissions = {"PATCH": "inventory.purchase"}
    EDITORS = ("inventory.adjust", "catalog.price.change", "accounting.setup")

    @extend_schema(request=ProductSerializer, responses=ProductSerializer)
    def patch(self, request, pk):
        if not any(request.membership.has_perm(x) for x in self.EDITORS):
            raise PermissionDenied("Editing products needs a stock or price permission")
        p = get_object_or_404(Product.objects.all(), pk=pk)
        s = ProductSerializer(p, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        before = {f: getattr(p, f) for f in products.PRICE_FIELDS}
        priced = any(f in s.validated_data and s.validated_data[f] != getattr(p, f) for f in ("sale_price", "open_price"))
        if priced and not request.membership.has_perm("catalog.price.change"):
            raise PermissionDenied("Changing prices needs the price permission")
        try:
            with transaction.atomic():
                if s.validated_data.get("is_active") and not p.is_active:
                    products.check_limit(request.tenant_id)
                s.save()
                products.log_prices(p, before, request.user)
        except IntegrityError:
            raise DomainError(code="sku_exists")
        return Response(ProductSerializer(p).data)


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        validators = []
        fields = ["id", "code", "name", "phone", "is_active", "email", "contact", "tax_number", "address", "credit_days", "credit_limit", "notes"]


    def save(self, **kwargs):
        """The number has rules of its own; left empty, a new supplier is given one."""
        code = self.validated_data.pop("code", None)
        s = self.instance or Supplier()
        for k, v in self.validated_data.items():
            setattr(s, k, v)
        if code:
            products.set_supplier_code(s, code)
        try:
            with transaction.atomic():
                s.save()
        except IntegrityError:
            raise DomainError(code="supplier_code_exists")
        self.instance = s
        return s


class SuppliersView(TenantAPIView):
    required_permissions = {"GET": "inventory.view", "POST": "inventory.purchase"}

    @extend_schema(responses=SupplierSerializer(many=True))
    def get(self, request):
        return Response(SupplierSerializer(Supplier.objects.order_by("name"), many=True).data)

    @extend_schema(request=SupplierSerializer, responses={201: SupplierSerializer})
    def post(self, request):
        s = SupplierSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(SupplierSerializer(s.save()).data, status=status.HTTP_201_CREATED)


class SupplierEditView(TenantAPIView):
    """Name, phone and number, for companies without the buying screens too."""
    required_permissions = {"PATCH": "inventory.order"}

    @extend_schema(request=SupplierSerializer, responses=SupplierSerializer)
    def patch(self, request, pk):
        s = SupplierSerializer(get_object_or_404(Supplier, pk=pk), data={k: request.data[k] for k in ("name", "phone", "code") if k in request.data}, partial=True)
        s.is_valid(raise_exception=True)
        fields = sorted(s.validated_data)
        sup = s.save()
        audit("inventory.supplier_changed", tenant_id=request.tenant_id, actor=request.user, obj=sup, data={"fields": fields})
        return Response(SupplierSerializer(sup).data)


class PieceIn(serializers.Serializer):
    serial = serializers.CharField(max_length=60)
    serial2 = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")

    def to_internal_value(self, data):
        return super().to_internal_value({"serial": data} if isinstance(data, str) else data)


def _tracked(lines):
    return [{**x, "batches": batch_rows(x["batches"])} for x in lines]


class GrnLineIn(serializers.Serializer):
    product_id = serializers.IntegerField()
    qty = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001"))
    unit_cost = serializers.DecimalField(max_digits=18, decimal_places=6, min_value=0)
    batches = BatchIn(many=True, required=False, default=list)          # products tracked by batch
    serials = serializers.ListField(child=PieceIn(), required=False, default=list, max_length=2000)   # products tracked piece by piece


class GrnIn(serializers.Serializer):
    branch_id = serializers.IntegerField()
    warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    supplier_id = serializers.IntegerField()
    lines = GrnLineIn(many=True)
    notes = serializers.CharField(required=False, allow_blank=True, default="", max_length=300)


class NewProductIn(serializers.Serializer):
    name_ar = serializers.CharField(max_length=120)
    name_en = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    kind = serializers.ChoiceField(choices=["retail", "supply"], default="retail")
    sale_price = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0, required=False, allow_null=True)
    barcode = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")      # the code that was scanned and not known


class PurchaseLineIn(serializers.Serializer):
    product_id = serializers.IntegerField(required=False, allow_null=True)
    new_product = NewProductIn(required=False, allow_null=True)
    unit_id = serializers.IntegerField(required=False, allow_null=True)      # a packing of the product: qty and unit_cost are of it
    qty = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001"))
    unit_cost = serializers.DecimalField(max_digits=18, decimal_places=6, min_value=0)
    batches = BatchIn(many=True, required=False, default=list)
    serials = serializers.ListField(child=PieceIn(), required=False, default=list, max_length=2000)
    buy_back = serializers.BooleanField(default=False)       # pieces this company sold, bought again from the customer


class PurchaseIn(BankIn):
    branch_id = serializers.IntegerField()
    warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    supplier_id = serializers.IntegerField(required=False, allow_null=True)
    supplier_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    supplier_ref = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    lines = PurchaseLineIn(many=True)
    pay = serializers.ChoiceField(choices=["later", "cash", "transfer"], default="later")
    paid_amount = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0, required=False, allow_null=True)
    tax = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0, default=0)     # on top of the lines
    reference = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    notes = serializers.CharField(required=False, allow_blank=True, default="", max_length=300)


class GrnOut(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source="supplier.name")
    lines = serializers.SerializerMethodField()
    bill = serializers.SerializerMethodField()

    class Meta:
        model = GoodsReceipt
        fields = ["id", "number", "branch", "supplier", "supplier_name", "received_on", "total", "notes", "lines", "bill"]

    def get_lines(self, obj) -> list[dict]:
        return [{"id": ln.id, "product_id": ln.product_id, "name_ar": ln.product.name_ar, "qty": str(ln.qty), "unit_cost": str(ln.unit_cost),
                 "line_total": str(ln.line_total)} for ln in obj.lines.all()]

    def get_bill(self, obj) -> dict | None:
        b = getattr(obj, "bill", None)
        return {"id": b.id, "supplier_ref": b.supplier_ref, "amount": str(b.amount), "tax": str(b.tax), "due_date": b.due_date,
                "balance": str(purchasing.bill_balance(b))} if b else None


def _grns():
    return GoodsReceipt.objects.select_related("supplier", "bill").prefetch_related("lines__product").order_by("-id")


def _my_branches(request, qs):
    mine = request.membership.branch_ids()
    return qs if mine is None else qs.filter(branch_id__in=mine)


class ReceiptsView(TenantAPIView):
    required_permissions = {"GET": SEE_PURCHASES, "POST": "inventory.purchase"}

    @extend_schema(parameters=[OpenApiParameter("branch_id", int), OpenApiParameter("q", str)], responses=GrnOut(many=True))
    def get(self, request):
        qs, b, q = _my_branches(request, _grns()), request.query_params.get("branch_id"), request.query_params.get("q", "").strip()
        if b:
            qs = qs.filter(branch=branch_for(request, b))
        if q:
            qs = qs.filter(Q(number__icontains=q) | Q(supplier__name__icontains=q) | Q(bill__supplier_ref__icontains=q))
        return Response(GrnOut(qs[:100], many=True).data)

    @extend_schema(request=GrnIn, responses={201: GrnOut})
    @idempotent
    def post(self, request):
        s = GrnIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        branch = branch_for(request, v["branch_id"])
        grn = purchasing.receive_goods(branch=branch, supplier_id=v["supplier_id"], user=request.user, warehouse=warehouse_for(request, branch, v.get("warehouse_id")),
                                       notes=v["notes"], lines=[purchasing.ReceiptLineIn(**x) for x in _tracked(v["lines"])])
        return Response(GrnOut(_grns().get(id=grn.id)).data, status=status.HTTP_201_CREATED)


class PurchasesView(TenantAPIView):
    """Stock arrived from a supplier: shelf + supplier invoice + (optional) payment, in one step."""
    required_permissions = {"GET": SEE_PURCHASES, "POST": "inventory.purchase"}

    @extend_schema(parameters=[OpenApiParameter("branch_id", int)], responses=GrnOut(many=True))
    def get(self, request):
        qs = _my_branches(request, _grns())
        if request.query_params.get("branch_id"):
            qs = qs.filter(branch=branch_for(request, int(request.query_params["branch_id"])))
        return Response(GrnOut(qs[:100], many=True).data)

    @extend_schema(request=PurchaseIn, responses={201: GrnOut})
    @idempotent
    def post(self, request):
        s = PurchaseIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        branch = branch_for(request, v["branch_id"])
        grn = purchasing.purchase(
            branch=branch, warehouse=warehouse_for(request, branch, v.get("warehouse_id")), user=request.user, supplier_id=v.get("supplier_id"), supplier_name=v["supplier_name"],
            supplier_ref=v["supplier_ref"], pay=v["pay"], bank_id=v["bank_id"], paid_amount=v.get("paid_amount"), tax=v["tax"], reference=v["reference"], notes=v["notes"],
            lines=[purchasing.PurchaseLineIn(product_id=x.get("product_id"), new_product=x.get("new_product"), unit_id=x.get("unit_id"), qty=x["qty"], unit_cost=x["unit_cost"],
                                             batches=x["batches"], serials=x["serials"], buy_back=x["buy_back"]) for x in _tracked(v["lines"])])
        return Response(GrnOut(_grns().get(id=grn.id)).data, status=status.HTTP_201_CREATED)


class BillIn(serializers.Serializer):
    supplier_ref = serializers.CharField(max_length=60)
    amount = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0)
    due_date = serializers.DateField(required=False, allow_null=True)
    tax = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0, default=0)     # inside amount
    accept_difference = serializers.BooleanField(default=False)   # accountant only (accounting.journal.post)
    note = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class ReceiptBillView(TenantAPIView):
    required_permissions = {"POST": "inventory.purchase"}

    @extend_schema(request=BillIn, responses={201: GrnOut})
    @idempotent
    def post(self, request, pk):
        grn = get_object_or_404(_grns(), pk=pk)
        branch_for(request, grn.branch_id)
        s = BillIn(data=request.data)
        s.is_valid(raise_exception=True)
        if s.validated_data["accept_difference"] and not request.membership.has_perm("accounting.journal.post"):
            raise PermissionDenied("Only the accountant accepts a bill difference")
        purchasing.record_bill(receipt=grn, user=request.user, **s.validated_data)
        return Response(GrnOut(_grns().get(id=pk)).data, status=status.HTTP_201_CREATED)


class BillPayIn(BankIn):
    amount = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0)
    method = serializers.ChoiceField(choices=["transfer", "cash"], default="transfer")
    reference = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")


class BillPaymentView(TenantAPIView):
    required_permissions = {"POST": "inventory.purchase"}

    @extend_schema(request=BillPayIn, responses={201: GrnOut})
    @idempotent
    def post(self, request, pk):
        bill = get_object_or_404(SupplierBill.objects.select_related("receipt", "branch"), pk=pk)
        branch_for(request, bill.place.id)
        s = BillPayIn(data=request.data)
        s.is_valid(raise_exception=True)
        if bill.invoice_id:              # a part of an invoice: what is paid is the invoice
            invoices.pay(bill.invoice, user=request.user, **s.validated_data)
        else:
            purchasing.pay_bill(bill=bill, user=request.user, **s.validated_data)
        if not bill.receipt_id:          # freight, customs …: there are no goods to show
            return Response({"bill": {"id": bill.id, "supplier_ref": bill.supplier_ref, "amount": str(bill.amount), "due_date": bill.due_date,
                                      "balance": str(purchasing.bill_balance(bill))}}, status=status.HTTP_201_CREATED)
        return Response(GrnOut(_grns().get(id=bill.receipt_id)).data, status=status.HTTP_201_CREATED)


class AdjustIn(serializers.Serializer):
    branch_id = serializers.IntegerField()
    product_id = serializers.IntegerField()
    qty_delta = serializers.DecimalField(max_digits=12, decimal_places=3)
    reason = serializers.CharField(max_length=200)
    cause = serializers.ChoiceField(choices=["count", "consumed", "damaged", "shrinkage", "expired"], default="count")
    warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    batches = BatchIn(many=True, required=False, default=list)
    serials = serializers.ListField(child=PieceIn(), required=False, default=list, max_length=2000)


class AdjustView(TenantAPIView):
    required_permissions = {"POST": "inventory.adjust"}

    @extend_schema(request=AdjustIn, responses={201: dict})
    @idempotent
    def post(self, request):
        s = AdjustIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        if v["qty_delta"] == 0:
            raise DomainError(code="stock_qty_invalid")
        branch = branch_for(request, v["branch_id"])
        pieces = v["serials"] if v["qty_delta"] > 0 else [x["serial"] for x in v["serials"]]
        move = purchasing.adjust(branch=branch, warehouse=warehouse_for(request, branch, v.get("warehouse_id")), batches=batch_rows(v["batches"]) or None, serials=pieces, product_id=v["product_id"], qty_delta=v["qty_delta"], cause=v["cause"],
                                 reason=v["reason"], user=request.user)
        lvl = StockLevel.objects.get(branch_id=move.branch_id, product_id=move.product_id, warehouse_id=move.warehouse_id)
        return Response({"qty": str(lvl.qty)}, status=status.HTTP_201_CREATED)


class WriteDownIn(serializers.Serializer):
    branch_id = serializers.IntegerField()
    warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    product_id = serializers.IntegerField()
    unit_value = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0)
    reason = serializers.CharField(max_length=200)


class WriteDownView(TenantAPIView):
    """Damaged or stale goods down to what they can be sold for. It books a loss, so it also needs the right to see cost."""
    required_feature = "warehouses"
    required_permissions = {"POST": "inventory.adjust"}
    write, says = staticmethod(purchasing.write_down), "loss"

    @extend_schema(request=WriteDownIn, responses={201: dict})
    @idempotent
    def post(self, request):
        if not request.membership.has_perm("report.view.cost_profit"):
            raise PermissionDenied("Missing permission: report.view.cost_profit")
        amount = self.write(**self.what(request))
        return Response({self.says: str(amount)}, status=status.HTTP_201_CREATED)

    def what(self, request) -> dict:
        s = WriteDownIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        branch = branch_for(request, v["branch_id"])
        return dict(branch=branch, warehouse=warehouse_for(request, branch, v.get("warehouse_id")), product_id=v["product_id"],
                    unit_value=v["unit_value"], reason=v["reason"], user=request.user)


class WriteBackView(WriteDownView):
    """The market recovered: what was written down is given back, up to what the pieces still there lost. Same rights as the write-down."""
    write, says = staticmethod(purchasing.write_back), "gain"


class PayablesView(TenantAPIView):
    """Accounts-payable aging: what the salon still owes each supplier, bucketed by how overdue each open bill is.
    All the member's branches together, so recording purchases at one till is not enough."""
    required_permissions = {"GET": "report.view.cost_profit"}

    @extend_schema(responses=dict)
    def get(self, request):
        return Response(purchasing.payables(branch_ids=request.membership.branch_ids()))


class MovesView(TenantAPIView):
    required_permissions = {"GET": "inventory.view"}

    @extend_schema(parameters=[OpenApiParameter("branch_id", int, required=True), OpenApiParameter("product_id", int)], responses=dict)
    def get(self, request):
        branch = branch_for(request, request.query_params.get("branch_id"))
        qs = StockMove.objects.filter(my_places(request), branch=branch).select_related("product", "warehouse").order_by("-id")
        if request.query_params.get("product_id"):
            qs = qs.filter(product_id=request.query_params["product_id"])
        show_cost = request.membership.has_perm("report.view.cost_profit")
        return Response([{"id": m.id, "product": m.product.name_ar, "kind": m.kind, "qty": str(m.qty), "place": m.warehouse.name if m.warehouse_id else "", "reason": m.reason,
                          "ref": m.source_type, "created_at": m.created_at, **({"value": str(m.value)} if show_cost else {})}
                         for m in qs[:200]])
