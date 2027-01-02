"""Reading the history. There is no way to write, change or delete it from here."""
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.audit.services import history
from apps.tenancy.api.base import TenantAPIView


class WhoOut(serializers.Serializer):
    kind = serializers.CharField()                 # person, support (the platform's team), auto (nobody signed in: the system or the customer)
    name = serializers.CharField(allow_blank=True)


class DetailOut(serializers.Serializer):
    field = serializers.CharField()
    type = serializers.CharField()                 # money, text, choice, flag, user
    value = serializers.CharField()


class HistoryRowOut(serializers.Serializer):
    id = serializers.IntegerField(allow_null=True)
    at = serializers.DateTimeField()
    action = serializers.CharField()               # "other" when it is not one the screens have words for
    who = WhoOut()
    details = DetailOut(many=True)
    reason = serializers.CharField(allow_blank=True)
    from_record = serializers.BooleanField()       # not in the log: what the record says itself


class HistoryOut(serializers.Serializer):
    rows = HistoryRowOut(many=True)
    more = serializers.BooleanField()


class RecordHistoryView(TenantAPIView):
    """What happened to one record and to what belongs to it, newest first. Needs the right to see the log and the record."""
    required_permissions = {"GET": "audit.view"}

    @extend_schema(operation_id="record_history", responses=HistoryOut)
    def get(self, request, kind, pk):
        k = history.KINDS.get(kind)
        if k is None:
            raise Http404
        if not all(request.membership.has_perm(p) for p in k.permissions):
            raise PermissionDenied(f"Missing permission: {' and '.join(k.permissions)}")
        return Response(HistoryOut(history.of_record(request.tenant_id, kind, k.get(request, pk))).data)
