from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.services.infra import idempotent
from apps.tenancy.api.base import IsPlatformStaff
from apps.platform.models import Plan, TenantDomain
from apps.platform.services import billing
from apps.tenancy.models import Branch, BusinessType, Tenant
from apps.platform.services.onboarding import BranchSpec, OnboardingSpec, onboard_tenant


class BranchIn(serializers.Serializer):
    name_ar = serializers.CharField(max_length=120)
    name_en = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    code = serializers.SlugField(max_length=20)
    business_type = serializers.ChoiceField(choices=BusinessType.choices, required=False, default="kids")   # ignored when an activity is given
    activity = serializers.SlugField(required=False, allow_blank=True, default="")


class OwnMethodIn(serializers.Serializer):
    name_ar = serializers.CharField(max_length=40)
    name_en = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")
    needs_reference = serializers.BooleanField(default=False)


class TenantIn(serializers.Serializer):
    tenant_name = serializers.CharField(max_length=200)
    owner_email = serializers.EmailField()
    owner_name = serializers.CharField(max_length=150)
    owner_phone = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")
    legal_name_ar = serializers.CharField(max_length=200)
    legal_name_en = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    commercial_registration = serializers.CharField(max_length=50, required=False, allow_blank=True, default="")
    business_type = serializers.ChoiceField(choices=BusinessType.choices, required=False, default="kids")
    activity = serializers.SlugField(required=False, allow_blank=True, default="")
    features = serializers.ListField(child=serializers.SlugField(), required=False, allow_null=True, default=None)
    payment_methods = OwnMethodIn(many=True, required=False, default=list)
    base_currency = serializers.ChoiceField(choices=["KWD", "BHD", "OMR", "JOD"], default="KWD")   # the money engine works in 3 decimals
    fiscal_year_start_month = serializers.IntegerField(min_value=1, max_value=12, default=1)
    branches = BranchIn(many=True, required=False, default=list)
    plan_code = serializers.SlugField(default="basic")
    subdomain = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")
    custom_domain = serializers.CharField(max_length=253, required=False, allow_blank=True, default="")


    def validate(self, v):
        if v["business_type"] == BusinessType.RETAIL and not v["activity"]:
            raise serializers.ValidationError({"activity": "required for retail"})
        return v


class TenantCreateView(APIView):
    permission_classes = [IsPlatformStaff]

    @extend_schema(request=TenantIn, responses={201: inline_serializer("TenantCreated", {"id": serializers.IntegerField(), "slug": serializers.CharField(), "status": serializers.CharField()})})
    @idempotent
    def post(self, request):
        s = TenantIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        tenant = onboard_tenant(OnboardingSpec(**{**v, "branches": [BranchSpec(**b) for b in v["branches"]], "training": True}),
                                actor=request.user)
        return Response({"id": tenant.id, "slug": tenant.slug, "status": tenant.status, "owner_invite": owner_link(tenant, request.user)},
                        status=status.HTTP_201_CREATED)


def owner_link(tenant, actor) -> dict:
    """Invitation for an owner who has no password yet (or a reset link if they have one). Email → platform WhatsApp →
    the link itself for the platform team to hand over; never silently dropped."""
    from apps.audit.services.log import record as audit
    from apps.identity.services import accounts
    from django.db.models import Q

    from apps.identity.services import joining
    from apps.tenancy.models import Membership
    m = (Membership.objects.select_related("user").filter(Q(is_active=True) | Q(join__isnull=False), tenant=tenant, role__key="owner")
         .order_by("-is_active", "id").first())
    if m is None:
        return {"channel": "none"}
    waits = joining.waiting(m)
    purpose = "join" if waits else "reset" if m.user.has_usable_password() else "invite"
    from apps.tenancy.context import tenant_context
    with tenant_context(tenant.id):   # falls back to the salon's own WhatsApp number when it is connected
        out = joining.deliver(m) if waits else accounts.deliver(m.user, purpose, tenant_whatsapp=True)
    audit(f"platform.owner_{purpose}", tenant_id=tenant.id, actor=actor, data={"email": m.user.email, "channel": out["channel"]})
    return {**out, "email": m.user.email, "purpose": purpose}


