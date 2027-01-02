"""Session authentication for the web apps, with TOTP for roles that require it.

Login is two-step when MFA is required: password → session marked `mfa_pending` → /auth/mfa/verify.
Until verified, the session is not authenticated as far as the API is concerned.
"""
from django.contrib.auth import authenticate, login, logout
from django.middleware.csrf import get_token
from django_otp import login as otp_login
from django_otp.plugins.otp_totp.models import TOTPDevice
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services.log import record as audit
from apps.identity.services import app_devices
from apps.identity.services import second_factor as f2
from apps.tenancy.models import Membership
from apps.tenancy.api.base import signed_in_by_password

PENDING = "mfa_pending_user_id"


class LoginSerializer(serializers.Serializer):
    email = serializers.CharField(max_length=254)   # the email, or the phone number saved on the account
    password = serializers.CharField(trim_whitespace=False)


class MfaSerializer(serializers.Serializer):
    token = serializers.RegexField(r"^\d{6}$")
    method = serializers.ChoiceField(choices=["totp", "whatsapp"], default="totp")
    remember = serializers.BooleanField(default=False)  # trust this browser for TRUSTED_DEVICE_DAYS


def me_payload(user, request=None):
    """On a salon's own host (<slug>.<base>/dashboard) only that salon is offered; the API refuses the others there too."""
    ms = Membership.objects.select_related("tenant__subscription", "role").filter(user=user, is_active=True)
    domain = getattr(request, "domain_tenant_id", None)
    if domain:
        ms = ms.filter(tenant_id=domain)
    from apps.tenancy.api.base import pin_scope
    if pin := pin_scope(request):   # a till PIN session: what the screens offer matches what the API allows
        ms = list(ms.filter(tenant_id=pin["tenant"]))
        for m in ms:
            m.pin_branch_id, m.all_branches = pin["branch"], False
    from apps.features.services.resolve import anywhere
    from apps.identity.services.accounts import shown_email
    from apps.platform.services.billing import trial_closes_on
    return {
        "id": user.id, "email": shown_email(user), "full_name": user.full_name, "language": user.preferred_language,
        "is_platform_staff": user.is_platform_staff and not domain,
        "is_platform_accountant": user.is_platform_accountant and not domain, "mfa_required": user.mfa_required, "domain_tenant_id": domain,
        "memberships": [{"tenant_id": m.tenant_id, "tenant_name": m.tenant.name, "tenant_status": m.tenant.status, "training": m.tenant.training,
                         "in_review": m.tenant.in_review, "self_opened": m.tenant.self_opened, "trial_ends": trial_closes_on(m.tenant),
                         "tenant_business_type": m.tenant.default_business_type, "features": sorted(anywhere(m.tenant_id)),
                         "role": m.role.key, "role_name": {"ar": m.role.name_ar, "en": m.role.name_en},
                         "permissions": sorted(m.permissions()), "all_branches": m.all_branches,
                         "branch_ids": sorted(m.branch_ids() or []), "places": sorted(m.place_ids() or []), "support": False} for m in ms] + [x for x in _support(user) if not domain or x["tenant_id"] == domain],
    }


def _support(user):
    from apps.features.services.resolve import anywhere
    from apps.platform.api.console import active_support
    from apps.platform.services.billing import trial_closes_on
    from apps.tenancy.api.base import support_membership
    out = []
    for acc in active_support(user):
        m = support_membership(user, acc.tenant_id)
        if m:
            out.append({"tenant_id": acc.tenant_id, "tenant_name": acc.tenant.name, "tenant_status": acc.tenant.status, "training": acc.tenant.training,
                        "in_review": acc.tenant.in_review, "self_opened": acc.tenant.self_opened, "trial_ends": trial_closes_on(acc.tenant),
                        "tenant_business_type": acc.tenant.default_business_type, "features": sorted(anywhere(acc.tenant_id)), "role": m.role.key,
                        "role_name": {"ar": m.role.name_ar, "en": m.role.name_en},
                        "permissions": sorted(m.role.permissions), "all_branches": True, "branch_ids": [], "places": [],
                        "support": True, "expires_at": acc.expires_at.isoformat()})
    return out


