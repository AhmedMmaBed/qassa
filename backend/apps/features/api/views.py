"""Company side: what this company can use, and its own switches. Platform side: industries, activities, features,
plan contents, per-company grants, limits and usage."""
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.core.services.infra import idempotent
from apps.features.models import (LIMITS, POS_MODES, SITES, Activity, BranchFeature, BranchProfile, CashRule, Feature, FeatureGrant, GoodsRule, Industry, PlanFeature, PlanLimit,
                                  TenantFeature, TenantLimit)
from apps.features.services import cash, manage, usage
from apps.features.services.resolve import anywhere, resolve
from apps.platform.models import Plan
from apps.tenancy.api.base import IsPlatformStaff, TenantAPIView, branch_for
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Tenant


def _activity(a):
    return {"code": a.code, "name_ar": a.name_ar, "name_en": a.name_en} if a else None


def _states(tenant_id, branch_id=None):
    res = resolve(tenant_id, branch_id)
    return res, [{"code": f.code, "name_ar": f.name_ar, "name_en": f.name_en, "group": f.group, "requires": f.requires, "baseline": f.baseline,
                  "regulated": f.regulated, "usable": f.code in res.usable, "entitled": f.code in res.entitled, "reason": res.why.get(f.code, "")}
                 for f in Feature.objects.all()]


# ---------- company ----------
class FeaturesView(TenantAPIView):
    """What the screens may show. With branch_id: at that branch; without: anywhere in the company."""

    @extend_schema(parameters=[OpenApiParameter("branch_id", int)], responses=dict)
    def get(self, request):
        branch_id = request.query_params.get("branch_id")
        if branch_id:
            branch = branch_for(request, branch_id)
            res = resolve(request.tenant_id, branch.id)
            usable, more = res.usable, {"cash_rules": cash.describe(branch)}
        else:
            res, usable, more = resolve(request.tenant_id), anywhere(request.tenant_id), {}
        return Response({"activity": _activity(res.activity), "pos_mode": res.pos_mode, "features": sorted(usable), **more})


class WorkspacesView(TenantAPIView):
    """The groups of screens the management app offers this person, at this branch."""

    @extend_schema(parameters=[OpenApiParameter("branch_id", int)], responses=dict)
    def get(self, request):
        from apps.features.workspaces import offered
        from apps.staff.api.mine import person_of
        branch_id = request.query_params.get("branch_id")
        company = anywhere(request.tenant_id)
        here = resolve(request.tenant_id, branch_for(request, branch_id).id).usable if branch_id else company
        return Response({"workspaces": offered(request.membership.permissions(), company=company, branch=here, linked=person_of(request.user) is not None)})


class FeatureSettingIn(serializers.Serializer):
    feature = serializers.SlugField()
    enabled = serializers.BooleanField(allow_null=True)      # null = the activity's default


class FeatureSettingsView(TenantAPIView):
    """The owner switches the features the company already pays for on or off."""
    required_permissions = {"GET": "org.manage", "PATCH": "org.manage"}

    @extend_schema(responses=dict)
    def get(self, request):
        res, rows = _states(request.tenant_id)
        return Response({"activity": _activity(res.activity), "pos_mode": res.pos_mode, "features": [r for r in rows if r["entitled"]],
                         "usage": usage.usage(request.tenant_id)})

    @extend_schema(request=FeatureSettingIn, responses=dict)
    def patch(self, request):
        s = FeatureSettingIn(data=request.data)
        s.is_valid(raise_exception=True)
        code, on = s.validated_data["feature"], s.validated_data["enabled"]
        if code not in resolve(request.tenant_id).entitled:
            raise DomainError(code="feature_not_available", details={"features": {code: "not_in_plan"}})
        manage.set_tenant_feature(request.membership.tenant, code, actor=request.user, enabled=on)
        return self.get(request)


class BranchFeaturesIn(serializers.Serializer):
    activity = serializers.SlugField(required=False, allow_blank=True)
    pos_mode = serializers.ChoiceField(choices=[("", ""), *POS_MODES], required=False, allow_blank=True)
    features = serializers.DictField(child=serializers.BooleanField(allow_null=True), required=False)
    site = serializers.ChoiceField(choices=[("", ""), *SITES], required=False, allow_blank=True)


