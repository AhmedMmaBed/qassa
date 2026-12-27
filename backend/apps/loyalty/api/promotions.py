"""Offers, their coupon codes, points rules."""
import secrets

from django.db import IntegrityError, transaction
from django.db.models import ProtectedError, Sum
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.customers.models import CustomerGroup
from apps.inventory.api.retail import Ref, paged
from apps.inventory.models import Brand, Product, ProductCategory
from apps.loyalty.models import Coupon, EarnRule, Promotion, PromotionItem
from apps.tenancy.api.base import TenantAPIView, branch_for
from apps.tenancy.models import Branch

LETTERS = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
DEALS = {"buy_get", "mix", "bundle"}


class _Target(serializers.Serializer):
    product = Ref(Product, required=False, allow_null=True)
    category = Ref(ProductCategory, required=False, allow_null=True)
    brand = Ref(Brand, required=False, allow_null=True)

    def validate(self, d):
        if sum(1 for k in ("product", "category", "brand") if d.get(k)) != 1:
            raise serializers.ValidationError("one of product, category, brand")
        return d


class PromotionItemIn(_Target):
    role = serializers.ChoiceField(choices=PromotionItem.Role.choices, default="in")
    qty = serializers.IntegerField(min_value=1, max_value=999, default=1)


class PromotionSerializer(serializers.ModelSerializer):
    items = PromotionItemIn(many=True, required=False, write_only=True)
    branches = serializers.ListField(child=serializers.IntegerField(), required=False, max_length=200)
    customer_groups = serializers.ListField(child=serializers.IntegerField(), required=False, max_length=200)
    weekdays = serializers.ListField(child=serializers.IntegerField(min_value=0, max_value=6), required=False, max_length=7)

    class Meta:
        model = Promotion
        fields = ["id", "name_ar", "name_en", "kind", "value", "buy_qty", "get_qty", "min_qty", "min_total", "max_times", "max_discount", "max_uses", "max_uses_per_customer",
                  "budget", "branches", "customer_groups", "valid_from", "valid_to", "weekdays", "time_from", "time_to", "priority", "combine", "with_coupon",
                  "on_special_price", "below_minimum", "needs_code", "is_active", "items"]
        extra_kwargs = {k: {"min_value": 0} for k in ("min_qty", "min_total")} | {k: {"min_value": 1} for k in ("max_times", "max_uses", "max_uses_per_customer")}

    def _known(self, ids, model):
        ids = sorted(set(ids))
        if model.objects.filter(id__in=ids).count() != len(ids):
            raise serializers.ValidationError("unknown")
        return ids

    def validate_branches(self, v):
        return self._known(v, Branch)

    def validate_customer_groups(self, v):
        return self._known(v, CustomerGroup)

    def validate_weekdays(self, v):
        return sorted(set(v))

    def validate(self, d):
        get = lambda k, default=None: d.get(k, getattr(self.instance, k, default) if self.instance else default)   # noqa: E731
        kind, bad = get("kind"), {}
        if get("value") is None or get("value") <= 0 or (kind in ("percent", "buy_get", "basket_percent") and get("value") > 100):
            bad["value"] = "a percentage is 0 to 100; an amount is above zero"
        if kind == "buy_get" and not (get("buy_qty", 0) and get("get_qty", 0)):
            bad["buy_qty"] = "how many to buy and how many to get"
        if kind == "mix" and get("buy_qty", 0) < 2:
            bad["buy_qty"] = "two or more"
        for k in ("max_discount", "budget"):
            if get(k) is not None and get(k) <= 0:
                bad[k] = "above zero, or empty"
        if get("valid_from") and get("valid_to") and get("valid_to") < get("valid_from"):
            bad["valid_to"] = "ends before it starts"
        if (get("time_from") is None) != (get("time_to") is None) or (get("time_from") is not None and get("time_from") == get("time_to")):
            bad["time_to"] = "both hours, and not the same"
        items = d.get("items")
        if items is not None or self.instance is None:
            items = items or []
            ins = [i for i in items if i["role"] == "in"]
            if kind == "bundle" and (not ins or sum(i["qty"] for i in ins) < 2):
                bad["items"] = "a bundle needs its products"
            if kind != "buy_get" and any(i["role"] == "get" for i in items):
                bad["items"] = "a gift belongs to buy and get"
            keys = [(i["role"], *(getattr(i.get(k), "id", None) for k in ("product", "category", "brand"))) for i in items]
            if len(set(keys)) != len(keys):
                bad["items"] = "listed twice"
        elif kind == "bundle" and self.instance.kind != "bundle":
            bad["items"] = "a bundle needs its products"
        if bad:
            raise serializers.ValidationError(bad)
        return d