class OwnerInviteView(APIView):
    """Platform staff: (re)send the owner's set-password link — e.g. a company created without a password."""
    permission_classes = [IsPlatformStaff]

    @extend_schema(request=None, responses=dict)
    def post(self, request, pk):
        from rest_framework.generics import get_object_or_404
        return Response(owner_link(get_object_or_404(Tenant.objects.all(), pk=pk), request.user))


class PlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = Plan
        fields = ["id", "code", "business", "name_ar", "name_en", "monthly_price", "yearly_months", "branch_price", "register_price", "pda_price", "max_branches", "max_staff", "custom_domain",
                  "is_active", "sort", "highlight", "features_ar", "features_en"]


class TenantOut(serializers.ModelSerializer):
    plan = serializers.CharField(source="subscription.plan.code", default=None)
    hosts = serializers.SerializerMethodField()
    owner_phone = serializers.SerializerMethodField()
    branches = serializers.IntegerField(source="branch_count")

    class Meta:
        model = Tenant
        fields = ["id", "name", "slug", "status", "training", "in_review", "self_opened", "default_business_type", "plan", "branches", "hosts", "owner_phone",
                  "created_at"]

    def get_owner_phone(self, obj) -> str:
        m = obj.memberships.filter(role__key="owner").select_related("user").first()
        if m is None:
            return ""
        return m.join.phone if hasattr(m, "join") else m.user.phone

    def get_hosts(self, obj) -> list[str]:
        return [d.host for d in obj.domains.all() if d.is_active]


class TenantsListView(APIView):
    permission_classes = [IsPlatformStaff]

    @extend_schema(responses=TenantOut(many=True))
    def get(self, request):
        from django.db.models import Count
        qs = list(Tenant.objects.select_related("subscription__plan").prefetch_related("domains").order_by("-id"))
        # branch rows are tenant-scoped; count them with the explicit escape hatch
        counts = dict(Branch.unscoped.values_list("tenant_id").annotate(n=Count("id")))
        for t in qs:
            t.branch_count = counts.get(t.id, 0)
        return Response(TenantOut(qs, many=True).data)


class TenantAdminIn(serializers.Serializer):
    status = serializers.ChoiceField(choices=Tenant.Status.choices, required=False)
    owner_phone = serializers.CharField(required=False, allow_blank=True, max_length=20)  # receives login codes on WhatsApp
    plan_code = serializers.SlugField(required=False)
    reason = serializers.CharField(max_length=300)


class TenantAdminView(APIView):
    """Platform staff change a tenant's status or plan. Always audited with a reason."""
    permission_classes = [IsPlatformStaff]

    @extend_schema(request=TenantAdminIn, responses=TenantOut)
    def patch(self, request, pk):
        from django.db import transaction
        from rest_framework.generics import get_object_or_404

        from apps.audit.services.log import record as audit
        from apps.core.errors import DomainError
        tenant = get_object_or_404(Tenant.objects.select_related("subscription__plan"), pk=pk)
        s = TenantAdminIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        with transaction.atomic():
            if "plan_code" in v:
                plan = Plan.objects.filter(code=v["plan_code"], is_active=True).first()
                if plan is None:
                    raise DomainError(code="plan_unknown")
                if plan.id != tenant.subscription.plan_id:
                    billing.change(tenant, user=request.user, reason=v["reason"], plan=plan)
                    tenant.subscription.refresh_from_db()
            if "status" in v:
                tenant.status = v["status"]
                tenant.save(update_fields=["status"])
                if tenant.status == Tenant.Status.ACTIVE:
                    billing.subscribe(tenant)
                    tenant.subscription.refresh_from_db()
            if "owner_phone" in v:
                from apps.identity.models import User
                from apps.identity.services.accounts import owner_phone_for
                owners = User.objects.filter(memberships__tenant=tenant, memberships__role__key="owner", memberships__join__isnull=True)
                from apps.identity.models import Join   # an owner who has not accepted yet: where to send it, not their account
                phone = owner_phone_for(v["owner_phone"], except_user_id=owners.first().id if owners.exists() else None)
                owners.update(phone=phone)
                Join.objects.filter(membership__tenant=tenant, membership__role__key="owner").update(phone=phone)
            audit("platform.tenant.changed", tenant_id=tenant.id, actor=request.user, obj=tenant, reason=v["reason"],
                  data={k: v[k] for k in ("status", "plan_code", "owner_phone") if k in v})
        tenant.branch_count = Branch.unscoped.filter(tenant_id=tenant.id).count()
        return Response(TenantOut(tenant).data)


