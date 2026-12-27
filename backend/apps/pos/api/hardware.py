"""Printers, scales and scanners: what is attached to which register. The till talks to them itself; the server keeps the
settings, so every till of the branch finds them, and a short log of tests and failures."""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.pos.models import DeviceEvent, HardwareDevice, Register
from apps.tenancy.api.base import TenantAPIView, branch_for

K, L = HardwareDevice.Kind, HardwareDevice.Link
PRINTER_LINKS = {L.DIALOG, L.APP, L.SERIAL, L.USB, L.BRIDGE}
LINKS = {K.RECEIPT: PRINTER_LINKS, K.LABEL: PRINTER_LINKS - {L.APP}, K.SCALE: {L.SERIAL}, K.SCANNER: {L.KEYBOARD}}


class DeviceSettingsIn(serializers.Serializer):
    """Every setting any device has; one that is not named here is refused by being left out."""
    paper = serializers.ChoiceField(choices=[58, 80], required=False)
    cut = serializers.BooleanField(required=False)
    drawer = serializers.BooleanField(required=False)            # a cash drawer is plugged into this printer
    auto = serializers.BooleanField(required=False)              # print by itself after a sale
    language = serializers.ChoiceField(choices=["zpl", "tspl"], required=False)
    dpi = serializers.ChoiceField(choices=[203, 300], required=False)
    width_mm = serializers.IntegerField(min_value=15, max_value=110, required=False)
    height_mm = serializers.IntegerField(min_value=10, max_value=200, required=False)
    gap_mm = serializers.IntegerField(min_value=0, max_value=10, required=False)
    baud = serializers.ChoiceField(choices=[1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200], required=False)
    command = serializers.ChoiceField(choices=["", "W", "S", "SI", "ENQ"], required=False)      # what to send a scale that waits to be asked
    printer = serializers.CharField(max_length=60, required=False, allow_blank=True)             # its name in the local bridge


class HardwareDeviceSerializer(serializers.ModelSerializer):
    settings = DeviceSettingsIn(required=False)

    class Meta:
        model = HardwareDevice
        fields = ["id", "branch", "register", "name", "kind", "link", "settings", "is_active"]
        read_only_fields = ["branch", "register"]

    def validate(self, v):
        kind, link = (v.get(f, getattr(self.instance, f, None)) for f in ("kind", "link"))
        if link not in LINKS.get(kind, ()):
            raise serializers.ValidationError({"link": "not for this kind of device"})
        return v


class HardwareIn(HardwareDeviceSerializer):
    branch_id = serializers.IntegerField(write_only=True)
    register_id = serializers.IntegerField(write_only=True, required=False, allow_null=True)

    class Meta(HardwareDeviceSerializer.Meta):
        fields = [*HardwareDeviceSerializer.Meta.fields, "branch_id", "register_id"]


class HardwareView(TenantAPIView):
    required_feature = "hardware"
    required_permissions = {"GET": "pos.sell", "POST": "org.manage"}

    @extend_schema(parameters=[OpenApiParameter("branch_id", int, required=True)], responses=HardwareDeviceSerializer(many=True))
    def get(self, request):
        return Response(HardwareDeviceSerializer(HardwareDevice.objects.filter(branch=branch_for(request, request.query_params.get("branch_id"))), many=True).data)

    @extend_schema(request=HardwareIn, responses={201: HardwareDeviceSerializer})
    def post(self, request):
        s = HardwareIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = dict(s.validated_data)
        branch, rid = branch_for(request, v.pop("branch_id")), v.pop("register_id", None)
        register = get_object_or_404(Register.objects.filter(branch=branch), pk=rid) if rid else None
        if HardwareDevice.objects.filter(branch=branch).count() >= 200:
            raise DomainError(code="hardware_too_many")
        with transaction.atomic():
            d = HardwareDevice.objects.create(branch=branch, register=register, **{**v, "settings": dict(v.get("settings") or {})})
            audit("pos.hardware_added", tenant_id=d.tenant_id, actor=request.user, obj=d, data={"name": d.name, "kind": d.kind, "link": d.link})
        return Response(HardwareDeviceSerializer(d).data, status=status.HTTP_201_CREATED)


class HardwareDeviceView(TenantAPIView):
    required_feature = "hardware"
    required_permissions = {"PATCH": "org.manage", "DELETE": "org.manage"}

    def _get(self, request, pk):
        d = get_object_or_404(HardwareDevice.objects.all(), pk=pk)
        branch_for(request, d.branch_id)
        return d

    @extend_schema(request=HardwareDeviceSerializer, responses=HardwareDeviceSerializer)
    def patch(self, request, pk):
        d = self._get(request, pk)
        s = HardwareDeviceSerializer(d, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        for k, v in s.validated_data.items():
            setattr(d, k, dict(v) if k == "settings" else v)
        with transaction.atomic():
            d.save()
            audit("pos.hardware_changed", tenant_id=d.tenant_id, actor=request.user, obj=d, data={"fields": sorted(s.validated_data)})
        return Response(HardwareDeviceSerializer(d).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        d = self._get(request, pk)
        with transaction.atomic():
            audit("pos.hardware_removed", tenant_id=d.tenant_id, actor=request.user, obj=d, data={"name": d.name, "kind": d.kind})
            d.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class DeviceEventSerializer(serializers.ModelSerializer):
    by = serializers.CharField(source="user.full_name", read_only=True)

    class Meta:
        model = DeviceEvent
        fields = ["id", "action", "ok", "detail", "at", "by"]
        extra_kwargs = {"action": {"validators": []}}

    def validate_action(self, v):
        if v not in {"test", "print", "drawer", "read"}:
            raise serializers.ValidationError("unknown action")
        return v


class DeviceEventsView(TenantAPIView):
    required_feature = "hardware"
    required_permissions = {"GET": "pos.sell", "POST": "pos.sell"}

    def _get(self, request, pk):
        d = get_object_or_404(HardwareDevice.objects.all(), pk=pk)
        branch_for(request, d.branch_id)
        return d

    @extend_schema(responses=DeviceEventSerializer(many=True))
    def get(self, request, pk):
        return Response(DeviceEventSerializer(self._get(request, pk).events.select_related("user")[:50], many=True).data)

    @extend_schema(request=DeviceEventSerializer, responses={201: DeviceEventSerializer})
    def post(self, request, pk):
        d = self._get(request, pk)
        s = DeviceEventSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        e = s.save(device=d, user=request.user)
        d.events.filter(at__lt=timezone.now() - timedelta(days=90)).delete()
        return Response(DeviceEventSerializer(e).data, status=status.HTTP_201_CREATED)
