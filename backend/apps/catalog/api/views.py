from datetime import date

from django.db import IntegrityError, transaction
from django.db.models import Prefetch, Q
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework import serializers, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.generics import get_object_or_404
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView
from rest_framework.response import Response

from apps.catalog.models import Service, ServiceCategory, ServicePrice
from apps.catalog.services.pricing import set_price
from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.core.services.infra import idempotent
from apps.tenancy.api.base import TenantAPIView
from apps.tenancy.models import Branch


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ServiceCategory
        fields = ["id", "name_ar", "name_en", "business_type", "sort"]
        validators = []  # duplicate names are reported as category_name_exists by the view


class PriceSerializer(serializers.ModelSerializer):
    class Meta:
        model = ServicePrice
        fields = ["id", "branch", "price", "valid_from", "valid_to"]


ART_KEYS = {"baby", "boyBig", "boy", "trimB", "washB", "qadhla", "pixie", "bob", "french", "straw", "layered", "trimG", "washG",
            "dryS", "dryM", "dryL", "oil", "waveS", "waveL", "keratin", "beard", "beardTrim", "shave", "mask", "dyeM", "dyeW"}


class ServiceSerializer(serializers.ModelSerializer):
    current_price = serializers.SerializerMethodField()
    image_url = serializers.SerializerMethodField()

    def get_image_url(self, obj) -> str:
        from apps.catalog.services.images import url
        return url(obj)
    business_type = serializers.CharField(source="category.business_type", read_only=True)

    class Meta:
        model = Service
        fields = ["id", "category", "business_type", "name_ar", "name_en", "duration_minutes", "home_visit", "open_price",
                  "art", "is_active", "current_price", "upsell", "rebook_days", "image_url"]
        validators = []  # duplicate names are reported as service_name_exists by the view

    def get_current_price(self, obj) -> str | None:
        """Company default price valid today (branch overrides are listed under /prices)."""
        today = self.context["today"]
        for p in obj.prices.all():
            if p.branch_id is None and p.valid_from <= today and (p.valid_to is None or p.valid_to > today):
                return str(p.price)
        return None

    def validate_rebook_days(self, value):
        if value and not 7 <= value <= 180:
            raise serializers.ValidationError("7–180 days, or 0 for none")
        return value

    def validate(self, data):
        if data.get("upsell") and self.instance and data["upsell"].id == self.instance.id:
            raise serializers.ValidationError({"upsell": "a service can't suggest itself"})
        return data

    def validate_art(self, value):
        if value and value not in ART_KEYS:
            raise serializers.ValidationError("unknown art")
        return value

    def validate_category(self, value):
        if not ServiceCategory.objects.filter(id=value.id).exists():  # scoped: other tenants' rows are invisible
            raise serializers.ValidationError("unknown category")
        return value


class ServiceIn(ServiceSerializer):
    price = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0, write_only=True, required=False)

    class Meta(ServiceSerializer.Meta):
        fields = ServiceSerializer.Meta.fields + ["price"]


class PriceIn(serializers.Serializer):
    price = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0)
    branch_id = serializers.IntegerField(required=False, allow_null=True)
    valid_from = serializers.DateField(required=False)


class CategoriesView(TenantAPIView):
    required_permissions = {"GET": "catalog.view", "POST": "catalog.manage"}

    @extend_schema(responses=CategorySerializer(many=True))
    def get(self, request):
        return Response(CategorySerializer(ServiceCategory.objects.order_by("business_type", "sort", "id"), many=True).data)

    @extend_schema(request=CategorySerializer, responses={201: CategorySerializer})
    def post(self, request):
        s = CategorySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                cat = s.save()
        except IntegrityError:
            raise DomainError(code="category_name_exists")
        return Response(CategorySerializer(cat).data, status=status.HTTP_201_CREATED)


def _services():
    return Service.objects.select_related("category").prefetch_related(
        Prefetch("prices", queryset=ServicePrice.objects.all())).order_by("category__sort", "id")


class ServicesView(TenantAPIView):
    required_permissions = {"GET": "catalog.view", "POST": "catalog.manage"}

    @extend_schema(parameters=[OpenApiParameter("business_type", str), OpenApiParameter("q", str)],
                   responses=ServiceSerializer(many=True))
    def get(self, request):
        qs = _services()
        if bt := request.query_params.get("business_type"):
            qs = qs.filter(category__business_type=bt)
        if q := request.query_params.get("q"):
            qs = qs.filter(Q(name_ar__icontains=q) | Q(name_en__icontains=q))
        return Response(ServiceSerializer(qs, many=True, context={"today": business_date()}).data)

    @extend_schema(request=ServiceIn, responses={201: ServiceSerializer})
    def post(self, request):
        s = ServiceIn(data=request.data, context={"today": business_date()})
        s.is_valid(raise_exception=True)
        price = s.validated_data.pop("price", None)
        try:
            with transaction.atomic():
                service = s.save()
        except IntegrityError:
            raise DomainError(code="service_name_exists")
        if price is not None:
            if not request.membership.has_perm("catalog.price.change"):
                raise DomainError(code="permission_price_change")
            set_price(service, price=price, user=request.user)
        return Response(ServiceSerializer(_services().get(id=service.id), context={"today": business_date()}).data,
                        status=status.HTTP_201_CREATED)


