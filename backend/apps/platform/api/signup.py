"""Opening a company on the public site. Public because the visitor has no account yet: limits go by the visitor's own address, what is
sent is counted in services/signup.py, and a sign-up is found only by the secret its browser holds."""
from django.conf import settings
from django.http import Http404
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import turnstile
from apps.core.errors import DomainError
from apps.core.throttling import AtomicScopedRateThrottle
from apps.core.visitor import VisitorRateThrottle, visitor_ip
from apps.platform.models import PlatformSettings
from apps.platform.services import signup
from apps.tenancy.api.base import IsPlatformStaff


class StartIn(serializers.Serializer):
    full_name = serializers.CharField(max_length=120)
    business_name = serializers.CharField(max_length=120)
    phone = serializers.CharField(max_length=20)
    activity = serializers.SlugField(max_length=40)
    email = serializers.EmailField(required=False, allow_blank=True, default="")
    wanted_name = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")
    branch_name = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    tools_off = serializers.ListField(child=serializers.ChoiceField(choices=list(signup.TOOLS)), required=False, default=list, max_length=len(signup.TOOLS))
    language = serializers.ChoiceField(choices=["ar", "en"], default="ar")
    accept_terms = serializers.BooleanField()
    website = serializers.CharField(required=False, allow_blank=True, default="", max_length=300)   # people never see it, so only programs fill it in

    check = serializers.CharField(required=False, allow_blank=True, default="", max_length=turnstile.MAX_TOKEN)      # Cloudflare's answer about this visitor

    def validate_accept_terms(self, v):
        if not v:
            raise serializers.ValidationError("required")
        return v


class TokenIn(serializers.Serializer):
    token = serializers.CharField(max_length=100)


class CodeIn(TokenIn):
    code = serializers.RegexField(r"^[0-9]{6}$")


class FinishIn(TokenIn):
    password = serializers.CharField(max_length=128, trim_whitespace=False)


Sent = inline_serializer("SignUpSent", {"token": serializers.CharField(required=False), "resend_after": serializers.IntegerField(), "expires_in": serializers.IntegerField()})


class SignUpView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [VisitorRateThrottle]
    throttle_scope = "signup_step"

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.domain_tenant_id:      # on our own address only, never on a company's
            raise Http404

    def read(self, serializer):
        s = serializer(data=self.request.data)
        s.is_valid(raise_exception=True)
        return s.validated_data


class SignUpInfoView(SignUpView):
    throttle_scope = "public"

    @extend_schema(responses=inline_serializer("SignUpInfo", {"open": serializers.BooleanField(), "trial_days": serializers.IntegerField(), "check": serializers.CharField(),
                                                              "activities": serializers.ListField(child=serializers.DictField())}))
    def get(self, request):
        s = PlatformSettings.get()
        if not signup.is_open(s):
            return Response({"open": False, "trial_days": s.trial_days or 30, "check": "", "activities": []})
        acts = signup.activities()
        tools = signup.tools_for(acts)
        return Response({"open": True, "trial_days": s.trial_days or 30, "check": settings.QASSA["TURNSTILE_SITE_KEY"] if turnstile.ready() else "", "activities": [
            {"code": a.code, "name_ar": a.name_ar, "name_en": a.name_en, "group_ar": a.industry.name_ar, "group_en": a.industry.name_en,
             "group": a.industry.code, "business_type": a.business_type, "tools": tools[a.code]}
            for a in acts]})


class SignUpStartView(SignUpView):
    throttle_scope = "signup"

    @extend_schema(request=StartIn, responses={201: Sent})
    def post(self, request):
        v = dict(self.read(StartIn))
        v.pop("accept_terms")
        if v.pop("website"):
            return Response(signup.pretend(), status=status.HTTP_201_CREATED)
        return Response(signup.start(**v, ip=visitor_ip(request)), status=status.HTTP_201_CREATED)


class SignUpResendView(SignUpView):
    @extend_schema(request=TokenIn, responses=Sent)
    def post(self, request):
        return Response(signup.resend(self.read(TokenIn)["token"]))


class SignUpVerifyView(SignUpView):
    @extend_schema(request=CodeIn, responses=inline_serializer("SignUpProven", {"proven": serializers.BooleanField(), "has_account": serializers.BooleanField()}))
    def post(self, request):
        v = self.read(CodeIn)
        return Response(signup.verify(v["token"], v["code"]))


class SignUpFinishView(SignUpView):
    @extend_schema(request=FinishIn, responses=inline_serializer("SignUpDone", {"ok": serializers.BooleanField()}))
    def post(self, request):
        v = self.read(FinishIn)
        return Response(signup.finish(v["token"], v["password"]))


class SignUpApproveIn(serializers.Serializer):
    address = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")   # blank keeps the temporary one


class SignUpApproveView(APIView):
    """Our team looked at a company opened on the site."""
    permission_classes = [IsPlatformStaff]

    @extend_schema(request=SignUpApproveIn, responses=inline_serializer("SignUpApproved", {"id": serializers.IntegerField(), "slug": serializers.CharField(), "in_review": serializers.BooleanField()}))
    def post(self, request, pk):
        from rest_framework.generics import get_object_or_404

        from apps.tenancy.models import Tenant
        s = SignUpApproveIn(data=request.data)
        s.is_valid(raise_exception=True)
        t = signup.approve(get_object_or_404(Tenant, pk=pk).id, s.validated_data["address"], actor=request.user)
        return Response({"id": t.id, "slug": t.slug, "in_review": t.in_review})


class SignUpGoLiveView(APIView):
    """Our team, with the password of whoever does it: ends the training of a company opened on the site. There is no way back."""
    permission_classes = [IsPlatformStaff]
    throttle_classes = [AtomicScopedRateThrottle]
    throttle_scope = "mfa"      # a password is checked here

    @extend_schema(request=inline_serializer("SignUpGoLiveIn", {"password": serializers.CharField()}),
                   responses=inline_serializer("SignUpLive", {"id": serializers.IntegerField(), "training": serializers.BooleanField()}))
    def post(self, request, pk):
        from rest_framework.generics import get_object_or_404

        from apps.tenancy.models import Tenant
        tenant = get_object_or_404(Tenant, pk=pk)
        if not request.user.check_password(str(request.data.get("password") or "")):
            raise DomainError(code="invalid_credentials")
        t = signup.go_live(tenant.id, actor=request.user)
        return Response({"id": t.id, "training": t.training})
