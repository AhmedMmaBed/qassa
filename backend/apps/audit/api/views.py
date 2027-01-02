"""Reading the history. There is no way to write, change or delete it from here."""
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.audit.services import company, history
from apps.tenancy.api.base import TenantAPIView, branch_for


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


class LogQuery(serializers.Serializer):
    area = serializers.CharField(required=False, default="")
    who = serializers.CharField(required=False, default="", help_text="A person's id, or support for the platform's team")
    branch_id = serializers.IntegerField(required=False)
    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)
    before = serializers.IntegerField(required=False, min_value=1, help_text="`next` of the page before")

    def validate(self, v):
        if v.get("start") and v.get("end") and v["start"] > v["end"]:
            raise serializers.ValidationError({"end": ["before_start"]})
        return v


class LogRowOut(HistoryRowOut):
    record = serializers.CharField(allow_blank=True)                   # its number or name
    branches = serializers.ListField(child=serializers.IntegerField())


class LogOut(serializers.Serializer):
    rows = LogRowOut(many=True)
    next = serializers.IntegerField(allow_null=True)


class PersonOut(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()


class LogChoicesOut(serializers.Serializer):
    areas = serializers.ListField(child=serializers.CharField())
    people = PersonOut(many=True)


class CompanyLogView(TenantAPIView):
    """What happened in the company, newest first: only of the screens and the branches this person may open."""
    required_permissions = {"GET": "audit.view"}

    @extend_schema(operation_id="company_log", responses=LogOut, parameters=[LogQuery])
    def get(self, request):
        s = LogQuery(data=request.query_params)
        s.is_valid(raise_exception=True)
        v, m = s.validated_data, request.membership
        if v["area"] and v["area"] not in company.areas_of(m):
            raise serializers.ValidationError({"area": ["invalid"]})
        who = v["who"] or None
        if who not in (None, "support"):
            who = next((p["id"] for p in company.people(request.tenant_id, m) if str(p["id"]) == who), None)
            if who is None:
                raise serializers.ValidationError({"who": ["invalid"]})
        branch = branch_for(request, v["branch_id"]).id if "branch_id" in v else None
        return Response(LogOut(company.page(request.tenant_id, m, area=v["area"], who=who, start=v.get("start"), end=v.get("end"),
                                            branch=branch, before=v.get("before"))).data)


class LogChoicesView(TenantAPIView):
    """What the log can be narrowed to, for this person."""
    required_permissions = {"GET": "audit.view"}

    @extend_schema(operation_id="company_log_choices", responses=LogChoicesOut)
    def get(self, request):
        return Response(LogChoicesOut({"areas": company.areas_of(request.membership), "people": company.people(request.tenant_id, request.membership)}).data)