class PlansView(APIView):
    """Public (pricing page) read; platform staff edit."""
    def get_permissions(self):
        from rest_framework.permissions import AllowAny
        return [AllowAny()] if self.request.method == "GET" else [IsPlatformStaff()]

    @extend_schema(responses=PlanSerializer(many=True))
    def get(self, request):
        return Response(PlanSerializer(Plan.objects.filter(is_active=True).order_by("sort"), many=True).data)

    @extend_schema(request=PlanSerializer, responses={201: PlanSerializer})
    def post(self, request):
        """A new plan starts hidden: it is priced, given its features, and only then shown."""
        from apps.audit.services.log import record as audit
        s = PlanSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        plan = s.save(is_active=False, highlight=False)
        audit("platform.plan.added", actor=request.user, obj=plan, data={"code": plan.code, "price": str(plan.monthly_price)})
        return Response(PlanSerializer(plan).data, status=status.HTTP_201_CREATED)


class PlanDetailView(APIView):
    permission_classes = [IsPlatformStaff]

    @extend_schema(request=PlanSerializer, responses=PlanSerializer)
    def patch(self, request, pk):
        from rest_framework.generics import get_object_or_404

        from apps.audit.services.log import record as audit
        plan = get_object_or_404(Plan.objects.all(), pk=pk)
        s = PlanSerializer(plan, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        if s.validated_data.get("highlight"):
            Plan.objects.filter(business=plan.business).exclude(id=plan.id).update(highlight=False)   # one "most popular" plan for each kind of business
        s.save()
        audit("platform.plan.changed", actor=request.user, obj=plan, data={k: str(v) for k, v in s.validated_data.items()})
        return Response(s.data)


class TenantsView(TenantCreateView, TenantsListView):
    """GET: list tenants · POST: onboard a tenant (platform staff only)."""


class DomainSerializer(serializers.ModelSerializer):
    class Meta:
        model = TenantDomain
        fields = ["id", "host", "kind", "is_active", "created_at", "activated_at"]
        read_only_fields = ["kind", "is_active", "created_at", "activated_at"]
        extra_kwargs = {"host": {"validators": []}}  # uniqueness reported as domain_taken by the view

    def validate_host(self, value):
        import re
        host = value.strip().lower().rstrip(".")
        if not re.fullmatch(r"(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host):
            raise serializers.ValidationError("invalid host")
        return host


class TenantDomainsView(APIView):
    """Platform staff list/add a company's custom domains. Adding does not activate: DNS must point to us first."""
    permission_classes = [IsPlatformStaff]

    @extend_schema(responses=DomainSerializer(many=True))
    def get(self, request, pk):
        return Response(DomainSerializer(TenantDomain.objects.filter(tenant_id=pk).order_by("id"), many=True).data)

    @extend_schema(request=DomainSerializer, responses={201: DomainSerializer})
    def post(self, request, pk):
        from django.conf import settings
        from django.db import IntegrityError
        from rest_framework.generics import get_object_or_404

        from apps.audit.services.log import record as audit
        from apps.core.errors import DomainError
        tenant = get_object_or_404(Tenant.objects.select_related("subscription__plan"), pk=pk)
        s = DomainSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        host = s.validated_data["host"]
        base = settings.TENANT_BASE_DOMAIN
        label = host[: -len(base) - 1] if host.endswith("." + base) else None
        from apps.platform.middleware import forget_host, on_shop_domain
        if host in settings.PLATFORM_HOSTS or host == base or on_shop_domain(host):
            raise DomainError(code="domain_reserved")
        if label is not None:
            # another name on our own base domain (e.g. mykids.<base> next to my-kids.<base>): any plan, active at once
            if "." in label or label in settings.RESERVED_SUBDOMAINS:
                raise DomainError(code="domain_reserved")
            kind, active = TenantDomain.Kind.SUBDOMAIN, True
        else:
            if not tenant.subscription.plan.custom_domain:
                raise DomainError(code="plan_no_custom_domain", details={"plan": tenant.subscription.plan.code})
            kind, active = TenantDomain.Kind.CUSTOM, False
        from django.db import transaction
        from django.utils import timezone
        try:
            with transaction.atomic():
                d = TenantDomain.objects.create(tenant=tenant, host=host, kind=kind, is_active=active,
                                                activated_at=timezone.now() if active else None)
        except IntegrityError:
            raise DomainError(code="domain_taken")
        forget_host(host)   # an unknown host is cached as unknown for a minute
        if active:
            from apps.platform.services import coolify
            coolify.request_sync()
        audit("platform.domain.added", tenant_id=tenant.id, actor=request.user, obj=d, data={"host": host})
        return Response(DomainSerializer(d).data, status=status.HTTP_201_CREATED)


class DomainActivationIn(serializers.Serializer):
    is_active = serializers.BooleanField()
    reason = serializers.CharField(max_length=300)


class DomainDetailView(APIView):
    permission_classes = [IsPlatformStaff]

    @extend_schema(request=DomainActivationIn, responses=DomainSerializer)
    def patch(self, request, pk):
        from django.utils import timezone
        from rest_framework.generics import get_object_or_404

        from apps.audit.services.log import record as audit
        from apps.core.errors import DomainError
        from apps.platform.middleware import forget_host
        d = get_object_or_404(TenantDomain.objects.select_related("tenant__subscription__plan"), pk=pk)
        s = DomainActivationIn(data=request.data)
        s.is_valid(raise_exception=True)
        on = s.validated_data["is_active"]
        if on and d.kind == TenantDomain.Kind.CUSTOM and not d.tenant.subscription.plan.custom_domain:
            raise DomainError(code="plan_no_custom_domain")
        d.is_active = on
        d.activated_at = timezone.now() if on else None
        d.save(update_fields=["is_active", "activated_at"])
        if d.is_active:
            from apps.platform.services import coolify
            coolify.request_sync()
        forget_host(d.host)
        audit("platform.domain.activated" if on else "platform.domain.deactivated", tenant_id=d.tenant_id,
              actor=request.user, obj=d, reason=s.validated_data["reason"], data={"host": d.host})
        return Response(DomainSerializer(d).data)


class SubdomainCheckView(APIView):
    """While creating a company: is <name>.<base> free? Also says whether new names reach Coolify by themselves."""
    permission_classes = [IsPlatformStaff]

    @extend_schema(responses=dict)
    def get(self, request):
        from apps.core.errors import DomainError
        from apps.platform.services import coolify
        from django.conf import settings

        from apps.platform.services.onboarding import check_subdomain
        name = request.query_params.get("name", "")
        try:
            label, code = check_subdomain(name), ""
        except DomainError as e:
            label, code = name.strip().lower(), e.code
        return Response({"available": not code, "code": code, "host": f"{label}.{settings.TENANT_BASE_DOMAIN}",
                         "base": settings.TENANT_BASE_DOMAIN, "auto_coolify": coolify.enabled()})