def _out(p, used) -> dict:
    return PromotionSerializer(p).data | {
        "used": used.get("n") or 0, "given": str(used.get("s") or "0.000"),
        "items": [{"role": i.role, "product": i.product_id, "category": i.category_id, "brand": i.brand_id, "qty": i.qty,
                   "name_ar": (i.product or i.category or i.brand).name_ar, "name_en": (i.product or i.category or i.brand).name_en}
                  for i in p.items.select_related("product", "category", "brand").order_by("role", "id")]}


def _full(p) -> dict:
    return _out(p, p.uses.aggregate(n=Sum("uses"), s=Sum("discount")))


def _own_offer(request, p):
    allowed = request.membership.branch_ids()
    if allowed is not None and (not p.branches or not set(p.branches) <= set(allowed)):
        raise DomainError(code="promotion_own_branches")


def _write(request, s) -> Promotion:
    items = s.validated_data.pop("items", None)
    allowed = request.membership.branch_ids()
    if allowed is not None:       # a branch manager makes offers for their own branches only
        wanted = s.validated_data.get("branches", s.instance.branches if s.instance else [])
        if not wanted:
            raise DomainError(code="promotion_own_branches")
        for b in {*wanted, *(s.instance.branches if s.instance else [])}:
            branch_for(request, b)
        if s.instance and not s.instance.branches:
            raise DomainError(code="promotion_own_branches")
    with transaction.atomic():
        p = s.save()
        if items is not None:
            p.items.all().delete()
            PromotionItem.objects.bulk_create([PromotionItem(tenant_id=p.tenant_id, promotion=p, **i) for i in items])
        audit("promotion.saved", tenant_id=p.tenant_id, actor=request.user, obj=p,
              data={"name": p.name_ar, "kind": p.kind, "value": str(p.value), "active": p.is_active, "items": len(items) if items is not None else None})
    return p


class PromotionsView(TenantAPIView):
    required_feature = "promotions"
    required_permissions = {"GET": "catalog.view", "POST": "marketing.manage"}

    @extend_schema(operation_id="promotions_list", responses=PromotionSerializer(many=True))
    def get(self, request):
        from apps.loyalty.models import PromotionUse
        used = {r["promotion_id"]: r for r in PromotionUse.objects.values("promotion_id").annotate(n=Sum("uses"), s=Sum("discount"))}
        return Response([_out(p, used.get(p.id, {})) for p in Promotion.objects.order_by("-is_active", "-priority", "-id")])

    @extend_schema(request=PromotionSerializer, responses={201: PromotionSerializer})
    def post(self, request):
        s = PromotionSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(_full(_write(request, s)), status=status.HTTP_201_CREATED)


