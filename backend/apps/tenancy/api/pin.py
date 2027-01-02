"""Staff PIN sign-in at a registered till tablet.

The tablet is registered once for a branch with POST /pos/devices (the same device used for offline receipts) and
keeps its id and secret. Sending them (header X-Device: "<id>.<secret>") the tablet may list the branch's staff who chose a PIN and sign one of
them in with it. Each member chooses their own PIN (POST /auth/pin), with their password or just after signing in with it. Accounts that require MFA
cannot use a PIN. People who manage the salon (org.manage) can, but that session only runs the till (PIN_MANAGER_MAX):
accounts, users, settings and reports need the password.

Guessing is limited three ways: per member (5 wrong PINs lock it, each lock longer than the last; after 15 the PIN
is cleared and must be chosen again after a password sign-in), per tablet (20 wrong PINs an hour block the tablet's
PIN sign-in) and per IP (the login throttle). A PIN session is pinned to this salon and branch: the server refuses it
anywhere else (TenantAPIView, platform views).
"""
import hmac
from datetime import timedelta

from django.contrib.auth import login
from django.contrib.auth.hashers import check_password, make_password
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services.log import record as audit
from apps.tenancy.api.base import PASSWORD_AT, TenantAPIView, just_signed_in
from apps.pos.models import PosDevice
from apps.tenancy.models import Membership

MAX_FAILURES, LOCK, CLEAR_AFTER = 5, timedelta(minutes=5), 15
DEVICE_MAX_PER_HOUR = 20


def _device_failures(device_id, add=False) -> int:
    from django.core.cache import cache
    key = f"pin-dev-fail:{device_id}"
    if add:
        try:
            return cache.incr(key)
        except ValueError:
            cache.set(key, 1, 3600)
            return 1
    return cache.get(key, 0)


def _err(code, http=status.HTTP_400_BAD_REQUEST):
    return Response({"error": {"code": code, "message": "", "details": {}}}, status=http)


def _device(request):
    raw = request.headers.get("X-Device", "")
    did, _, secret = raw.partition(".")
    if not did.isdigit() or not secret:
        return None
    d = PosDevice.unscoped.select_related("tenant", "branch").filter(id=int(did), is_active=True).first()
    if d is None or not hmac.compare_digest(d.secret, secret):
        return None
    if getattr(request, "domain_tenant_id", None) and d.tenant_id != request.domain_tenant_id:
        return None
    if d.tenant.status == d.tenant.Status.SUSPENDED:
        return None
    return d


def _eligible(device):
    """Active members with a PIN who can sell at this device's branch, and need no MFA."""
    out = []
    for m in (Membership.objects.select_related("user", "role").filter(tenant=device.tenant, is_active=True, user__is_active=True,
                                                                       user__mfa_required=False).exclude(pin_hash="")):
        ids = m.branch_ids()
        if (ids is None or device.branch_id in ids) and m.has_perm("pos.sell"):
            out.append(m)
    return out


class PinIn(serializers.Serializer):
    pin = serializers.RegexField(r"^\d{4,6}$")


class SetPinIn(PinIn):
    current = serializers.CharField(trim_whitespace=False, max_length=128, required=False)


