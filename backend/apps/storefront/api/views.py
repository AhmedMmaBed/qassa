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
from apps.inventory.models import Product, ProductCategory
from apps.storefront.models import Design, Listing, Photo, Picture, Shop, SizeChart
from apps.storefront.services import design, manage, sections, visit
from apps.tenancy.api.base import TenantAPIView, branch_for
from apps.themes.services import builtin

VIEW, OWNER = "inventory.view", "org.manage"
PAGE = 50


def picture_url(key) -> str:
    return f"/api/v1/public/shop-pictures/{key}" if key else ""


class ShopSerializer(serializers.ModelSerializer):
    branch = serializers.IntegerField(source="branch_id", allow_null=True, required=False)
    pickup_branches = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=10, required=False)

    class Meta:
        model = Shop
        fields = ["name_ar", "name_en", "about_ar", "about_en", "branch", "licence_number", "phone", "whatsapp", "email", "address", "returns_ar", "returns_en",
                  "keep_back", "is_open", "sells", "pickup", "delivers", "cod_max", "hold_hours",
                  "pickup_branches", "days_ahead", "notice_hours", "gift_wrap", "wrap_price", "install_price", "substitutes", "quotes", "hide_prices"]
        extra_kwargs = {"keep_back": {"max_value": 100}, "cod_max": {"min_value": 0}, "wrap_price": {"min_value": 0}, "install_price": {"min_value": 0}}

    def validate_branch(self, v):
        return branch_for(self.context["request"], v).id if v is not None else None

    def validate_pickup_branches(self, v):
        return [branch_for(self.context["request"], b).id for b in dict.fromkeys(v)]

    def validate_whatsapp(self, v):
        return normalize_phone(v) if v.strip() else ""


class ShopAPIView(TenantAPIView):
    required_feature = visit.FEATURE

    def shop(self):
        return Shop.objects.first() or Shop(tenant_id=self.request.tenant_id)

    def out(self, shop):
        host = visit.address(self.request.membership.tenant)
        return Response({**ShopSerializer(shop).data, "logo_url": picture_url(shop.logo_key), "address_url": f"https://{host}" if host else "", "missing": manage.missing(shop),
                         "blocked": visit.why_closed(shop) if shop.branch_id else "", "listed": visit.shown().count(), "suits": manage.suits(shop)})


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
             "sale_price": str(p.sale_price) if p.sale_price is not None else None, "listed": hasattr(p, "listing"), "featured": hasattr(p, "listing") and p.listing.featured, "photos": p.more,
             "installs": hasattr(p, "listing") and p.listing.installs, "on_request": hasattr(p, "listing") and p.listing.on_request} for p in rows]})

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
        return p, lambda: Response([{"id": x.id, "image_url": picture_url(x.key), "option": x.option} for x in Photo.objects.filter(product=p).order_by("id")])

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


class PhotoIn(serializers.Serializer):
    option = serializers.CharField(max_length=60, allow_blank=True)