class PromotionView(TenantAPIView):
    required_feature = "promotions"
    required_permissions = {"GET": "catalog.view", "PATCH": "marketing.manage", "DELETE": "marketing.manage"}

    @extend_schema(operation_id="promotions_one", responses=PromotionSerializer)
    def get(self, request, pk):
        return Response(_full(get_object_or_404(Promotion.objects.all(), pk=pk)))

    @extend_schema(request=PromotionSerializer, responses=PromotionSerializer)
    def patch(self, request, pk):
        s = PromotionSerializer(get_object_or_404(Promotion.objects.all(), pk=pk), data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        return Response(_full(_write(request, s)))

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        p = get_object_or_404(Promotion.objects.all(), pk=pk)
        _own_offer(request, p)
        try:
            with transaction.atomic():
                p.delete()
        except (ProtectedError, IntegrityError):
            raise DomainError(code="in_use")       # it was given on an invoice, or has coupons: switch it off
        audit("promotion.deleted", tenant_id=request.tenant_id, actor=request.user, data={"id": pk})
        return Response(status=status.HTTP_204_NO_CONTENT)


class PromotionUsesView(TenantAPIView):
    """Which invoices got the offer, newest first."""
    required_feature = "promotions"
    required_permissions = {"GET": "marketing.manage"}

    @extend_schema(parameters=[OpenApiParameter("page", int)], responses=dict)
    def get(self, request, pk):
        p = get_object_or_404(Promotion.objects.all(), pk=pk)
        qs = p.uses.select_related("invoice", "customer", "credit_note").order_by("-id")
        allowed = request.membership.branch_ids()
        if allowed is not None:
            qs = qs.filter(invoice__branch_id__in=allowed)
        return Response(paged(request, qs, lambda u: {"id": u.id, "invoice": u.invoice.number, "invoice_id": u.invoice_id, "credit_note": u.credit_note.number if u.credit_note_id else "",
                                             "customer": u.customer.full_name if u.customer_id else "", "uses": u.uses, "discount": str(u.discount), "at": u.created_at}))


class CodesIn(serializers.Serializer):
    count = serializers.IntegerField(min_value=1, max_value=1000)
    prefix = serializers.RegexField(r"^[A-Za-z0-9]{0,8}$", required=False, allow_blank=True, default="")
    max_uses = serializers.IntegerField(min_value=1, required=False, allow_null=True, default=1)
    per_customer = serializers.IntegerField(min_value=1, max_value=1000, required=False, allow_null=True)
    valid_from = serializers.DateField()
    valid_to = serializers.DateField()

    def validate(self, d):
        if d["valid_to"] < d["valid_from"]:
            raise serializers.ValidationError({"valid_to": "before valid_from"})
        return d


class PromotionCodesView(TenantAPIView):
    """Many one-time codes for one offer, in one go."""
    required_feature = "promotions"
    required_permissions = {"GET": "marketing.manage", "POST": "marketing.manage"}

    @extend_schema(responses=dict)
    def get(self, request, pk):
        p = get_object_or_404(Promotion.objects.all(), pk=pk)
        return Response([{"id": c.id, "code": c.code, "used_count": c.used_count, "max_uses": c.max_uses, "per_customer": c.per_customer, "valid_from": c.valid_from,
                          "valid_to": c.valid_to, "is_active": c.is_active} for c in p.coupons.order_by("-id")[:2000]])

    @extend_schema(request=CodesIn, responses={201: dict})
    def post(self, request, pk):
        p = get_object_or_404(Promotion.objects.all(), pk=pk)
        _own_offer(request, p)
        s = CodesIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = dict(s.validated_data)
        n, prefix = v.pop("count"), v.pop("prefix").upper()
        codes = set()
        while len(codes) < n:
            codes.add(prefix + "".join(secrets.choice(LETTERS) for _ in range(9)))
        try:
            with transaction.atomic():
                Coupon.objects.bulk_create([Coupon(tenant_id=p.tenant_id, code=c, kind="promo", value=0, promotion=p, **v) for c in sorted(codes)])
                audit("promotion.codes_made", tenant_id=p.tenant_id, actor=request.user, obj=p, data={"count": n})
        except IntegrityError:
            raise DomainError(code="coupon_code_exists")
        return Response({"codes": sorted(codes)}, status=status.HTTP_201_CREATED)


class EarnRuleSerializer(_Target):
    id = serializers.IntegerField(read_only=True)
    multiplier = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100)
    name_ar = serializers.SerializerMethodField()

    def get_name_ar(self, r) -> str:
        return (r.product or r.category or r.brand).name_ar


class EarnRulesView(TenantAPIView):
    """Goods whose points are multiplied. Saved as a whole list."""
    required_feature = "promotions"
    required_permissions = {"GET": "customers.view", "POST": "marketing.manage"}

    def _list(self):
        return EarnRuleSerializer(EarnRule.objects.select_related("product", "category", "brand").order_by("id"), many=True).data

    @extend_schema(operation_id="loyalty_earn_rules", responses=EarnRuleSerializer(many=True))
    def get(self, request):
        return Response(self._list())

    @extend_schema(request=EarnRuleSerializer(many=True), responses=EarnRuleSerializer(many=True))
    def post(self, request):
        if request.membership.branch_ids() is not None:      # the list counts in every branch
            raise DomainError(code="promotion_own_branches")
        s = EarnRuleSerializer(data=request.data, many=True, max_length=500)
        s.is_valid(raise_exception=True)
        keys = [tuple(getattr(r.get(k), "id", None) for k in ("product", "category", "brand")) for r in s.validated_data]
        if len(set(keys)) != len(keys):
            raise DomainError(code="price_list_duplicate")
        with transaction.atomic():
            EarnRule.objects.all().delete()
            EarnRule.objects.bulk_create([EarnRule(tenant_id=request.tenant_id, **r) for r in s.validated_data])
            audit("loyalty.earn_rules_saved", tenant_id=request.tenant_id, actor=request.user, data={"count": len(keys)})
        return Response(self._list())