class BranchFeaturesView(TenantAPIView):
    required_permissions = {"GET": "org.view", "PATCH": "org.manage"}

    def _out(self, request, branch):
        res, rows = _states(request.tenant_id, branch.id)
        own = dict(BranchFeature.objects.filter(branch=branch).values_list("feature__code", "enabled"))
        site = BranchProfile.objects.filter(branch=branch).values_list("site", flat=True).first() or ""
        return Response({"activity": _activity(res.activity), "pos_mode": res.pos_mode, "site": site, "cash_rules": cash.describe(branch),
                         "features": [{**r, "own": own.get(r["code"])} for r in rows if r["entitled"]]})

    @extend_schema(responses=dict)
    def get(self, request, pk):
        return self._out(request, branch_for(request, pk))

    @extend_schema(request=BranchFeaturesIn, responses=dict)
    def patch(self, request, pk):
        branch = branch_for(request, pk)
        s = BranchFeaturesIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        manage.set_branch(branch, actor=request.user, activity_code=v.get("activity"), pos_mode=v.get("pos_mode"), features=v.get("features"),
                          site=v.get("site"))
        return self._out(request, branch)


# ---------- platform ----------
class IndustrySerializer(serializers.ModelSerializer):
    class Meta:
        model = Industry
        fields = ["id", "code", "name_ar", "name_en", "is_active", "sort"]


class ActivitySerializer(serializers.ModelSerializer):
    industry = serializers.SlugRelatedField(slug_field="code", queryset=Industry.objects.all())
    pos_mode = serializers.ChoiceField(choices=POS_MODES)
    business_type = serializers.ChoiceField(choices=["kids", "men", "women", "retail"], default="retail")
    features = serializers.ListField(child=serializers.SlugField(), required=False)
    categories = serializers.ListField(child=serializers.ListField(child=serializers.CharField(max_length=80), min_length=2, max_length=2), required=False)
    units = serializers.ListField(child=serializers.CharField(max_length=10), required=False)

    class Meta:
        model = Activity
        fields = ["id", "industry", "code", "name_ar", "name_en", "business_type", "pos_mode", "features", "categories", "units", "regulated",
                  "is_active", "sort"]

    def validate_features(self, codes):
        manage.check_dependencies(set(codes))
        return codes


class FeatureSerializer(serializers.ModelSerializer):
    requires = serializers.ListField(child=serializers.SlugField(), required=False)

    class Meta:
        model = Feature
        fields = ["id", "code", "name_ar", "name_en", "group", "requires", "baseline", "regulated", "is_active", "sort"]
        read_only_fields = ["code", "baseline", "regulated", "group"]   # decided in code: the server checks these

    def validate_requires(self, codes):
        manage.check_no_cycle(self.instance.code, codes)
        return codes


class _PlatformList(APIView):
    permission_classes = [IsPlatformStaff]
    serializer_class = None

    def get(self, request):
        return Response(self.serializer_class(self.serializer_class.Meta.model.objects.all(), many=True).data)

    def post(self, request):
        s = self.serializer_class(data=request.data)
        s.is_valid(raise_exception=True)
        obj = s.save()
        audit(f"platform.{obj._meta.model_name}.added", actor=request.user, obj=obj, data={"code": getattr(obj, "code", str(obj.pk))})
        return Response(self.serializer_class(obj).data, status=status.HTTP_201_CREATED)


class _PlatformDetail(APIView):
    permission_classes = [IsPlatformStaff]
    serializer_class = None

    def patch(self, request, pk):
        obj = get_object_or_404(self.serializer_class.Meta.model.objects.all(), pk=pk)
        s = self.serializer_class(obj, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        audit(f"platform.{obj._meta.model_name}.changed", actor=request.user, obj=obj, data=dict(request.data))
        return Response(s.data)


@extend_schema(request=IndustrySerializer, responses=IndustrySerializer)
class IndustriesView(_PlatformList):
    serializer_class = IndustrySerializer


@extend_schema(request=IndustrySerializer, responses=IndustrySerializer)
class IndustryDetailView(_PlatformDetail):
    serializer_class = IndustrySerializer


@extend_schema(request=ActivitySerializer, responses=ActivitySerializer)
class ActivitiesView(_PlatformList):
    serializer_class = ActivitySerializer


@extend_schema(request=ActivitySerializer, responses=ActivitySerializer)
class ActivityDetailView(_PlatformDetail):
    serializer_class = ActivitySerializer


class CashRuleSerializer(serializers.ModelSerializer):
    activity = serializers.SlugRelatedField(slug_field="code", queryset=Activity.objects.all(), required=False, allow_null=True)
    amount = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0, required=False)
    name_ar = serializers.CharField(source="activity.name_ar", read_only=True, default="")
    name_en = serializers.CharField(source="activity.name_en", read_only=True, default="")

    class Meta:
        model = CashRule
        fields = ["id", "activity", "name_ar", "name_en", "site", "mode", "amount", "buying", "starts_on", "is_active", "note"]
        validators = []

    def validate(self, attrs):
        v = lambda k, d=None: attrs.get(k, getattr(self.instance, k, d))   # noqa: E731
        if bool(v("activity")) == bool(v("site", "")):
            raise DomainError(code="cash_rule_target")
        if v("mode") in ("whole", "part") and not v("amount", 0):
            raise DomainError(code="amount_invalid")
        same = CashRule.objects.filter(activity=v("activity"), site=v("site", ""), starts_on=v("starts_on"))
        if same.exclude(pk=getattr(self.instance, "pk", None)).exists():
            raise DomainError(code="cash_rule_exists")
        return attrs