class PhotoView(ShopAPIView):
    required_permissions = {"PATCH": EDIT, "DELETE": EDIT}

    @extend_schema(request=PhotoIn, responses=dict)
    def patch(self, request, pk):
        """Which colour the picture shows."""
        photo, s = get_object_or_404(Photo.objects.select_related("product"), pk=pk), PhotoIn(data=request.data)
        s.is_valid(raise_exception=True)
        photo.option = s.validated_data["option"]
        if photo.option and photo.option not in manage.values_of(photo.product):
            raise DomainError(code="shop_option_unknown")
        photo.save(update_fields=["option"])
        return Response({"id": photo.id, "option": photo.option})

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        manage.remove_photo(get_object_or_404(Photo.objects.all(), pk=pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------- what is said about a product in the shop only ----------
class DetailsSerializer(serializers.ModelSerializer):
    size_chart = serializers.IntegerField(source="size_chart_id", allow_null=True, required=False)

    class Meta:
        model = Listing
        fields = ["specs_ar", "specs_en", "size_chart", "min_qty", "on_request", "installs"]

    def validate_size_chart(self, v):
        return get_object_or_404(SizeChart.objects.all(), pk=v).id if v is not None else None


class ListingDetailsView(ShopAPIView):
    """Only for a product that is in the shop: taking it out forgets these."""
    required_permissions = {"GET": VIEW, "PATCH": EDIT}

    def out_of(self, x):
        return Response({**DetailsSerializer(x).data, "options": manage.values_of(x.product)})

    def one(self, pk):
        return get_object_or_404(Listing.objects.select_related("product"), product_id=pk)

    @extend_schema(responses=dict)
    def get(self, request, pk):
        return self.out_of(self.one(pk))

    @extend_schema(request=DetailsSerializer(partial=True), responses=dict)
    def patch(self, request, pk):
        s = DetailsSerializer(self.one(pk), data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        return self.out_of(s.save())


class ChartSerializer(serializers.ModelSerializer):
    class Meta:
        model = SizeChart
        fields = ["id", "name_ar", "name_en", "rows"]

    def validate_name_ar(self, v):
        if SizeChart.objects.filter(name_ar=v).exclude(pk=self.instance and self.instance.pk).exists():
            raise DomainError(code="name_exists")
        return v

    def validate_rows(self, v):
        if len(visit.table(v)) < 2:
            raise serializers.ValidationError("a first line of titles, and one line at least under it")
        return v


class SizeChartsView(ShopAPIView):
    required_permissions = {"GET": VIEW, "POST": EDIT}

    @extend_schema(responses=ChartSerializer(many=True))
    def get(self, request):
        return Response(ChartSerializer(SizeChart.objects.order_by("name_ar"), many=True).data)

    @extend_schema(request=ChartSerializer, responses={201: ChartSerializer})
    def post(self, request):
        if SizeChart.objects.count() >= SizeChart.MOST:
            raise DomainError(code="shop_charts_limit", details={"max": SizeChart.MOST})
        s = ChartSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data, status=status.HTTP_201_CREATED)


class SizeChartView(ShopAPIView):
    required_permissions = {"PATCH": EDIT, "DELETE": EDIT}

    @extend_schema(request=ChartSerializer(partial=True), responses=ChartSerializer)
    def patch(self, request, pk):
        s = ChartSerializer(get_object_or_404(SizeChart.objects.all(), pk=pk), data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        get_object_or_404(SizeChart.objects.all(), pk=pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------- the design ----------
class RevisionIn(serializers.Serializer):
    revision = serializers.IntegerField(min_value=0, max_value=2 ** 31 - 2)


class DesignIn(RevisionIn):
    theme = serializers.CharField(max_length=40, required=False)
    look = serializers.DictField(child=serializers.CharField(max_length=20), required=False)
    options = serializers.DictField(child=serializers.DictField(child=serializers.CharField(max_length=20)), required=False)
    sections = serializers.ListField(child=serializers.DictField(), max_length=sections.MOST, required=False)


class DesignAPIView(ShopAPIView):
    def read(self, request, kind):
        s = kind(data=request.data)
        s.is_valid(raise_exception=True)
        return dict(s.validated_data)

    def draft(self, d: Design):
        return Response({"revision": d.revision, "changed": d.pk is None or d.published_at is None, "theme": design.theme(d)[0].about["name"], "look": design.look(d), "options": d.options, "sections": sections.still(d.sections)})


class DesignView(DesignAPIView):
    """The draft. Whoever may see the shop's settings may look at it; the owner changes it."""
    required_permissions = {"GET": VIEW, "PUT": OWNER, "DELETE": OWNER}

    @extend_schema(responses=dict)
    def get(self, request):
        return self.draft(design.editing(self.shop()))

    @extend_schema(request=DesignIn, responses=dict)
    def put(self, request):
        d = self.read(request, DesignIn)
        return self.draft(design.save(request.membership.tenant, d, d.pop("revision"), request.user))

    @extend_schema(responses=dict)
    def delete(self, request):
        design.discard(request.membership.tenant)
        return self.draft(design.editing(self.shop()))


class DesignChoicesView(DesignAPIView):
    """What the editor offers: the themes, the kinds of sections, and the company's own categories and pictures."""
    required_permissions = {"GET": VIEW}

    @extend_schema(responses=dict)
    def get(self, request):
        suited = design.beginning(self.shop()).theme
        old = Design.objects.filter(published_at__isnull=False).select_related("made_by").order_by("-published_at", "-id")
        return Response({
            "themes": [{**{k: builtin.load(n).about[k] for k in ("name", "name_ar", "name_en", "for_ar", "for_en", "look", "options")}, "suited": n == suited} for n in builtin.NAMES],
            "look": {k: v for k, v in design.LOOK.items() if k != "colour"}, "kinds": sections.SECTIONS, "most": sections.MOST,
            "categories": list(ProductCategory.objects.filter(is_active=True).order_by("sort", "id").values("id", "name_ar", "name_en")),
            "pictures": [{"id": p.id, "key": p.key, "image_url": picture_url(p.key)} for p in Picture.objects.order_by("-id")],
            "published": [{"id": d.id, "theme": d.theme, "at": d.published_at, "by": d.made_by.full_name if d.made_by else ""} for d in old]})


class DesignPublishView(DesignAPIView):
    required_permissions = {"POST": OWNER}

    @extend_schema(request=RevisionIn, responses=dict)
    def post(self, request):
        return self.draft(design.publish(request.membership.tenant, self.read(request, RevisionIn)["revision"], request.user))


class DesignGoBackView(DesignAPIView):
    required_permissions = {"POST": OWNER}

    @extend_schema(request=RevisionIn, responses=dict)
    def post(self, request, pk):
        get_object_or_404(Design.objects.filter(published_at__isnull=False), pk=pk)
        return self.draft(design.go_back(request.membership.tenant, pk, self.read(request, RevisionIn)["revision"], request.user))


class DesignPreviewView(DesignAPIView):
    closed_in_review = ("POST",)      # anyone with the address could look at it
    required_permissions = {"POST": VIEW}

    @extend_schema(request=None, responses=dict)
    def post(self, request):
        origin = request.headers.get("Origin") or f"{request.scheme}://{request.get_host()}"
        return Response({"url": design.preview(request.membership.tenant, origin)})


class DesignPicturesView(DesignAPIView):
    closed_in_review = ("POST",)
    parser_classes = [MultiPartParser]
    required_permissions = {"POST": OWNER}

    @extend_schema(request={"multipart/form-data": OpenApiTypes.OBJECT}, responses=dict)
    def post(self, request):
        if not request.FILES.get("file"):
            raise DomainError(code="image_invalid")
        p = design.add_picture(request.membership.tenant, request.FILES["file"])
        return Response({"id": p.id, "key": p.key, "image_url": picture_url(p.key)}, status=status.HTTP_201_CREATED)


class DesignPictureView(DesignAPIView):
    required_permissions = {"DELETE": OWNER}

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        design.remove_picture(request.membership.tenant, get_object_or_404(Picture.objects.all(), pk=pk))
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
