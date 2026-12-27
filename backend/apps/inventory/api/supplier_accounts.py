"""Suppliers' accounts: the list with balances, and one supplier's statement with the clearance that can be printed from it."""
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.core.errors import DomainError
from apps.inventory.api.procurement import PERIOD, _period
from apps.inventory.models import Supplier
from apps.inventory.services import supplier_accounts
from apps.tenancy.api.base import TenantAPIView
from apps.tenancy.models import Branch, LegalEntity

# recording a purchase at the till is not enough to read a supplier's whole account
SEE = {"GET": ("inventory.order", "inventory.order.approve", "report.view.cost_profit")}


class SupplierAccountsView(TenantAPIView):
    required_feature = "product_catalogue"
    required_permissions = SEE

    @extend_schema(operation_id="supplier_accounts_list", responses=dict)
    def get(self, request):
        return Response({"suppliers": supplier_accounts.balances(request.membership.branch_ids())})


class SupplierAccountView(TenantAPIView):
    required_feature = "product_catalogue"
    required_permissions = SEE

    @extend_schema(operation_id="supplier_accounts_one", parameters=[*PERIOD, OpenApiParameter("entity_id", int)], responses=dict)
    def get(self, request, pk):
        s, mine = get_object_or_404(Supplier, pk=pk), request.membership.branch_ids()
        entities = LegalEntity.objects.order_by("id")
        if mine is not None:
            entities = entities.filter(branches__in=mine).distinct()
        entities, asked = list(entities), request.query_params.get("entity_id", "")
        one = next((e for e in entities if str(e.id) == asked), None) if asked else entities[0] if len(entities) == 1 else None
        if asked and one is None:
            raise DomainError(code="entity_unknown")
        branches = mine
        if one:
            own = set(Branch.objects.filter(legal_entity=one).values_list("id", flat=True))
            branches = own if mine is None else own & mine
        return Response({"supplier": {"id": s.id, "code": s.code, "name": s.name, "phone": s.phone, "contact": s.contact, "tax_number": s.tax_number, "address": s.address},
                         "entities": [{"id": e.id, "name_ar": e.name_ar, "name_en": e.name_en} for e in entities],
                         **supplier_accounts.account(s, *_period(request), branches=branches),
                         # one company signs with the supplier, so with several it has to be chosen first
                         "clearance": supplier_accounts.clearance(s, one, branches=mine) if one else None})
