"""The company's side of its online orders."""
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.core.money import qty_text
from apps.core.services.infra import idempotent
from apps.orders.models import DeliveryZone, Order
from apps.orders.services import work
from apps.pos.api.views import SalePaymentIn
from apps.pos.services import sales
from apps.storefront.services import visit
from apps.tenancy.api.base import TenantAPIView, branch_for

MANAGE, PAGE = "orders.manage", 50
S = Order.Status
GROUPS = {"new": [S.NEW], "work": [S.PREPARING, S.READY], "out": [S.OUT], "ended": [S.DONE, S.CANCELLED, S.REFUSED]}


class OrderSerializer(serializers.ModelSerializer):
    branch_name = serializers.CharField(source="branch.name_ar")
    invoice_number = serializers.CharField(source="invoice.number", default="")

    class Meta:
        model = Order
        fields = ["id", "number", "status", "how", "branch", "branch_name", "name", "phone", "area", "block", "street", "building", "note", "zone_name", "goods_total", "delivery_price", "total",
                  "hold_until", "driver", "reason", "ended_by", "invoice", "invoice_number", "created_at"]
        read_only_fields = fields


class OrderAPIView(TenantAPIView):
    required_feature = visit.FEATURE

    def rows(self):
        qs, branches = Order.objects.select_related("branch", "invoice"), self.request.membership.branch_ids()
        return qs if branches is None else qs.filter(branch_id__in=branches)

    def order(self, pk):
        o = get_object_or_404(self.rows(), pk=pk)
        branch_for(self.request, o.branch_id)
        return o

    def out(self, o):
        o = self.rows().get(pk=o.pk)
        host = visit.address(self.request.membership.tenant)
        return Response({**OrderSerializer(o).data, "page_url": f"https://{host}/{'en/' if o.lang == 'en' else ''}o/{o.token}" if host else "",
                         "balance": str(sales.invoice_state(o.invoice)["balance"]) if o.status == S.OUT else None,
                         "lines": [{"id": x.id, "product": x.product_id, "name_ar": x.name_ar, "name_en": x.name_en, "options": " / ".join(str(v) for v in x.product.attributes.values()) if x.product.parent_id else "",
                                    "sku": x.product.sku, "qty": qty_text(x.qty), "unit_price": str(x.unit_price), "total": str(x.total), "serials": x.product.track_serial}
                                   for x in o.lines.select_related("product").order_by("id")]})


class OrdersView(OrderAPIView):
    required_permissions = {"GET": MANAGE}

    @extend_schema(parameters=[OpenApiParameter("group", str, enum=[*GROUPS]), OpenApiParameter("search", str), OpenApiParameter("page", int)], responses=dict)
    def get(self, request):
        q, qs = request.query_params, self.rows()
        counts = {name: 0 for name in GROUPS if name != "ended"}
        for x in qs.exclude(status__in=GROUPS["ended"]).values("status").annotate(n=Count("id")).order_by():
            counts[next(g for g, states in GROUPS.items() if x["status"] in states)] += x["n"]
        if text := q.get("search", "").strip()[:40]:
            qs = qs.filter(Q(number__icontains=text) | Q(name__icontains=text) | Q(phone__contains=text))
        else:
            qs = qs.filter(status__in=GROUPS.get(q.get("group", ""), GROUPS["new"]))
        n, page = qs.count(), max(int(q["page"]) if q.get("page", "").isdecimal() and len(q["page"]) < 7 else 1, 1)
        oldest_first = not text and q.get("group") != "ended"
        rows = qs.order_by("id" if oldest_first else "-id")[(page - 1) * PAGE:page * PAGE]
        return Response({"count": n, "page": page, "page_size": PAGE, "counts": counts, "results": OrderSerializer(rows, many=True).data})


class OrderView(OrderAPIView):
    required_permissions = {"GET": MANAGE}

    @extend_schema(operation_id="orders_one", responses=dict)
    def get(self, request, pk):
        return self.out(self.order(pk))


class OrderStep(OrderAPIView):
    """One step of an order. Each has its own address and its own permission; pressing twice does it once."""
    body: type[serializers.Serializer] | None = None

    def step(self, o, v):
        raise NotImplementedError

    @extend_schema(request=None, responses=dict)
    @idempotent
    def post(self, request, pk):
        o, v = self.order(pk), {}
        if self.body:
            s = self.body(data=request.data)
            s.is_valid(raise_exception=True)
            v = s.validated_data
        return self.out(self.step(o, v))


