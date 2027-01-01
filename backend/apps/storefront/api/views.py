"""The company's side of its online shop. The shop itself is served elsewhere (apps/storefront/pages.py)."""
from django.db.models import Count
from django.http import FileResponse, Http404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.generics import get_object_or_404
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.errors import DomainError
from apps.customers.services.phone import normalize_phone
from apps.inventory.api.retail import EDIT
from apps.inventory.models import Product
from apps.storefront.models import Photo, Shop
from apps.storefront.services import manage, visit
from apps.tenancy.api.base import TenantAPIView, branch_for

VIEW, OWNER = "inventory.view", "org.manage"
PAGE = 50


def picture_url(key) -> str:
    return f"/api/v1/public/shop-pictures/{key}" if key else ""


class ShopSerializer(serializers.ModelSerializer):
    branch = serializers.IntegerField(source="branch_id", allow_null=True, required=False)

    class Meta:
        model = Shop
        fields = ["name_ar", "name_en", "about_ar", "about_en", "branch", "licence_number", "phone", "whatsapp", "email", "address", "returns_ar", "returns_en",
                  "keep_back", "colour", "is_open", "sells", "pickup", "delivers", "cod_max", "hold_hours"]
        extra_kwargs = {"keep_back": {"max_value": 100}, "cod_max": {"min_value": 0}}

    def validate_branch(self, v):
        return branch_for(self.context["request"], v).id if v is not None else None

    def validate_whatsapp(self, v):
        return normalize_phone(v) if v.strip() else ""


class ShopAPIView(TenantAPIView):
    required_feature = visit.FEATURE

    def shop(self):
        return Shop.objects.first() or Shop(tenant_id=self.request.tenant_id)

    def out(self, shop):
        host = visit.address(self.request.membership.tenant)
        return Response({**ShopSerializer(shop).data, "logo_url": picture_url(shop.logo_key), "address_url": f"https://{host}" if host else "", "missing": manage.missing(shop),
                         "blocked": visit.why_closed(shop) if shop.branch_id else "", "listed": visit.shown().count()})


class ShopView(ShopAPIView):
    required_permissions = {"GET": VIEW, "PATCH": OWNER}

    @extend_schema(responses=dict)
    def get(self, request):
        return self.out(self.shop())

    @extend_schema(request=ShopSerializer(partial=True), responses=dict)
    def patch(self, request):
        s = ShopSerializer(data=request.data, partial=True, context={"request": request})
        s.is_valid(raise_exception=True)
        return self.out(manage.save(request.membership.tenant, s.validated_data, request.user))


class ShopLogoView(ShopAPIView):
    closed_in_review = ("POST",)      # these pictures are public
    parser_classes = [MultiPartParser]
    required_permissions = {"POST": OWNER, "DELETE": OWNER}

    def _set(self, request, f):
        shop = manage.save(request.membership.tenant, {}, request.user)
        manage.set_logo(shop, f)
        return self.out(shop)

    @extend_schema(request={"multipart/form-data": OpenApiTypes.OBJECT}, responses=dict)
    def post(self, request):
        if not request.FILES.get("file"):
            raise DomainError(code="image_invalid")
        return self._set(request, request.FILES["file"])

    @extend_schema(responses=dict)
    def delete(self, request):
        return self._set(request, None)


class ListingIn(serializers.Serializer):
    ids = serializers.ListField(child=serializers.IntegerField(min_value=1), min_length=1, max_length=500, required=False)
    everything = serializers.BooleanField(required=False, default=False)        # all that match `search` and `category`
    search = serializers.CharField(required=False, allow_blank=True, max_length=60, default="")
    category = serializers.IntegerField(required=False, min_value=1)
    listed = serializers.BooleanField(required=False)
    featured = serializers.BooleanField(required=False)

    def validate(self, d):
        if ("ids" in d) == d["everything"] or not {"listed", "featured"} & set(d):
            raise serializers.ValidationError("say which products, and what to do with them")
        return d


class ShopProductsView(ShopAPIView):
    required_permissions = {"GET": VIEW, "POST": EDIT}

    def rows(self, search, category):
        qs = visit.search(visit.sellable(), search)
        return qs.filter(category_id__in=visit.below(category)) if category else qs

    @extend_schema(parameters=[OpenApiParameter("search", str), OpenApiParameter("category", int), OpenApiParameter("listed", str, enum=["yes", "no"]), OpenApiParameter("page", int)], responses=dict)
    def get(self, request):
        q = request.query_params
        num = lambda k: int(q[k]) if q.get(k, "").isdecimal() and len(q[k]) < 10 else 0     # noqa: E731
        qs = self.rows(q.get("search", ""), num("category"))
        if q.get("listed") in ("yes", "no"):
            qs = qs.filter(listing__isnull=q["listed"] == "no")
        n, page = qs.count(), max(num("page"), 1)
        rows = qs.select_related("category", "listing").annotate(more=Count("photos")).order_by("name_ar", "id")[(page - 1) * PAGE:page * PAGE]
        return Response({"count": n, "page": page, "page_size": PAGE, "results": [
            {"id": p.id, "name_ar": p.name_ar, "name_en": p.name_en, "category_name": p.category.name_ar if p.category_id else "", "image_url": picture_url(p.image_key),
             "sale_price": str(p.sale_price) if p.sale_price is not None else None, "listed": hasattr(p, "listing"), "featured": hasattr(p, "listing") and p.listing.featured, "photos": p.more} for p in rows]})

    @extend_schema(request=ListingIn, responses=dict)
    def post(self, request):
        s = ListingIn(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        rows = self.rows(d["search"], d.get("category")) if d["everything"] else Product.objects.filter(id__in=d["ids"])
        return Response({"changed": manage.list_products(rows, listed=d.get("listed"), featured=d.get("featured"), actor=request.user)})


class ProductPhotosView(ShopAPIView):
    closed_in_review = ("POST",)      # these pictures are public
    parser_classes = [MultiPartParser]
    required_permissions = {"GET": VIEW, "POST": EDIT}

    def photos(self, pk):
        p = get_object_or_404(Product.objects.all(), pk=pk)
        return p, lambda: Response([{"id": x.id, "image_url": picture_url(x.key)} for x in Photo.objects.filter(product=p).order_by("id")])

    @extend_schema(responses=dict)
    def get(self, request, pk):
        return self.photos(pk)[1]()

    @extend_schema(request={"multipart/form-data": OpenApiTypes.OBJECT}, responses=dict)
    def post(self, request, pk):
        p, out = self.photos(pk)
        if not request.FILES.get("file"):
            raise DomainError(code="image_invalid")
        manage.add_photo(p, request.FILES["file"])
        return out()


class PhotoView(ShopAPIView):
    required_permissions = {"DELETE": EDIT}

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        manage.remove_photo(get_object_or_404(Photo.objects.all(), pk=pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


class PublicPictureView(APIView):
    """For the back-office's own screens: an <img> cannot say which company it is for, so the key alone opens it, as with product pictures."""
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(responses={200: OpenApiTypes.BINARY})
    def get(self, request, key):
        owner, f = visit.picture(key)
        if owner is None or owner.status == owner.Status.SUSPENDED or (getattr(request, "domain_tenant_id", None) or owner.id) != owner.id:
            raise Http404
        r = FileResponse(f.open("rb"), content_type="image/jpeg")
        r["Cache-Control"] = "public, max-age=604800, immutable"
        r["X-Content-Type-Options"], r["X-Robots-Tag"] = "nosniff", "noindex"
        return r