class ServiceDetailView(TenantAPIView):
    required_permissions = {"PATCH": "catalog.manage"}

    @extend_schema(request=ServiceSerializer, responses=ServiceSerializer)
    def patch(self, request, pk):
        service = get_object_or_404(Service.objects.all(), pk=pk)
        s = ServiceSerializer(service, data=request.data, partial=True, context={"today": business_date()})
        s.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                s.save()
        except IntegrityError:
            raise DomainError(code="service_name_exists")
        return Response(ServiceSerializer(_services().get(id=pk), context={"today": business_date()}).data)


class ServicePricesView(TenantAPIView):
    required_permissions = {"GET": "catalog.view", "POST": "catalog.price.change"}

    @extend_schema(responses=PriceSerializer(many=True))
    def get(self, request, pk):
        service = get_object_or_404(Service.objects.all(), pk=pk)
        return Response(PriceSerializer(service.prices.order_by("branch_id", "-valid_from"), many=True).data)

    @extend_schema(request=PriceIn, responses={201: PriceSerializer})
    @idempotent
    def post(self, request, pk):
        service = get_object_or_404(Service.objects.all(), pk=pk)
        s = PriceIn(data=request.data)
        s.is_valid(raise_exception=True)
        branch_id = s.validated_data.get("branch_id")
        if branch_id is not None and not Branch.objects.filter(id=branch_id).exists():
            raise DomainError(code="branch_unknown")
        row = set_price(service, price=s.validated_data["price"], branch_id=branch_id,
                        valid_from=s.validated_data.get("valid_from"), user=request.user)
        return Response(PriceSerializer(row).data, status=status.HTTP_201_CREATED)


class ServiceImageView(TenantAPIView):
    """Upload (multipart 'file') or remove the photo the customer app shows for this service."""
    parser_classes = [MultiPartParser]
    required_permissions = {"POST": "catalog.manage", "DELETE": "catalog.manage"}

    @extend_schema(request={"multipart/form-data": OpenApiTypes.OBJECT}, responses=dict)
    def post(self, request, pk):
        from apps.catalog.services import images
        svc = get_object_or_404(Service.objects.all(), pk=pk)
        f = request.FILES.get("file")
        if f is None:
            raise DomainError(code="image_invalid")
        images.store(svc, f)
        return Response({"image_url": images.url(svc)})

    @extend_schema(responses=dict)
    def delete(self, request, pk):
        from apps.catalog.services import images
        svc = get_object_or_404(Service.objects.all(), pk=pk)
        images.remove(svc)
        return Response({"image_url": ""})


class PublicServiceImageView(APIView):
    """Service photo for the customer app and PWA. Public marketing content; cached by version in the URL.

    Tenant resolution is fail-closed (F6). The image is served only when the owning salon is itself
    publicly visible, by exactly the same rule as the storefront (apps/tenancy/api/public.py):

      * On a COMPANY host (domain_tenant_id set) the image MUST belong to that salon — a host for salon A
        can never serve salon B's image, whatever service id is requested (hard cross-tenant isolation).
      * On the PLATFORM host (the picker app selects a salon by slug, D-001) any salon's image is public
        marketing content BUT a SUSPENDED salon stays hidden, with no 2xx that would reveal it exists —
        matching the storefront's 404 policy. The previous guard skipped the tenant check entirely when
        domain_tenant_id was falsy, so suspended salons' images leaked on the platform host.
    """
    permission_classes = [AllowAny]
    authentication_classes = [SessionAuthentication]      # only to know a company's own people while it waits for approval

    @extend_schema(responses={200: OpenApiTypes.BINARY})
    def get(self, request, pk):
        from django.http import FileResponse, Http404

        from apps.tenancy.models import Tenant
        from apps.tenancy.services.review import picture_cache
        svc = Service.unscoped.filter(id=pk, is_active=True).exclude(image="").first()
        if svc is None:
            raise Http404
        # Company host: the image must belong to the salon that owns the host (fail-closed).
        if request.domain_tenant_id and svc.tenant_id != request.domain_tenant_id:
            raise Http404
        # Any host: a suspended salon is hidden exactly like its storefront (no existence hint).
        if not Tenant.objects.filter(id=svc.tenant_id).exclude(status=Tenant.Status.SUSPENDED).exists():
            raise Http404
        cache = picture_cache(request, svc.tenant_id)      # not public until our team has approved a company opened on the site
        r = FileResponse(svc.image.open("rb"), content_type="image/jpeg")
        r["Cache-Control"] = cache
        r["X-Content-Type-Options"] = "nosniff"
        r["X-Robots-Tag"] = "noindex"  # marketing image; don't let it be search-indexed per tenant
        return r