class OrderAcceptView(OrderStep):
    required_permissions = {"POST": MANAGE}

    def step(self, o, v):
        return work.accept(o, user=self.request.user)


class OrderReadyView(OrderStep):
    required_permissions = {"POST": MANAGE}

    def step(self, o, v):
        return work.ready(o, user=self.request.user)


class ReasonIn(serializers.Serializer):
    reason = serializers.CharField(max_length=300)


class OrderCancelView(OrderStep):
    required_permissions = {"POST": MANAGE}
    body = ReasonIn

    def step(self, o, v):
        return work.cancel(o, by="shop", reason=v["reason"], user=self.request.user)


class PiecesIn(serializers.Serializer):
    line = serializers.IntegerField(min_value=1)
    serials = serializers.ListField(child=serializers.CharField(max_length=60), max_length=500)


class LeaveIn(serializers.Serializer):
    payments = SalePaymentIn(many=True, required=False, default=list)      # collected at the branch: what the customer pays now
    driver = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    pieces = PiecesIn(many=True, required=False, default=list)             # goods tracked piece by piece


class OrderLeaveView(OrderStep):
    """The goods go out and the invoice is issued, so this is selling."""
    required_permissions = {"POST": "pos.sell"}
    body = LeaveIn

    def step(self, o, v):
        return work.leave(o, user=self.request.user, membership=self.request.membership, driver=v["driver"], payments=[sales.PaymentIn(**x) for x in v["payments"]],
                          serials={x["line"]: x["serials"] for x in v["pieces"]})


class PaidIn(serializers.Serializer):
    payments = SalePaymentIn(many=True, required=False, default=list)


class OrderPaidView(OrderStep):
    required_permissions = {"POST": "pos.sell"}
    body = PaidIn

    def step(self, o, v):
        return work.paid(o, user=self.request.user, payments=[sales.PaymentIn(**x) for x in v["payments"]])


class OrderRefusedView(OrderStep):
    required_permissions = {"POST": "pos.return"}
    body = ReasonIn

    def step(self, o, v):
        return work.refused(o, reason=v["reason"], user=self.request.user)


# ---------- where the shop delivers ----------
class ZoneSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeliveryZone
        fields = ["id", "name_ar", "name_en", "price", "minimum", "free_from", "is_active"]
        extra_kwargs = {k: {"min_value": 0} for k in ("price", "minimum", "free_from")}


class ZonesView(OrderAPIView):
    required_permissions = {"GET": MANAGE, "POST": "org.manage"}

    @extend_schema(responses=ZoneSerializer(many=True))
    def get(self, request):
        return Response(ZoneSerializer(DeliveryZone.objects.order_by("name_ar", "id"), many=True).data)

    @extend_schema(request=ZoneSerializer, responses={201: ZoneSerializer})
    @idempotent
    def post(self, request):
        if DeliveryZone.objects.count() >= 200:
            raise DomainError(code="zones_too_many")
        return save_zone(request, ZoneSerializer(data=request.data), status.HTTP_201_CREATED)


class ZoneView(OrderAPIView):
    required_permissions = {"PATCH": "org.manage", "DELETE": "org.manage"}

    @extend_schema(request=ZoneSerializer(partial=True), responses=ZoneSerializer)
    def patch(self, request, pk):
        return save_zone(request, ZoneSerializer(get_object_or_404(DeliveryZone.objects.all(), pk=pk), data=request.data, partial=True))

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        z = get_object_or_404(DeliveryZone.objects.all(), pk=pk)
        audit("order.zone_removed", tenant_id=z.tenant_id, actor=request.user, obj=z, data={"name": z.name_ar})
        z.delete()       # orders keep their own copy of its name and price
        return Response(status=status.HTTP_204_NO_CONTENT)


def save_zone(request, s, code=status.HTTP_200_OK):
    s.is_valid(raise_exception=True)
    try:
        with transaction.atomic():
            z = s.save()
            audit("order.zone_saved", tenant_id=z.tenant_id, actor=request.user, obj=z, data={"name": z.name_ar, "price": str(z.price)})
    except IntegrityError:
        raise DomainError(code="name_exists")
    return Response(ZoneSerializer(z).data, status=code)
