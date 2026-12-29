from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services.log import record as audit
from apps.identity.models import AppDevice
from apps.identity.services import app_devices
from apps.tenancy.api.base import pin_scope


class AppDeviceIn(serializers.Serializer):
    app = serializers.ChoiceField(choices=AppDevice.App.choices)
    install_id = serializers.RegexField(r"^[A-Za-z0-9-]{16,64}$")
    platform = serializers.ChoiceField(choices=["android", "ios", "other"], default="other")
    name = serializers.CharField(max_length=80, allow_blank=True, default="")
    app_version = serializers.CharField(max_length=24, allow_blank=True, default="")
    push_token = serializers.CharField(max_length=512, allow_blank=True, required=False)     # left out: as it was; empty: no notifications here


class OwnDevices(APIView):
    """An account's own devices. Not from a till opened with a PIN: four digits do not manage someone's sign-ins."""
    permission_classes = [IsAuthenticated]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if pin_scope(request):
            raise PermissionDenied("Sign in with your password")


class AppDevicesView(OwnDevices):
    @extend_schema(operation_id="app_devices_list", responses=dict)
    def get(self, request):
        me = request.session.session_key
        return Response({"devices": [{"id": d.id, "app": d.app, "platform": d.platform, "name": d.name, "app_version": d.app_version, "created_at": d.created_at,
                                      "last_seen_at": d.last_seen_at, "signed_in": live, "current": bool(me) and d.session_key == me} for d, live in app_devices.listed(request.user)]})

    @extend_schema(request=AppDeviceIn, responses=dict)
    def post(self, request):
        s = AppDeviceIn(data=request.data)
        s.is_valid(raise_exception=True)
        known = AppDevice.objects.filter(user=request.user, app=s.validated_data["app"], install_id=s.validated_data["install_id"]).exists()
        dev = app_devices.register(request, s.validated_data)
        if not known:
            audit("auth.app_device_added", actor=request.user, data={"app": dev.app, "platform": dev.platform, "name": dev.name}, ip=request.META.get("REMOTE_ADDR"))
        least = app_devices.minimum(dev.app)
        return Response({"id": dev.id, "min_version": least, "supported": not least or app_devices.version_tuple(dev.app_version) >= app_devices.version_tuple(least)})

    @extend_schema(operation_id="app_devices_sign_out_others", request=None, responses={204: None})
    def delete(self, request):
        """Every device but this one."""
        n = app_devices.sign_out(request.user.app_devices.exclude(session_key=request.session.session_key or "").exclude(session_key="", push_token=""))
        audit("auth.app_devices_signed_out", actor=request.user, data={"count": n}, ip=request.META.get("REMOTE_ADDR"))
        return Response(status=status.HTTP_204_NO_CONTENT)


class AppDeviceView(OwnDevices):
    @extend_schema(operation_id="app_device_sign_out", request=None, responses={204: None})
    def delete(self, request, pk):
        dev = request.user.app_devices.filter(pk=pk).first()
        if dev is None:
            raise NotFound()
        app_devices.sign_out([dev])
        audit("auth.app_devices_signed_out", actor=request.user, data={"count": 1, "name": dev.name}, ip=request.META.get("REMOTE_ADDR"))
        return Response(status=status.HTTP_204_NO_CONTENT)
