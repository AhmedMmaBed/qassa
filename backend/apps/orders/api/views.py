"""The company's side of its online orders."""
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import serializers, status
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.core.money import qty_text
from apps.core.services.infra import idempotent
from apps.customers.models import Customer
from apps.features.services import resolve
from apps.orders.models import DeliveryZone, Order, QuoteRequest, Slot, TradeKey
from apps.orders.services import quotes, trade, work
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
        fields = ["id", "number", "status", "how", "branch", "branch_name", "name", "phone", "area", "block", "street", "building", "note", "zone_name", "goods_total", "delivery_price", "total", "day", "slot_start", "slot_end", "gift", "gift_message", "wrap_price", "install", "install_price", "missing",
                  "hold_until", "driver", "reason", "ended_by", "invoice", "invoice_number", "created_at"]
        read_only_fields = fields


def in_branches(request, qs):
    """Of the branches this member works in."""
    branches = request.membership.branch_ids()
    return qs if branches is None else qs.filter(branch_id__in=branches)


class OrderAPIView(TenantAPIView):
    required_feature = visit.FEATURE

    def rows(self):
        return in_branches(self.request, Order.objects.select_related("branch", "invoice"))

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
                                    "sku": x.product.sku, "qty": qty_text(x.qty), "unit_price": str(x.unit_price), "total": str(x.total), "serials": x.product.track_serial, "ordered": x.ordered, "weighed": bool(x.product.base_unit_id and x.product.base_unit.decimals)}
                                   for x in o.lines.select_related("product__base_unit").order_by("id")]})


class OrdersView(OrderAPIView):
    required_permissions = {"GET": MANAGE}

    @extend_schema(parameters=[OpenApiParameter("group", str, enum=[*GROUPS]), OpenApiParameter("search", str), OpenApiParameter("page", int)], responses=dict)
    def get(self, request):
        q, qs = request.query_params, self.rows()
        counts = {name: 0 for name in GROUPS if name != "ended"}
        for x in qs.exclude(status__in=GROUPS["ended"]).values("status").annotate(n=Count("id")).order_by():
            counts[next(g for g, states in GROUPS.items() if x["status"] in states)] += x["n"]
        counts["quotes"] = in_branches(request, QuoteRequest.objects.filter(is_open=True)).count()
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


class ChangedLineIn(serializers.Serializer):
    line = serializers.IntegerField(min_value=1)
    qty = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=0)
    product = serializers.IntegerField(min_value=1, required=False)        # something similar in its place


class ChangeIn(serializers.Serializer):
    lines = ChangedLineIn(many=True, allow_empty=False, max_length=100)

    def validate_lines(self, v):
        if len({x["line"] for x in v}) != len(v):
            raise serializers.ValidationError("a line twice")
        return v


class OrderChangeView(OrderStep):
    required_permissions = {"POST": MANAGE}
    body = ChangeIn

    def step(self, o, v):
        return work.change(o, lines=v["lines"], user=self.request.user)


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


class RowsView(OrderAPIView):
    """A short list of settings of the shop, and adding to it."""
    required_permissions = {"GET": MANAGE, "POST": "org.manage"}
    kind: type[serializers.ModelSerializer]
    order, most, full = ("id",), 200, ""

    def get(self, request):
        return Response(self.kind(self.kind.Meta.model.objects.order_by(*self.order), many=True).data)

    @idempotent
    def post(self, request):
        if self.kind.Meta.model.objects.count() >= self.most:
            raise DomainError(code=self.full)
        return save_row(request, self.kind(data=request.data), status.HTTP_201_CREATED)


class RowView(OrderAPIView):
    required_permissions = {"PATCH": "org.manage", "DELETE": "org.manage"}
    kind: type[serializers.ModelSerializer]

    def one(self, pk):
        return get_object_or_404(self.kind.Meta.model.objects.all(), pk=pk)

    def patch(self, request, pk):
        return save_row(request, self.kind(self.one(pk), data=request.data, partial=True))

    def delete(self, request, pk):
        x = self.one(pk)
        audit(f"order.{x._meta.model_name}_removed", tenant_id=x.tenant_id, actor=request.user, obj=x, data={"was": str(self.kind(x).data)[:300]})
        x.delete()       # orders keep their own copy
        return Response(status=status.HTTP_204_NO_CONTENT)


def save_row(request, s, code=status.HTTP_200_OK):
    s.is_valid(raise_exception=True)
    try:
        with transaction.atomic():
            x = s.save()
            audit(f"order.{x._meta.model_name}_saved", tenant_id=x.tenant_id, actor=request.user, obj=x, data={"now": str(s.data)[:300]})
    except IntegrityError:
        raise DomainError(code="name_exists")
    return Response(type(s)(x).data, status=code)


ROWS = lambda kind: dict(get=extend_schema(responses=kind(many=True)), post=extend_schema(request=kind, responses={201: kind}))            # noqa: E731
ROW = lambda kind: dict(patch=extend_schema(request=kind(partial=True), responses=kind), delete=extend_schema(responses={204: None}))      # noqa: E731


@extend_schema_view(**ROWS(ZoneSerializer))
class ZonesView(RowsView):
    kind, order, full = ZoneSerializer, ("name_ar", "id"), "zones_too_many"


@extend_schema_view(**ROW(ZoneSerializer))
class ZoneView(RowView):
    kind = ZoneSerializer


