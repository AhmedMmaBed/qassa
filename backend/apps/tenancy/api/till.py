"""The till settings of the company and of each branch: one screen for the owner or whoever manages every branch (D-022)."""
from django.db import models, transaction
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.tenancy.api.base import TenantAPIView, branch_for
from apps.tenancy.models import Branch, BranchTillSettings, SalonSettings
from apps.tenancy.services import till


def whole_company(request, code="till_settings_company"):
    """Someone who manages one branch does not loosen the rules that watch over it."""
    if request.membership.branch_ids() is not None:
        raise DomainError(code=code)


def till_field(name, **kw):
    """The input of one till setting, the same for the company and for a branch."""
    f = SalonSettings._meta.get_field(name)
    if f.choices:
        return serializers.ChoiceField(choices=[c for c in f.choices if c[0]], allow_blank=True, required=False, **kw)
    if isinstance(f, models.DecimalField):
        return serializers.DecimalField(max_digits=f.max_digits, decimal_places=f.decimal_places, min_value=0, max_value=100, required=False, **kw)
    return serializers.BooleanField(required=False, **kw)


# null: as the company
BranchTillIn = type("BranchTillIn", (serializers.Serializer,), {k: till_field(k, allow_null=True) for k in till.SWITCHES})


class BranchTillOut(serializers.Serializer):
    id = serializers.IntegerField()
    name_ar = serializers.CharField()
    name_en = serializers.CharField()
    own = serializers.DictField()      # only what differs from following the company


class TillSettingsOut(serializers.Serializer):
    company = serializers.DictField()
    branches = BranchTillOut(many=True)


def _out(b, own):
    return {"id": b.id, "name_ar": b.name_ar, "name_en": b.name_en, "own": own}


class TillSettingsView(TenantAPIView):
    required_permissions = {"GET": "org.manage"}

    @extend_schema(operation_id="till_settings", responses=TillSettingsOut)
    def get(self, request):
        q, mine = Branch.objects.filter(is_active=True).order_by("id"), request.membership.branch_ids()
        if mine is not None:
            q = q.filter(id__in=mine)
        own = till.own()
        return Response({"company": till.company(), "branches": [_out(b, own.get(b.id, {})) for b in q]})


class BranchTillSettingsView(TenantAPIView):
    required_permissions = {"PATCH": "org.manage"}

    @extend_schema(operation_id="till_settings_branch", request=BranchTillIn, responses=BranchTillOut)
    def patch(self, request, pk):
        branch = branch_for(request, pk)
        whole_company(request)
        s = BranchTillIn(data=request.data)
        s.is_valid(raise_exception=True)
        said = {k: till.plain(v) for k, v in s.validated_data.items()}
        with transaction.atomic():
            BranchTillSettings.objects.get_or_create(tenant_id=request.tenant_id, branch=branch)
            row = BranchTillSettings.objects.select_for_update().get(branch=branch)     # two switches pressed at once: both are kept
            row.own = {k: v for k, v in {**row.own, **said}.items() if v is not None and k in till.SWITCHES}
            row.save()
            audit("org.till_settings", tenant_id=request.tenant_id, actor=request.user, obj=branch, data=said)
        return Response(_out(branch, row.own))