class SetPinView(TenantAPIView):
    """The signed-in member chooses (or changes) their own PIN for this salon. `current` is the account's password; it may be
    left out only in the first ten minutes after signing in with it, as the till tablet does."""
    throttle_scope = "login"
    from apps.core.throttling import AtomicScopedRateThrottle as ScopedRateThrottle
    throttle_classes = [ScopedRateThrottle]

    @extend_schema(request=SetPinIn, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        s = SetPinIn(data=request.data)
        s.is_valid(raise_exception=True)
        if request.support_access:
            return _err("support_read_only", status.HTTP_403_FORBIDDEN)
        if request.user.mfa_required:
            return _err("pin_not_allowed_with_mfa")
        current = s.validated_data.get("current")
        if current is None and not just_signed_in(request):
            return _err("password_needed")
        if current is not None and not request.user.check_password(current):
            audit("auth.pin_refused", actor=request.user, tenant_id=request.tenant_id, ip=request.META.get("REMOTE_ADDR"))
            return _err("invalid_credentials")
        m = request.membership
        m.pin_hash, m.pin_failures, m.pin_locked_until = make_password(s.validated_data["pin"]), 0, None
        m.save(update_fields=["pin_hash", "pin_failures", "pin_locked_until"])
        audit("auth.pin_set", actor=request.user, tenant_id=request.tenant_id)
        return Response({"ok": True})


class DeviceStaffView(APIView):
    """Names of the staff who can sign in with a PIN at this tablet."""
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        d = _device(request)
        if d is None:
            return _err("device_not_registered", status.HTTP_401_UNAUTHORIZED)
        return Response({"tenant_id": d.tenant_id, "branch_id": d.branch_id, "branch_name": d.branch.name_ar,
                         "staff": [{"id": m.id, "name": m.user.full_name or m.user.email.split("@")[0]} for m in _eligible(d)]})


class PinLoginIn(serializers.Serializer):
    membership_id = serializers.IntegerField()
    pin = serializers.RegexField(r"^\d{4,6}$")


def verify_pin(d, membership_id, pin, ip):
    """(membership, None) when the PIN is right, else (None, the refusal). Every place that takes a PIN goes through here."""
    if _device_failures(d.id) >= DEVICE_MAX_PER_HOUR:
        return None, _err("pin_locked", status.HTTP_429_TOO_MANY_REQUESTS)
    if not any(x.id == membership_id for x in _eligible(d)):
        return None, _err("invalid_credentials", status.HTTP_401_UNAUTHORIZED)
    m, why = check_member_pin(membership_id, pin, tenant_id=d.tenant_id, ip=ip, data={"device": d.id})
    if why == "invalid_credentials":
        _device_failures(d.id, add=True)
    return (m, None) if m else (None, _err(why, status.HTTP_429_TOO_MANY_REQUESTS if why == "pin_locked" else status.HTTP_401_UNAUTHORIZED))


def check_member_pin(membership_id, pin, *, tenant_id, ip, data):
    """(membership, "") when the PIN is right, else (None, why). Counts the wrong tries and locks; the caller limits its own side."""
    from django.db import transaction
    now = timezone.now()
    with transaction.atomic():   # the row lock makes parallel guesses count one by one
        m = Membership.objects.select_for_update().select_related("user").get(id=membership_id, tenant_id=tenant_id)
        if m.pin_locked_until and m.pin_locked_until > now:
            return None, "pin_locked"
        if not m.pin_hash or not check_password(pin, m.pin_hash):
            m.pin_failures += 1
            if m.pin_failures >= CLEAR_AFTER:            # too many: the member chooses a new PIN after a password sign-in
                m.pin_hash, m.pin_failures, m.pin_locked_until = "", 0, None
            elif m.pin_failures % MAX_FAILURES == 0:     # 5 → 5 min, 10 → 20 min
                m.pin_locked_until = now + LOCK * (4 ** (m.pin_failures // MAX_FAILURES - 1))
            m.save(update_fields=["pin_hash", "pin_failures", "pin_locked_until"])
            audit("auth.pin_failed", tenant_id=tenant_id, data={"membership": m.id, "failures": m.pin_failures, **data}, ip=ip)
            return None, "invalid_credentials"
        m.pin_failures, m.pin_locked_until = 0, None
        m.save(update_fields=["pin_failures", "pin_locked_until"])
    return m, ""


class PinLoginView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "login"
    from apps.core.throttling import AtomicScopedRateThrottle as ScopedRateThrottle
    throttle_classes = [ScopedRateThrottle]

    @extend_schema(request=PinLoginIn, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        d = _device(request)
        if d is None:
            return _err("device_not_registered", status.HTTP_401_UNAUTHORIZED)
        s = PinLoginIn(data=request.data)
        s.is_valid(raise_exception=True)
        m, refused = verify_pin(d, s.validated_data["membership_id"], s.validated_data["pin"], request.META.get("REMOTE_ADDR"))
        if refused:
            return refused
        login(request, m.user, backend="django.contrib.auth.backends.ModelBackend")
        request.session.pop(PASSWORD_AT, None)
        # this session may only be used in this salon, at this branch (see TenantAPIView / IsPlatformStaff)
        request.session["pin_scope"] = {"tenant": d.tenant_id, "branch": d.branch_id}
        audit("auth.login", actor=m.user, tenant_id=d.tenant_id, data={"pin": True, "device": d.id}, ip=request.META.get("REMOTE_ADDR"))
        from apps.identity.api.views import me_payload
        return Response(me_payload(m.user, request))
