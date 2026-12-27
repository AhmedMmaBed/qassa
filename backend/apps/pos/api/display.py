from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.errors import DomainError
from apps.core.throttling import AtomicScopedRateThrottle
from apps.features.services import resolve
from apps.pos.models import PosDisplay, Register
from apps.pos.services import display
from apps.tenancy.api.base import TenantAPIView, branch_for
from apps.tenancy.context import get_register, tenant_context

MONEY = dict(max_digits=18, decimal_places=3, required=False, default=0)


class DisplaySerializer(serializers.ModelSerializer):
    class Meta:
        model = PosDisplay
        fields = ["id", "branch", "register", "name", "last_seen_at"]


class DisplayIn(serializers.Serializer):
    branch_id = serializers.IntegerField()
    register_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    name = serializers.CharField(max_length=60)


class DisplaysView(TenantAPIView):
    required_feature = "customer_display"
    required_permissions = {"GET": "pos.sell", "POST": "org.manage"}

    @extend_schema(responses=DisplaySerializer(many=True))
    def get(self, request):
        qs, allowed = PosDisplay.objects.filter(is_active=True).order_by("id"), request.membership.branch_ids()
        return Response(DisplaySerializer(qs if allowed is None else qs.filter(branch_id__in=allowed), many=True).data)

    @extend_schema(request=DisplayIn, responses={201: dict})
    def post(self, request):
        """The link is answered once, here; only its hash is kept."""
        s = DisplayIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        branch = branch_for(request, v["branch_id"])
        register = get_object_or_404(Register.objects.filter(branch=branch, is_active=True), pk=v["register_id"]) if v["register_id"] else None
        if PosDisplay.objects.filter(is_active=True).count() >= 200:
            raise DomainError(code="display_too_many")
        d, token = display.add(branch=branch, register=register, name=v["name"], user=request.user)
        return Response({**DisplaySerializer(d).data, "token": token}, status=status.HTTP_201_CREATED)


class DisplayView(TenantAPIView):
    required_feature = "customer_display"
    required_permissions = {"DELETE": "org.manage"}

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        d = get_object_or_404(PosDisplay.objects.filter(is_active=True), pk=pk)
        branch_for(request, d.branch_id)
        display.remove(d, request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ShownLineIn(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    qty = serializers.CharField(max_length=20)
    unit = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")
    price = serializers.DecimalField(**MONEY)
    total = serializers.DecimalField(**MONEY)


class ShownOfferIn(serializers.Serializer):
    name = serializers.CharField(max_length=80)
    amount = serializers.DecimalField(**MONEY)


class ShownCartIn(serializers.Serializer):
    """Everything a customer display may show. A field that is not here never leaves the till."""
    branch_id = serializers.IntegerField()
    status = serializers.ChoiceField(choices=["idle", "cart", "paid"])
    lines = ShownLineIn(many=True, required=False, max_length=300)
    offers = ShownOfferIn(many=True, required=False, max_length=30)
    subtotal = serializers.DecimalField(**MONEY)
    discount = serializers.DecimalField(**MONEY)
    total = serializers.DecimalField(**MONEY)
    paid = serializers.DecimalField(**MONEY)
    change = serializers.DecimalField(**MONEY)


class DisplayStateView(TenantAPIView):
    required_feature = "customer_display"
    required_permissions = {"POST": "pos.sell"}

    @extend_schema(request=ShownCartIn, responses=dict)
    def post(self, request):
        s = ShownCartIn(data=request.data)
        s.is_valid(raise_exception=True)
        branch = branch_for(request, s.validated_data["branch_id"])
        state = {k: v for k, v in s.data.items() if k != "branch_id"}
        return Response({"screens": display.show(branch=branch, register_id=get_register(), state=state)})


class PublicDisplayView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [AtomicScopedRateThrottle]
    throttle_scope = "display"

    @extend_schema(responses=dict)
    def get(self, request, token):
        got = display.read(token)
        if got is None or (getattr(request, "domain_tenant_id", None) and got[0].tenant_id != request.domain_tenant_id):
            raise Http404
        d, state = got
        with tenant_context(d.tenant_id):
            if not resolve.has(d.tenant_id, "customer_display", branch_id=d.branch_id):
                raise Http404
        r = Response({"shop": d.tenant.name, "branch_ar": d.branch.name_ar, "branch_en": d.branch.name_en, "state": state})
        r["Cache-Control"], r["X-Robots-Tag"] = "no-store", "noindex"
        return r
