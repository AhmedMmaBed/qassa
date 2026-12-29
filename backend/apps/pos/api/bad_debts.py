"""Writing off what a customer will not pay, and cancelling a write-off made by mistake. Money that comes in later is an ordinary payment."""
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.core.services.infra import idempotent
from apps.pos.api.views import InvoiceOut, _invoice, _invoices
from apps.pos.models import BadDebt
from apps.pos.services import bad_debts
from apps.tenancy.api.base import TenantAPIView


class BadDebtIn(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0)
    reason = serializers.CharField(max_length=300)


class BadDebtCancelIn(serializers.Serializer):
    reason = serializers.CharField(max_length=300)


class InvoiceBadDebtsView(TenantAPIView):
    required_feature = "bad_debts"
    required_permissions = {"POST": "customers.writeoff"}

    @extend_schema(request=BadDebtIn, responses={201: InvoiceOut})
    @idempotent
    def post(self, request, pk):
        inv = _invoice(request, pk)
        s = BadDebtIn(data=request.data)
        s.is_valid(raise_exception=True)
        bad_debts.write_off(inv, **s.validated_data, user=request.user)
        return Response(InvoiceOut(_invoices().get(id=pk)).data, status=status.HTTP_201_CREATED)


class BadDebtCancelView(TenantAPIView):
    """Open even when the feature is off now: a mistake can always be put right."""
    required_permissions = {"POST": "customers.writeoff"}

    @extend_schema(request=BadDebtCancelIn, responses={201: InvoiceOut})
    @idempotent
    def post(self, request, pk):
        doc = get_object_or_404(BadDebt.objects.all(), pk=pk)
        _invoice(request, doc.invoice_id)
        s = BadDebtCancelIn(data=request.data)
        s.is_valid(raise_exception=True)
        bad_debts.cancel(doc, reason=s.validated_data["reason"], user=request.user)
        return Response(InvoiceOut(_invoices().get(id=doc.invoice_id)).data, status=status.HTTP_201_CREATED)