MembershipOut = inline_serializer("MembershipOut", {
    "tenant_id": serializers.IntegerField(), "tenant_name": serializers.CharField(), "tenant_status": serializers.CharField(), "training": serializers.BooleanField(),
    "in_review": serializers.BooleanField(), "self_opened": serializers.BooleanField(), "trial_ends": serializers.DateField(allow_null=True),
    "tenant_business_type": serializers.CharField(), "features": serializers.ListField(child=serializers.CharField()),
    "role": serializers.CharField(), "role_name": serializers.DictField(), "permissions": serializers.ListField(child=serializers.CharField()),
    "all_branches": serializers.BooleanField(), "branch_ids": serializers.ListField(child=serializers.IntegerField()), "places": serializers.ListField(child=serializers.IntegerField()),
    "support": serializers.BooleanField(), "expires_at": serializers.CharField(required=False)})
MeOut = inline_serializer("MeOut", {
    "id": serializers.IntegerField(), "email": serializers.EmailField(), "full_name": serializers.CharField(),
    "language": serializers.CharField(), "is_platform_staff": serializers.BooleanField(), "is_platform_accountant": serializers.BooleanField(), "mfa_required": serializers.BooleanField(),
    "domain_tenant_id": serializers.IntegerField(allow_null=True), "memberships": MembershipOut})
MfaStep = inline_serializer("MfaStep", {"mfa": serializers.ChoiceField(choices=["setup", "verify"]),
                                        "methods": serializers.ListField(child=serializers.CharField()),
                                        "phone": serializers.CharField()})


class CsrfView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses=inline_serializer("Csrf", {"csrfToken": serializers.CharField()}))
    def get(self, request):
        return Response({"csrfToken": get_token(request)})


class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "login"
    from apps.core.throttling import AtomicScopedRateThrottle as ScopedRateThrottle
    throttle_classes = [ScopedRateThrottle]

    @extend_schema(request=LoginSerializer, responses={200: MeOut, 401: None}, description="Returns MeOut, or MfaStep when MFA is required.")
    def post(self, request):
        from apps.core.throttling import Misses
        s = LoginSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        from apps.identity.services.accounts import user_for_login
        email = user_for_login(s.validated_data["email"])
        misses = Misses("login", email, limit=20, seconds=900)
        misses.check()
        user = authenticate(request, email=email, password=s.validated_data["password"])
        if user is None or not user.is_active:
            misses.add()
            audit("auth.login_failed", data={"email": s.validated_data["email"].lower()}, ip=request.META.get("REMOTE_ADDR"))
            return Response({"error": {"code": "invalid_credentials", "message": "", "details": {}}},
                            status=status.HTTP_401_UNAUTHORIZED)
        if user.mfa_required:
            if f2.trusted(request, user):  # "remember this device"
                login(request, user)
                signed_in_by_password(request)
                audit("auth.login", actor=user, data={"mfa": "trusted_device"}, ip=request.META.get("REMOTE_ADDR"))
                return Response(me_payload(user, request))
            request.session.flush()
            request.session[PENDING] = user.id
            has_device = TOTPDevice.objects.filter(user=user, confirmed=True).exists()
            methods = ["totp"] + (["whatsapp"] if f2.whatsapp_available(user) else [])
            return Response({"mfa": "verify" if has_device else "setup", "methods": methods,
                             "phone": f2.mask(user.phone) if "whatsapp" in methods else ""}, status=status.HTTP_200_OK)
        login(request, user)
        signed_in_by_password(request)
        audit("auth.login", actor=user, ip=request.META.get("REMOTE_ADDR"))
        return Response(me_payload(user, request))


def _pending_user(request):
    from apps.identity.models import User
    uid = request.session.get(PENDING)
    return User.objects.filter(pk=uid, is_active=True).first() if uid else None


