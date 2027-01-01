"""Loyalty & Rewards — Phase 2 API: merchant program/membership management, restricted public enrollment,
and the public web-card. Gated by the per-tenant feature flag (LoyaltySettings.rewards_enabled).

Public endpoints never reveal existing customer data and never, by the membership token alone, expose PII:
the web card shows only non-personal card state (balances, program, membership number)."""
from django.db import transaction
from django.db.models import Count, Q
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.errors import DomainError
from apps.core.services.infra import idempotent
from apps.core.throttling import AtomicScopedRateThrottle as ScopedRateThrottle
from apps.customers.models import Customer
from apps.customers.services import crm, otp
from apps.customers.services.phone import normalize_phone
from apps.loyalty.models import LoyaltyLedger, LoyaltyMembership, LoyaltyProgram
from apps.loyalty.services import engine
from apps.tenancy.api.base import TenantAPIView
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Tenant


def _require_flag(request):
    if not engine.rewards_enabled(request.tenant_id):
        raise DomainError(code="loyalty_disabled_tenant", message="Loyalty module not enabled", details={})


# ---------------- merchant ----------------
# whole numbers a program may hold in its rules, and their limits
RULE_LIMITS = {"points_per_kd": (1, 1000), "stamps_target": (2, 50), "reward_points": (1, 1_000_000)}


class ProgramSerializer(serializers.ModelSerializer):
    join_path = serializers.SerializerMethodField(help_text="Page where a customer joins, on the salon's web app")
    members = serializers.SerializerMethodField()

    class Meta:
        model = LoyaltyProgram
        fields = ["id", "kind", "name_ar", "name_en", "slug", "status", "rules", "rule_version", "branding", "is_active", "join_path", "members"]
        read_only_fields = ["status", "rule_version"]
        validators = []

    def get_join_path(self, p) -> str:
        return f"/loyalty/join/{p.tenant.slug}/{p.slug}"

    def get_members(self, p) -> int:
        n = getattr(p, "n_members", None)
        return p.memberships.count() if n is None else n

    def validate_kind(self, v):
        if self.instance and v != self.instance.kind:
            raise serializers.ValidationError("kind cannot change")   # members already hold points or stamps
        return v

    def validate_rules(self, v):
        if not isinstance(v, dict):
            raise serializers.ValidationError("rules must be an object")
        for k, (lo, hi) in RULE_LIMITS.items():
            if k in v and (type(v[k]) is not int or not lo <= v[k] <= hi):
                raise serializers.ValidationError(f"{k} must be {lo}-{hi}")
        if not isinstance(v.get("reward", ""), str) or len(v.get("reward", "")) > 120:
            raise serializers.ValidationError("reward is a text of up to 120 letters")
        return v


class ProgramsView(TenantAPIView):
    required_permissions = {"GET": "loyalty.view", "POST": "loyalty.manage_programs"}

    @extend_schema(responses=ProgramSerializer(many=True))
    def get(self, request):
        _require_flag(request)
        return Response(ProgramSerializer(LoyaltyProgram.objects.select_related("tenant").annotate(n_members=Count("memberships"))
                                          .order_by("-is_active", "name_ar"), many=True).data)

    @extend_schema(request=ProgramSerializer, responses={201: ProgramSerializer})
    def post(self, request):
        _require_flag(request)
        s = ProgramSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        from django.db import IntegrityError, transaction
        try:
            with transaction.atomic():
                p = s.save()
        except IntegrityError:
            raise DomainError(code="loyalty_slug_exists")
        return Response(ProgramSerializer(p).data, status=status.HTTP_201_CREATED)