@extend_schema(request=CashRuleSerializer, responses=CashRuleSerializer(many=True))
class CashRulesView(_PlatformList):
    serializer_class = CashRuleSerializer


@extend_schema(request=CashRuleSerializer, responses=CashRuleSerializer)
class CashRuleDetailView(_PlatformDetail):
    serializer_class = CashRuleSerializer


class GoodsRuleSerializer(serializers.ModelSerializer):
    only_sites = serializers.ListField(child=serializers.ChoiceField(choices=SITES), required=False)
    not_sites = serializers.ListField(child=serializers.ChoiceField(choices=SITES), required=False)
    not_activities = serializers.ListField(child=serializers.SlugField(), required=False)
    min_age = serializers.IntegerField(min_value=0, max_value=99, required=False)

    class Meta:
        model = GoodsRule
        fields = ["id", "goods", "min_age", "only_sites", "not_sites", "not_activities", "no_offers", "starts_on", "is_active", "note"]
        validators = []

    def validate_not_activities(self, v):
        if Activity.objects.filter(code__in=v).count() != len(set(v)):
            raise serializers.ValidationError("unknown activity")
        return v

    def validate(self, attrs):
        v = lambda k: attrs.get(k, getattr(self.instance, k, None))   # noqa: E731
        if GoodsRule.objects.filter(goods=v("goods"), starts_on=v("starts_on")).exclude(pk=getattr(self.instance, "pk", None)).exists():
            raise DomainError(code="cash_rule_exists")
        return attrs


@extend_schema(request=GoodsRuleSerializer, responses=GoodsRuleSerializer(many=True))
class GoodsRulesView(_PlatformList):
    serializer_class = GoodsRuleSerializer


@extend_schema(request=GoodsRuleSerializer, responses=GoodsRuleSerializer)
class GoodsRuleDetailView(_PlatformDetail):
    serializer_class = GoodsRuleSerializer


@extend_schema(responses=FeatureSerializer(many=True))
class PlatformFeaturesView(_PlatformList):
    serializer_class = FeatureSerializer
    http_method_names = ["get", "options"]    # a feature exists in code first; the console configures it


@extend_schema(request=FeatureSerializer, responses=FeatureSerializer)
class PlatformFeatureDetailView(_PlatformDetail):
    serializer_class = FeatureSerializer


class LimitsField(serializers.DictField):
    child = serializers.IntegerField(min_value=0, allow_null=True)


class PlanFeaturesIn(serializers.Serializer):
    features = serializers.ListField(child=serializers.SlugField(), required=False)
    limits = LimitsField(required=False)


class PlanFeaturesView(APIView):
    permission_classes = [IsPlatformStaff]

    @extend_schema(responses=dict)
    def get(self, request, pk):
        plan = get_object_or_404(Plan.objects.all(), pk=pk)
        return Response({"plan": plan.code, "features": sorted(PlanFeature.objects.filter(plan=plan).values_list("feature__code", flat=True)),
                         "limits": {k: None for k in LIMITS} | dict(PlanLimit.objects.filter(plan=plan).values_list("key", "value"))})

    @extend_schema(request=PlanFeaturesIn, responses=dict)
    def put(self, request, pk):
        plan = get_object_or_404(Plan.objects.all(), pk=pk)
        s = PlanFeaturesIn(data=request.data)
        s.is_valid(raise_exception=True)
        manage.set_plan(plan, codes=s.validated_data.get("features"), limits=s.validated_data.get("limits"), actor=request.user)
        return self.get(request, pk)