class MfaSetupView(APIView):
    serializer_class = None
    """Returns an otpauth:// URL for an authenticator app. Only during a pending login without a device."""
    permission_classes = [AllowAny]
    throttle_scope = "mfa"
    from apps.core.throttling import AtomicScopedRateThrottle as ScopedRateThrottle
    throttle_classes = [ScopedRateThrottle]

    @extend_schema(request=None, responses=inline_serializer("MfaSetup", {"otpauth_url": serializers.CharField()}))
    def post(self, request):
        user = _pending_user(request)
        if user is None:
            return Response(status=status.HTTP_401_UNAUTHORIZED)
        if TOTPDevice.objects.filter(user=user, confirmed=True).exists():
            return Response({"error": {"code": "mfa_already_configured", "message": "", "details": {}}}, status=409)
        TOTPDevice.objects.filter(user=user, confirmed=False).delete()  # noqa
        device = TOTPDevice.objects.create(user=user, name="authenticator", confirmed=False)
        return Response({"otpauth_url": device.config_url})


class MfaVerifyView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "mfa"
    from apps.core.throttling import AtomicScopedRateThrottle as ScopedRateThrottle
    throttle_classes = [ScopedRateThrottle]

    @extend_schema(request=MfaSerializer, responses={200: MeOut, 401: None, 429: None})
    def post(self, request):
        user = _pending_user(request)
        if user is None:
            return Response(status=status.HTTP_401_UNAUTHORIZED)
        s = MfaSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        if s.validated_data["method"] == "whatsapp":
            if not f2.verify_code(user, s.validated_data["token"]):
                audit("auth.mfa_failed", actor=user, data={"method": "whatsapp"}, ip=request.META.get("REMOTE_ADDR"))
                return Response({"error": {"code": "invalid_mfa_token", "message": "", "details": {}}}, status=401)
            del request.session[PENDING]
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            signed_in_by_password(request)
            audit("auth.login", actor=user, data={"mfa": "whatsapp"}, ip=request.META.get("REMOTE_ADDR"))
            return self._done(request, user, s.validated_data["remember"])
        devices = list(TOTPDevice.objects.filter(user=user))
        for device in devices:
            allowed, info = device.verify_is_allowed()
            if not allowed:
                return Response({"error": {"code": "mfa_throttled", "message": "", "details": {
                    "retry_after": str((info or {}).get("locked_until", ""))}}}, status=429)
        for device in devices:
            if device.verify_token(s.validated_data["token"]):
                if not device.confirmed:
                    device.confirmed = True
                    device.save(update_fields=["confirmed"])
                del request.session[PENDING]
                login(request, user, backend="django.contrib.auth.backends.ModelBackend")
                signed_in_by_password(request)
                otp_login(request, device)
                audit("auth.login", actor=user, data={"mfa": "totp"}, ip=request.META.get("REMOTE_ADDR"))
                return self._done(request, user, s.validated_data["remember"])
        audit("auth.mfa_failed", actor=user, ip=request.META.get("REMOTE_ADDR"))
        return Response({"error": {"code": "invalid_mfa_token", "message": "", "details": {}}}, status=401)


    def _done(self, request, user, remember):
        response = Response(me_payload(user, request))
        if remember:
            f2.remember(response, user, request.META.get("HTTP_USER_AGENT", ""))
            audit("auth.device_trusted", actor=user, ip=request.META.get("REMOTE_ADDR"))
        return response


class MfaWhatsAppView(APIView):
    """Send the second-factor code over the platform's WhatsApp number to the phone on the account."""
    permission_classes = [AllowAny]
    throttle_scope = "mfa"
    from apps.core.throttling import AtomicScopedRateThrottle as ScopedRateThrottle
    throttle_classes = [ScopedRateThrottle]

    @extend_schema(request=None, responses=inline_serializer("MfaWhatsAppSent", {"sent": serializers.BooleanField(), "to": serializers.CharField()}))
    def post(self, request):
        user = _pending_user(request)
        if user is None:
            return Response(status=status.HTTP_401_UNAUTHORIZED)
        return Response(f2.send_code(user))