class ProgramDetailView(TenantAPIView):
    required_permissions = {"PATCH": "loyalty.manage_programs"}

    @extend_schema(request=ProgramSerializer, responses=ProgramSerializer)
    def patch(self, request, pk):
        _require_flag(request)
        p = get_object_or_404(LoyaltyProgram.objects.all(), pk=pk)
        s = ProgramSerializer(p, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        from django.db import IntegrityError
        try:
            with transaction.atomic():
                p = s.save()
                if p.is_active and p.status == LoyaltyProgram.Status.PUBLISHED:
                    engine.check_one_points_system(program=p)
        except IntegrityError:
            raise DomainError(code="loyalty_slug_exists")
        return Response(ProgramSerializer(p).data)


class ProgramPublishView(TenantAPIView):
    required_permissions = {"POST": "loyalty.manage_programs"}

    @extend_schema(request=None, responses=ProgramSerializer)
    def post(self, request, pk):
        _require_flag(request)
        p = get_object_or_404(LoyaltyProgram.objects.all(), pk=pk)
        engine.publish(p, user=request.user)
        return Response(ProgramSerializer(LoyaltyProgram.objects.get(id=p.id)).data)


class EnrollIn(serializers.Serializer):
    program_id = serializers.IntegerField()
    customer_id = serializers.IntegerField(required=False, allow_null=True)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    full_name = serializers.CharField(max_length=120, required=False, allow_blank=True)


class MembershipsView(TenantAPIView):
    """List memberships of a program, or enrol a customer (staff/POS). Reuses an existing customer by phone."""
    required_permissions = {"GET": "loyalty.view", "POST": "loyalty.earn_rewards"}

    @extend_schema(operation_id="loyalty_memberships_list",
                   parameters=[OpenApiParameter("program_id", int, required=True), OpenApiParameter("q", str, description="Name, phone or card number")], responses=dict)
    def get(self, request):
        _require_flag(request)
        try:
            pid = int(request.query_params["program_id"])
        except (KeyError, ValueError):
            raise serializers.ValidationError({"program_id": "required"})
        qs = LoyaltyMembership.objects.filter(program_id=pid).select_related("customer").order_by("-id")
        q = request.query_params.get("q", "").strip()
        if q:
            qs = qs.filter(Q(customer__full_name__icontains=q) | Q(customer__phone__contains=q.lstrip("+0") or q) | Q(number__iexact=q))
        return Response([_membership_out(m) for m in qs[:200]])

    @extend_schema(request=EnrollIn, responses={201: dict})
    @idempotent
    def post(self, request):
        _require_flag(request)
        s = EnrollIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        program = get_object_or_404(LoyaltyProgram.objects.all(), pk=v["program_id"])
        customer = _resolve_customer(v.get("customer_id"), v.get("phone"), v.get("full_name"))
        m, _ = _enroll(program, customer)
        return Response(_membership_out(m), status=status.HTTP_201_CREATED)


class MembershipDetailView(TenantAPIView):
    required_permissions = {"GET": "loyalty.view"}

    @extend_schema(operation_id="loyalty_membership_detail", responses=dict)
    def get(self, request, pk):
        _require_flag(request)
        m = get_object_or_404(LoyaltyMembership.objects.select_related("customer", "program"), pk=pk)
        return Response(_membership_out(m, detail=True))


def _resolve_customer(customer_id, phone, full_name):
    if customer_id:
        return get_object_or_404(Customer.objects.all(), pk=customer_id)
    if not phone:
        raise DomainError(code="customer_phone_required")
    ph = normalize_phone(phone)
    c = Customer.objects.filter(phone=ph).first()
    if c is None:
        c = Customer.objects.create(full_name=(full_name or "").strip() or ph, phone=ph)
    return c.current


def _enroll(program, customer):
    """Create the membership if the customer is not already enrolled in this program (dup-safe)."""
    from django.db import IntegrityError, transaction
    try:
        with transaction.atomic():
            m = LoyaltyMembership.objects.create(program=program, customer=customer)
            return m, True
    except IntegrityError:
        return LoyaltyMembership.objects.get(program=program, customer=customer), False


def _membership_out(m, detail=False):
    out = {"id": m.id, "number": m.number, "token": m.token, "status": m.status, "program_id": m.program_id,
           "points_balance": m.points_balance, "reserved_points": m.reserved_points, "stamps_balance": m.stamps_balance,
           "tier": m.tier, "customer": {"id": m.customer_id, "name": m.customer.full_name, "phone": m.customer.phone}}
    if detail:
        out["ledger"] = [{"type": e.entry_type, "points": e.points_delta, "stamps": e.stamps_delta,
                          "points_after": e.points_after, "reason": e.reason, "at": e.created_at}
                         for e in m.ledger.order_by("-id")[:50]]
    return out


# ---------------- public (unauthenticated, restricted schema) ----------------
class PublicView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "public"


def _resolve_public_program(request, merchant_slug, program_slug):
    """Tenant by slug (or the company host it was reached on), then the published program. Suspended salons
    and unknown/unpublished programs 404 with no hint. Returns (tenant, program)."""
    from django.http import Http404
    tenant = Tenant.objects.exclude(status=Tenant.Status.SUSPENDED).filter(slug=merchant_slug, in_review=False).first()
    if tenant is None:
        raise Http404
    if getattr(request, "domain_tenant_id", None) and request.domain_tenant_id != tenant.id:
        raise Http404  # a company host can only serve its own salon
    with tenant_context(tenant.id):
        program = LoyaltyProgram.objects.filter(slug=program_slug, status=LoyaltyProgram.Status.PUBLISHED,
                                                is_active=True).first()
    if program is None or not engine.rewards_enabled(tenant.id):
        raise Http404
    return tenant, program


class PublicProgramView(PublicView):
    """Restricted public preview of a program for the enrollment page — merchant + program branding only."""
    @extend_schema(responses=dict)
    def get(self, request, merchant_slug, program_slug):
        tenant, program = _resolve_public_program(request, merchant_slug, program_slug)
        return Response({"merchant": tenant.name, "retail": tenant.default_business_type == "retail", "merchant_slug": tenant.slug, "program_slug": program.slug,
                         "kind": program.kind, "name_ar": program.name_ar, "name_en": program.name_en,
                         "branding": program.branding, "rules_public": _public_rules(program)})


def _public_rules(program):
    r = program.rules or {}
    keys = {LoyaltyProgram.Kind.POINTS: ("points_per_kd", "reward_points", "reward"),
            LoyaltyProgram.Kind.STAMP: ("stamps_target", "reward")}.get(program.kind, ())
    return {k: r.get(k) for k in keys}


class PublicCodeIn(serializers.Serializer):
    phone = serializers.CharField(max_length=20)
    lang = serializers.ChoiceField(choices=["ar", "en"], default="ar")

    def validate_phone(self, v):
        try:
            return normalize_phone(v)
        except DomainError:
            raise serializers.ValidationError("phone_invalid")


class PublicCodeView(PublicView):
    """Send a WhatsApp code to the phone that wants to join. The answer is the same whoever owns the number."""
    @extend_schema(request=PublicCodeIn, responses=dict)
    def post(self, request, merchant_slug, program_slug):
        tenant, _program = _resolve_public_program(request, merchant_slug, program_slug)
        s = PublicCodeIn(data=request.data)
        s.is_valid(raise_exception=True)
        with tenant_context(tenant.id):
            return Response(otp.request_code(tenant, s.validated_data["phone"], lang=s.validated_data["lang"],
                                             ip=request.META.get("REMOTE_ADDR")))


class PublicJoinIn(serializers.Serializer):
    full_name = serializers.CharField(max_length=120)
    phone = serializers.CharField(max_length=20)
    email = serializers.EmailField(required=False, allow_blank=True)
    code = serializers.CharField(max_length=8)
    accept_terms = serializers.BooleanField()
    marketing_opt_in = serializers.BooleanField(required=False, default=False)

    def validate_phone(self, v):
        try:
            return normalize_phone(v)
        except Exception:
            raise serializers.ValidationError("phone_invalid")

    def validate_accept_terms(self, v):
        if not v:
            raise serializers.ValidationError("terms_required")
        return v


class PublicJoinView(PublicView):
    """Public self-enrollment, after the code sent to that phone (PublicCodeView): the card opens for the owner of
    the number only. Reuses an existing customer or card; returns the card token and number, never customer data."""
    @extend_schema(request=PublicJoinIn, responses={201: dict})
    def post(self, request, merchant_slug, program_slug):
        tenant, program = _resolve_public_program(request, merchant_slug, program_slug)
        s = PublicJoinIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        with tenant_context(tenant.id):
            otp.check_code(v["phone"], v["code"])
            c = Customer.objects.filter(phone=v["phone"]).first()
            c = c and c.current          # the phone of a duplicate opens the account it was joined to
            if c is not None and v.get("marketing_opt_in") and not c.marketing_opt_in:
                c.marketing_opt_in = True
                c.save(update_fields=["marketing_opt_in"])
                crm.consent(c, "marketing", True, "customer")
            if c is None:
                c = Customer.objects.create(full_name=v["full_name"].strip(), phone=v["phone"],
                                            email=v.get("email", ""), marketing_opt_in=bool(v.get("marketing_opt_in")))
                if c.marketing_opt_in:
                    crm.consent(c, "marketing", True, "customer")
            m, _created = _enroll(program, c.current)
            return Response({"token": m.token, "number": m.number, "program": program.name_ar,
                             "merchant": tenant.name}, status=status.HTTP_201_CREATED)


class PublicCardView(PublicView):
    """Public web card by opaque token. Shows card STATE only (balances, program, number) — no personal data,
    so the token alone is not a key to the customer's identity (spec §10/§11)."""
    @extend_schema(responses=dict)
    def get(self, request, token):
        from django.http import Http404
        m = LoyaltyMembership.unscoped.select_related("program", "tenant").filter(token=token).first()
        if m is None or not engine.rewards_enabled(m.tenant_id):
            raise Http404
        with tenant_context(m.tenant_id):
            recent = [{"type": e.entry_type, "points": e.points_delta, "stamps": e.stamps_delta, "at": e.created_at}
                      for e in m.ledger.filter(entry_type__in=["earn", "redeem", "welcome_bonus", "birthday_bonus"]).order_by("-id")[:10]]
        return Response({"merchant": m.tenant.name, "retail": m.tenant.default_business_type == "retail", "program": m.program.name_ar, "name_en": m.program.name_en,
                         "rules_public": _public_rules(m.program), "kind": m.program.kind, "branding": m.program.branding,
                         "number": m.number, "status": m.status, "points_balance": m.points_balance,
                         "stamps_balance": m.stamps_balance, "tier": m.tier, "recent": recent})


# ---------------- staff scanner (Phase 3) ----------------
def _find_membership(request, *, token="", number="", phone="", membership_id=None):
    """Resolve a membership within the caller's tenant by id, QR token, number or customer phone. 404 (not a
    leak) when nothing matches — a scan never confirms whether a phone/number belongs to this salon."""
    qs = LoyaltyMembership.objects.select_related("customer", "program")
    if membership_id:
        return get_object_or_404(qs, pk=membership_id)
    if token:
        return get_object_or_404(qs, token=token)
    if number:
        return get_object_or_404(qs, number=number)
    if phone:
        try:
            ph = normalize_phone(phone)
        except Exception:
            raise DomainError(code="customer_phone_required")
        return get_object_or_404(qs, customer__phone=ph)
    raise DomainError(code="loyalty_scan_empty")


class ScanIn(serializers.Serializer):
    token = serializers.CharField(max_length=64, required=False, allow_blank=True)
    number = serializers.CharField(max_length=24, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)


class ScanView(TenantAPIView):
    """Identify a membership for the POS/staff scanner. Read-only: scanning never earns or redeems (spec §11)."""
    required_permissions = {"POST": "loyalty.view"}

    @extend_schema(request=ScanIn, responses=dict)
    def post(self, request):
        _require_flag(request)
        s = ScanIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        m = _find_membership(request, token=v.get("token", ""), number=v.get("number", ""), phone=v.get("phone", ""))
        return Response(_membership_out(m, detail=True))


class ManualEarnIn(serializers.Serializer):
    membership_id = serializers.IntegerField()
    points = serializers.IntegerField(required=False, default=0, min_value=0)
    stamps = serializers.IntegerField(required=False, default=0, min_value=0)
    reason = serializers.CharField(max_length=200, required=False, allow_blank=True)
    reference = serializers.CharField(max_length=60, required=False, allow_blank=True)


class ManualEarnView(TenantAPIView):
    """Authorised manual award (staff scanner). Audited; idempotent by `reference` so a double-tap cannot
    double-award."""
    required_permissions = {"POST": "loyalty.earn_rewards"}

    @extend_schema(request=ManualEarnIn, responses=dict)
    @idempotent
    def post(self, request):
        _require_flag(request)
        s = ManualEarnIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        if v["points"] <= 0 and v["stamps"] <= 0:
            raise DomainError(code="loyalty_earn_empty")
        m = _find_membership(request, membership_id=v["membership_id"])
        key = f"manual-earn:{v['reference'].strip()}" if v.get("reference", "").strip() else ""
        entry = engine.earn(m, points=v["points"], stamps=v["stamps"], employee=request.user,
                            reason=v.get("reason", "manual"), idempotency_key=key)
        _audit_manual(request, "loyalty.manual_earn", m, entry, v)
        return Response(_membership_out(LoyaltyMembership.objects.get(id=m.id)))


class ManualRedeemIn(serializers.Serializer):
    membership_id = serializers.IntegerField()
    points = serializers.IntegerField(required=False, default=0, min_value=0)
    stamps = serializers.IntegerField(required=False, default=0, min_value=0)
    reason = serializers.CharField(max_length=200, required=False, allow_blank=True)
    reference = serializers.CharField(max_length=60, required=False, allow_blank=True)


class ManualRedeemView(TenantAPIView):
    """Authorised manual redemption. Fails closed on insufficient balance; audited; idempotent by `reference`."""
    required_permissions = {"POST": "loyalty.redeem_rewards"}

    @extend_schema(request=ManualRedeemIn, responses=dict)
    @idempotent
    def post(self, request):
        _require_flag(request)
        s = ManualRedeemIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        m = _find_membership(request, membership_id=v["membership_id"])
        key = f"manual-redeem:{v['reference'].strip()}" if v.get("reference", "").strip() else ""
        entry = engine.redeem(m, points=v["points"], stamps=v["stamps"], employee=request.user,
                              reason=v.get("reason", "manual"), idempotency_key=key)
        _audit_manual(request, "loyalty.manual_redeem", m, entry, v)
        return Response(_membership_out(LoyaltyMembership.objects.get(id=m.id)))


class ManualAdjustIn(serializers.Serializer):
    membership_id = serializers.IntegerField()
    points_delta = serializers.IntegerField(required=False, default=0)
    stamps_delta = serializers.IntegerField(required=False, default=0)
    reason = serializers.CharField(max_length=200)
    reference = serializers.CharField(max_length=60, required=False, allow_blank=True)


class ManualAdjustView(TenantAPIView):
    """Elevated manual correction (signed delta). Needs loyalty.adjust_balance; reason mandatory; audited."""
    required_permissions = {"POST": "loyalty.adjust_balance"}

    @extend_schema(request=ManualAdjustIn, responses=dict)
    @idempotent
    def post(self, request):
        _require_flag(request)
        s = ManualAdjustIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        if not v["reason"].strip():
            raise DomainError(code="reason_required")
        m = _find_membership(request, membership_id=v["membership_id"])
        key = f"manual-adjust:{v['reference'].strip()}" if v.get("reference", "").strip() else ""
        entry = engine.adjust(m, points_delta=v["points_delta"], stamps_delta=v["stamps_delta"],
                              employee=request.user, reason=v["reason"].strip(), idempotency_key=key)
        _audit_manual(request, "loyalty.manual_adjust", m, entry, v)
        return Response(_membership_out(LoyaltyMembership.objects.get(id=m.id)))


def _audit_manual(request, action, membership, entry, payload):
    from apps.audit.services.log import record as audit
    audit(action, tenant_id=request.tenant_id, actor=request.user, obj=membership,
          data={"membership": membership.number, "program_id": membership.program_id,
                "points": entry.points_delta if entry else 0, "stamps": entry.stamps_delta if entry else 0,
                "reason": payload.get("reason", "")})