class TenantFeatureIn(serializers.Serializer):
    activity = serializers.SlugField(required=False)
    pos_mode = serializers.ChoiceField(choices=[("", ""), *POS_MODES], required=False, allow_blank=True)
    feature = serializers.SlugField(required=False)
    enabled = serializers.BooleanField(required=False, allow_null=True)
    blocked = serializers.BooleanField(required=False)
    approved = serializers.BooleanField(required=False)      # regulated features: a person checked the licence
    limits = LimitsField(required=False)
    coop_branch = serializers.IntegerField(required=False)   # the platform saw the licence of a co-operative or parallel market
    coop = serializers.BooleanField(required=False, default=True)
    reason = serializers.CharField(max_length=300)


class TenantFeaturesView(APIView):
    permission_classes = [IsPlatformStaff]

    @extend_schema(responses=dict)
    def get(self, request, pk):
        tenant = get_object_or_404(Tenant.objects.all(), pk=pk)
        res, rows = _states(tenant.id)
        settings = {s.feature.code: s for s in TenantFeature.objects.select_related("feature").filter(tenant=tenant)}
        for r in rows:
            s = settings.get(r["code"])
            r.update(enabled=s.enabled if s else None, blocked=bool(s and s.blocked), approved=bool(s and s.approved))
        grants = [{"feature": g.feature.code, "source": g.source, "monthly_price": str(g.monthly_price), "starts_at": g.starts_at,
                   "expires_at": g.expires_at, "ended_at": g.ended_at, "note": g.note}
                  for g in FeatureGrant.objects.select_related("feature").filter(tenant=tenant).order_by("-id")]
        with tenant_context(tenant.id):
            sites = dict(BranchProfile.objects.values_list("branch_id", "site"))
            branches = [{"id": b.id, "name_ar": b.name_ar, "name_en": b.name_en, "coop": sites.get(b.id) == "coop"} for b in Branch.objects.order_by("id")]
        return Response({"activity": _activity(res.activity), "pos_mode": res.pos_mode, "features": rows, "grants": grants, "branches": branches,
                         "limits": {k: None for k in LIMITS} | dict(TenantLimit.objects.filter(tenant=tenant).values_list("key", "value")),
                         "usage": usage.usage(tenant.id)})

    @extend_schema(request=TenantFeatureIn, responses=dict)
    def patch(self, request, pk):
        from django.db import transaction
        tenant = get_object_or_404(Tenant.objects.all(), pk=pk)
        s = TenantFeatureIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        with transaction.atomic():
            if v.get("activity"):
                manage.set_activity(tenant, v["activity"], pos_mode=v.get("pos_mode", ""), actor=request.user)
            if v.get("feature"):
                values = {k: v[k] for k in ("enabled", "blocked", "approved") if k in v}
                if values:
                    manage.set_tenant_feature(tenant, v["feature"], actor=request.user, reason=v["reason"], **values)
            if "coop_branch" in v:
                with tenant_context(tenant.id):
                    branch = get_object_or_404(Branch.objects.all(), pk=v["coop_branch"])
                    manage.set_branch(branch, actor=request.user, site="coop" if v["coop"] else "", platform=True)
            if "limits" in v:
                manage.set_tenant_limits(tenant, v["limits"], actor=request.user)
        return self.get(request, pk)


class GrantIn(serializers.Serializer):
    feature = serializers.SlugField()
    source = serializers.ChoiceField(choices=FeatureGrant.Source.choices)
    expires_at = serializers.DateTimeField(required=False, allow_null=True)
    monthly_price = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0, default=0)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class GrantEndIn(serializers.Serializer):
    feature = serializers.SlugField()
    reason = serializers.CharField(max_length=300)


class TenantGrantsView(APIView):
    permission_classes = [IsPlatformStaff]

    @extend_schema(request=GrantIn, responses={201: dict})
    @idempotent
    def post(self, request, pk):
        tenant = get_object_or_404(Tenant.objects.all(), pk=pk)
        s = GrantIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = dict(s.validated_data)
        g = manage.grant(tenant, v.pop("feature"), actor=request.user, **v)
        return Response({"id": g.id}, status=status.HTTP_201_CREATED)

    @extend_schema(request=GrantEndIn, responses={204: None})
    def patch(self, request, pk):
        tenant = get_object_or_404(Tenant.objects.all(), pk=pk)
        s = GrantEndIn(data=request.data)
        s.is_valid(raise_exception=True)
        manage.end_grant(tenant, s.validated_data["feature"], reason=s.validated_data["reason"], actor=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)