# ---------- when it delivers ----------
class SlotSerializer(serializers.ModelSerializer):
    days = serializers.ListField(child=serializers.IntegerField(min_value=0, max_value=6), min_length=1, max_length=7)

    class Meta:
        model = Slot
        fields = ["id", "days", "start", "end", "most", "is_active"]
        extra_kwargs = {"most": {"min_value": 1}}

    def validate_days(self, v):
        return sorted(set(v))

    def validate(self, d):
        start, end = (d.get(k, getattr(self.instance, k, None)) for k in ("start", "end"))
        if start and end and end <= start:
            raise serializers.ValidationError({"end": "must be after the start"})
        return d


@extend_schema_view(**ROWS(SlotSerializer))
class SlotsView(RowsView):
    kind, order, most, full = SlotSerializer, ("start", "end"), 24, "slots_too_many"


@extend_schema_view(**ROW(SlotSerializer))
class SlotView(RowView):
    kind = SlotSerializer


# ---------- trade customers' links ----------
class TradeIn(serializers.Serializer):
    customer = serializers.IntegerField(min_value=1)


class TradeView(OrderAPIView):
    """Who may see trade prices. A link is shown once, when it is made: only its hash is kept."""
    required_permissions = {"GET": "org.manage", "POST": "org.manage"}

    @extend_schema(responses=dict)
    def get(self, request):
        rows = TradeKey.objects.select_related("customer").order_by("customer__full_name", "id")[:500]
        return Response([{"id": k.id, "customer": k.customer_id, "name": k.customer.full_name, "phone": k.customer.phone, "created_at": k.created_at} for k in rows])

    @extend_schema(request=TradeIn, responses={201: dict})
    def post(self, request):       # not idempotent by key: the answer holds the link, and a kept answer would keep it readable
        s = TradeIn(data=request.data)
        s.is_valid(raise_exception=True)
        host = visit.address(request.membership.tenant)
        if not host:
            raise DomainError(code="shop_no_address")
        c = get_object_or_404(Customer.objects.filter(is_active=True, merged_into=None), pk=s.validated_data["customer"])
        return Response({"url": f"https://{host}/trade/{trade.issue(c, request.user)}"}, status=status.HTTP_201_CREATED)


class TradeKeyView(OrderAPIView):
    required_permissions = {"DELETE": "org.manage"}

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        trade.end(get_object_or_404(TradeKey.objects.select_related("customer"), pk=pk), request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------- price requests ----------
class QuoteSerializer(serializers.ModelSerializer):
    branch_name = serializers.CharField(source="branch.name_ar")
    quotation_number = serializers.CharField(source="quotation.number", default="")

    class Meta:
        model = QuoteRequest
        fields = ["id", "branch", "branch_name", "name", "phone", "note", "customer", "lines", "is_open", "quotation", "quotation_number", "created_at"]
        read_only_fields = fields


class QuoteAPIView(OrderAPIView):
    def rows(self):
        return in_branches(self.request, QuoteRequest.objects.select_related("branch", "quotation"))


class QuotesView(QuoteAPIView):
    required_permissions = {"GET": MANAGE}

    @extend_schema(parameters=[OpenApiParameter("open", str, enum=["yes", "no"]), OpenApiParameter("page", int)], responses=dict)
    def get(self, request):
        q = request.query_params
        qs, page = self.rows().filter(is_open=q.get("open") != "no"), max(int(q["page"]) if q.get("page", "").isdecimal() and len(q["page"]) < 7 else 1, 1)
        return Response({"count": qs.count(), "page": page, "page_size": PAGE, "results": QuoteSerializer(qs.order_by("-id")[(page - 1) * PAGE:page * PAGE], many=True).data})


class QuotedIn(serializers.Serializer):
    position = serializers.IntegerField(min_value=0, max_value=100)
    price = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001"))


class AnswerIn(serializers.Serializer):
    lines = QuotedIn(many=True, allow_empty=False, max_length=100)
    valid_days = serializers.IntegerField(min_value=1, max_value=365, default=7)


class QuoteStep(QuoteAPIView):
    def quote(self, pk):
        q = get_object_or_404(self.rows(), pk=pk)
        branch_for(self.request, q.branch_id)
        return q

    def done(self, q):
        return Response(QuoteSerializer(self.rows().get(pk=q.pk)).data)


class QuoteAnswerView(QuoteStep):
    """Becomes a quotation of the till, at prices a person typed."""
    required_permissions = {"POST": "pos.sell"}

    @extend_schema(request=AnswerIn, responses=QuoteSerializer)
    @idempotent
    def post(self, request, pk):
        q, s = self.quote(pk), AnswerIn(data=request.data)
        resolve.require(request.tenant_id, "quotations", branch_id=q.branch_id)
        s.is_valid(raise_exception=True)
        prices = {x["position"]: x["price"] for x in s.validated_data["lines"]}
        return self.done(quotes.answer(q, prices=prices, valid_days=s.validated_data["valid_days"], user=request.user, membership=request.membership))


class QuoteCloseView(QuoteStep):
    required_permissions = {"POST": MANAGE}

    @extend_schema(request=None, responses=QuoteSerializer)
    def post(self, request, pk):
        return self.done(quotes.close(self.quote(pk), user=request.user))
