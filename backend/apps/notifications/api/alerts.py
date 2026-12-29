"""The notification centre of the management app. No feature or permission opens it as a whole: each kind of alert has its own
(notifications/alerts.py), so someone with none of them simply finds it empty."""
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from apps.features.services.resolve import anywhere
from apps.notifications import alerts
from apps.notifications.models import AlertPreference, AlertRead
from apps.tenancy.api.base import TenantAPIView

SIZE = 30


class AlertsView(TenantAPIView):
    @extend_schema(parameters=[OpenApiParameter("page", int)], responses=dict)
    def get(self, request):
        usable = anywhere(request.tenant_id)
        raw = request.query_params.get("page", "1")
        page = min(max(int(raw), 1), 1000) if raw.isdigit() and len(raw) < 6 else 1
        qs = alerts.for_reader(request.membership, usable).select_related("branch").order_by("-created_at", "-id")
        return Response({"count": qs.count(), "page": page, "unread": alerts.unread(request.membership, usable).count(), "results": [
            {"id": a.id, "kind": a.kind, "severity": a.severity, "object_id": a.object_id, "data": a.data, "created_at": a.created_at, "settled": a.settled_at is not None, "read": a.read,
             "branch_id": a.branch_id, "branch_name": a.branch.name_ar if a.branch else "", "branch_name_en": a.branch.name_en if a.branch else ""} for a in qs[(page - 1) * SIZE:page * SIZE]]})


class AlertsUnreadView(TenantAPIView):
    @extend_schema(responses=dict)
    def get(self, request):
        return Response({"unread": alerts.unread(request.membership, anywhere(request.tenant_id)).count()})


class AlertsReadIn(serializers.Serializer):
    ids = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=200, required=False)     # left out: all of them


class AlertsReadView(TenantAPIView):
    @extend_schema(request=AlertsReadIn, responses=dict)
    def post(self, request):
        s = AlertsReadIn(data=request.data)
        s.is_valid(raise_exception=True)
        usable = anywhere(request.tenant_id)
        qs = alerts.for_reader(request.membership, usable).filter(read=False)       # someone else's alert is not marked, and not told about
        if "ids" in s.validated_data:
            qs = qs.filter(id__in=s.validated_data["ids"])
        AlertRead.objects.bulk_create([AlertRead(tenant_id=request.tenant_id, alert_id=pk, user=request.user) for pk in qs.values_list("id", flat=True)], ignore_conflicts=True)
        return Response({"unread": alerts.unread(request.membership, usable).count()})


class AlertPreferenceIn(serializers.Serializer):
    muted = serializers.ListField(child=serializers.ChoiceField(choices=sorted(alerts.KINDS)), max_length=50, required=False)
    push = serializers.BooleanField(required=False)


class AlertPreferencesView(TenantAPIView):
    """What this person wants to be told about, in this company. `kinds` are those they may get at all."""

    def _out(self, request, pref):
        from apps.notifications.push import account
        return Response({"kinds": alerts.allowed_kinds(request.membership, anywhere(request.tenant_id)), "muted": pref.muted if pref else [], "push": pref.push if pref else True,
                         "push_available": account() is not None})

    @extend_schema(responses=dict)
    def get(self, request):
        return self._out(request, AlertPreference.objects.filter(user=request.user).first())

    @extend_schema(request=AlertPreferenceIn, responses=dict)
    def patch(self, request):
        s = AlertPreferenceIn(data=request.data)
        s.is_valid(raise_exception=True)
        pref, _ = AlertPreference.objects.update_or_create(tenant_id=request.tenant_id, user=request.user, defaults=s.validated_data)
        return self._out(request, pref)