class TrustedDevicesView(APIView):
    """List this user's remembered browsers, or forget all of them (e.g. after losing a laptop)."""
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=inline_serializer("TrustedDevices", {"devices": serializers.ListField(child=serializers.DictField())}))
    def get(self, request):
        from django.utils import timezone
        rows = request.user.trusted_devices.filter(revoked_at__isnull=True, expires_at__gt=timezone.now()).order_by("-created_at")
        return Response({"devices": [{"id": d.id, "label": d.label, "created_at": d.created_at, "last_used_at": d.last_used_at,
                                      "expires_at": d.expires_at} for d in rows]})

    @extend_schema(request=None, responses={204: None})
    def delete(self, request):
        f2.revoke_all(request.user)
        audit("auth.devices_revoked", actor=request.user, ip=request.META.get("REMOTE_ADDR"))
        response = Response(status=status.HTTP_204_NO_CONTENT)
        response.delete_cookie(f2.COOKIE)
        return response


class SetPasswordIn(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    password = serializers.CharField(trim_whitespace=False, min_length=10)


class SetPasswordView(APIView):
    """Accept an invitation or finish a reset. The link works once."""
    permission_classes = [AllowAny]
    throttle_scope = "login"
    from apps.core.throttling import AtomicScopedRateThrottle as ScopedRateThrottle
    throttle_classes = [ScopedRateThrottle]

    @extend_schema(request=SetPasswordIn, responses={204: None})
    def post(self, request):
        from apps.identity.services import accounts
        s = SetPasswordIn(data=request.data)
        s.is_valid(raise_exception=True)
        user = accounts.set_password(s.validated_data["uid"], s.validated_data["token"], s.validated_data["password"])
        audit("auth.password_set", actor=user, ip=request.META.get("REMOTE_ADDR"))
        return Response(status=status.HTTP_204_NO_CONTENT)


class JoinTokenIn(serializers.Serializer):
    token = serializers.CharField(max_length=500)


class JoinIn(JoinTokenIn):
    current = serializers.CharField(trim_whitespace=False, max_length=128, required=False, allow_blank=True, default="")
    password = serializers.CharField(trim_whitespace=False, min_length=10, max_length=128)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")   # replaces the one saved before


class JoinInfoView(APIView):
    """Who invites, and what accepting needs. A POST, so the link does not stay in the server's access log."""
    permission_classes = [AllowAny]
    throttle_scope = "login"
    from apps.core.throttling import AtomicScopedRateThrottle as ScopedRateThrottle
    throttle_classes = [ScopedRateThrottle]

    @extend_schema(request=JoinTokenIn, responses=dict)
    def post(self, request):
        from apps.identity.services import joining
        s = JoinTokenIn(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(joining.info(s.validated_data["token"]))


class JoinView(APIView):
    """The person accepts the invitation of another company. Every session ends; they sign in with the new password."""
    permission_classes = [AllowAny]
    throttle_scope = "login"
    from apps.core.throttling import AtomicScopedRateThrottle as ScopedRateThrottle
    throttle_classes = [ScopedRateThrottle]

    @extend_schema(request=JoinIn, responses={204: None})
    def post(self, request):
        from apps.identity.services import joining
        from apps.tenancy.api.base import pin_scope
        s = JoinIn(data=request.data)
        s.is_valid(raise_exception=True)
        full = request.user if request.user.is_authenticated and not pin_scope(request) else None
        joining.accept(signed_in=full, **s.validated_data)
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ChangePasswordIn(serializers.Serializer):
    current = serializers.CharField(trim_whitespace=False)
    new = serializers.CharField(trim_whitespace=False, max_length=128)


class ChangePasswordView(APIView):
    """A signed-in user changes their own password (current password required). This session stays signed in;
    remembered devices are forgotten, as with a reset."""
    permission_classes = [IsAuthenticated]
    throttle_scope = "login"
    from apps.core.throttling import AtomicScopedRateThrottle as ScopedRateThrottle
    throttle_classes = [ScopedRateThrottle]

    @extend_schema(request=ChangePasswordIn, responses={204: None})
    def post(self, request):
        from django.contrib.auth import update_session_auth_hash
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError
        s = ChangePasswordIn(data=request.data)
        s.is_valid(raise_exception=True)
        user = request.user
        if not user.check_password(s.validated_data["current"]):
            return Response({"error": {"code": "invalid_credentials", "message": "", "details": {}}}, status=status.HTTP_400_BAD_REQUEST)
        try:
            validate_password(s.validated_data["new"], user)
        except ValidationError as e:
            return Response({"error": {"code": "password_weak", "message": "", "details": {"reasons": e.messages}}}, status=status.HTTP_400_BAD_REQUEST)
        user.set_password(s.validated_data["new"])
        user.save(update_fields=["password"])
        before = request.session.session_key or ""
        update_session_auth_hash(request, user)
        app_devices.moved(user, before, request.session.session_key or "")
        app_devices.sign_out(user.app_devices.exclude(session_key=request.session.session_key or ""))
        f2.revoke_all(user)
        audit("auth.password_changed", actor=user, ip=request.META.get("REMOTE_ADDR"))
        return Response(status=status.HTTP_204_NO_CONTENT)


class ForgotIn(serializers.Serializer):
    email = serializers.CharField(max_length=254)   # the email, or the phone number saved on the account


class ForgotPasswordView(APIView):
    """Always answers the same, whether or not the email exists (no account discovery)."""
    permission_classes = [AllowAny]
    throttle_scope = "login"
    from apps.core.throttling import AtomicScopedRateThrottle as ScopedRateThrottle
    throttle_classes = [ScopedRateThrottle]

    @extend_schema(request=ForgotIn, responses={200: dict})
    def post(self, request):
        from apps.identity.models import User
        from apps.core.throttling import Misses
        from apps.identity.services import accounts
        s = ForgotIn(data=request.data)
        s.is_valid(raise_exception=True)
        user = User.objects.filter(email=accounts.user_for_login(s.validated_data["email"]).lower(), is_active=True).first()
        sent = Misses("reset", str(user.pk), 3, 3600) if user else None      # nobody fills another person's WhatsApp with links
        if user is not None and user.has_usable_password() and not sent.reached():
            sent.add()
            out = accounts.deliver(user, "reset")
            audit("auth.reset_requested", actor=user, data={"channel": out["channel"]}, ip=request.META.get("REMOTE_ADDR"))
            # a reset link is never shown to an anonymous caller; without email/WhatsApp an administrator must help
        return Response({"ok": True})


class LogoutView(APIView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        app_devices.left(request)
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=MeOut)
    def get(self, request):
        return Response(me_payload(request.user, request))


class MfaPreferenceIn(serializers.Serializer):
    enabled = serializers.BooleanField()
    password = serializers.CharField(max_length=128)


class MfaPreferenceView(APIView):
    """Each salon user chooses whether to use two-step verification. Changing it needs the current password.
    Platform staff cannot turn it off. Turned on: the next sign-in asks to set it up."""
    permission_classes = [IsAuthenticated]

    @extend_schema(request=MfaPreferenceIn, responses=MeOut)
    def post(self, request):
        s = MfaPreferenceIn(data=request.data)
        s.is_valid(raise_exception=True)
        user = request.user
        if not user.check_password(s.validated_data["password"]):
            return Response({"error": {"code": "invalid_credentials", "message": "", "details": {}}}, status=status.HTTP_400_BAD_REQUEST)
        if (user.is_platform_staff or user.is_platform_accountant) and not s.validated_data["enabled"]:
            return Response({"error": {"code": "mfa_mandatory", "message": "", "details": {}}}, status=status.HTTP_400_BAD_REQUEST)
        user.mfa_required = s.validated_data["enabled"]
        user.save(update_fields=["mfa_required"])
        if not user.mfa_required:
            f2.revoke_all(user)   # remembered devices no longer matter
        audit("auth.mfa_preference", actor=user, data={"enabled": user.mfa_required})
        return Response(me_payload(user, request))
