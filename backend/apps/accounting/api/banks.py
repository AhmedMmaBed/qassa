"""Naming the bank of a payment (services/banks.py)."""
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.accounting.services import banks
from apps.tenancy.api.base import TenantAPIView
from apps.tenancy.models import Branch, LegalEntity


class BankIn(serializers.Serializer):
    """For a payment by the bank: which one. Left out or null: "Bank" itself. Not read when the payment is not by the bank."""
    bank_id = serializers.IntegerField(required=False, allow_null=True, default=None)


class BanksView(TenantAPIView):
    """The names of the banks a payment can be made from or arrive in, without their balances. "Bank" itself is first."""
    required_permissions = {"GET": ("accounting.view", "accounting.journal.post", "cash.variance.approve", "cash.session.open", "inventory.purchase", "commission.pay")}

    @extend_schema(parameters=[OpenApiParameter("legal_entity_id", int, required=True)], responses=dict)
    def get(self, request):
        allowed = request.membership.branch_ids()
        mine = LegalEntity.objects.all() if allowed is None else LegalEntity.objects.filter(id__in=Branch.objects.filter(id__in=allowed).values("legal_entity_id"))
        entity = get_object_or_404(mine, pk=request.query_params.get("legal_entity_id") or 0)
        return Response({"banks": [{"id": a.id, "name_ar": a.name_ar, "name_en": a.name_en} for a in banks.options(entity.id)]})
