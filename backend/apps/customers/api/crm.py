"""The customer's file: account, addresses, consent, duplicates, segments."""
from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Count, Max, Sum
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.audit.services.log import record as audit
from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.core.services.infra import idempotent
from apps.customers.api.views import CustomerSerializer
from apps.customers.models import Customer, CustomerAddress, CustomerGroup, CustomerSegment
from apps.customers.services import crm, groups
from apps.inventory.api.retail import paged
from apps.pos.api.views import SalePaymentIn
from apps.pos.services import receivables, sales
from apps.tenancy.api.base import TenantAPIView, branch_for

MONEY = dict(max_digits=18, decimal_places=3, min_value=0)


def _customer(pk):
    return get_object_or_404(Customer.objects.select_related("group", "merged_into"), pk=pk).current


class CreditIn(serializers.Serializer):
    credit_limit = serializers.DecimalField(**MONEY, allow_null=True, required=False)
    payment_days = serializers.IntegerField(min_value=0, max_value=365, allow_null=True, required=False)


class AccountView(TenantAPIView):
    """What the customer owes, by how late it is, and the limit."""
    required_feature = "credit_limits"
    required_permissions = {"GET": "customers.view", "PATCH": "customers.credit"}

    def _out(self, c):
        return Response(receivables.summary(c, self.request.membership.branch_ids()) | {"own_limit": None if c.credit_limit is None else str(c.credit_limit), "own_days": c.payment_days})

    @extend_schema(responses=dict)
    def get(self, request, pk):
        return self._out(_customer(pk))

    @extend_schema(request=CreditIn, responses=dict)
    def patch(self, request, pk):
        s = CreditIn(data=request.data)
        s.is_valid(raise_exception=True)
        c = _customer(pk)
        with transaction.atomic():
            c = Customer.objects.select_for_update().get(id=c.id)
            before = {"limit": str(c.credit_limit), "days": c.payment_days}
            for k, v in s.validated_data.items():
                setattr(c, k, v)
            c.save(update_fields=list(s.validated_data) or None)
            audit("customer.credit_terms", tenant_id=c.tenant_id, actor=request.user, obj=c, data={"before": before, "after": {"limit": str(c.credit_limit), "days": c.payment_days}})
        return self._out(c)


class StatementView(TenantAPIView):
    required_feature = "credit_limits"
    required_permissions = {"GET": "customers.view"}

    @extend_schema(parameters=[OpenApiParameter("from", str), OpenApiParameter("to", str)], responses=dict)
    def get(self, request, pk):
        from apps.pos.api.report_views import _range
        c = _customer(pk)
        return Response(receivables.statement(c, *_range(request), request.membership.branch_ids()) | {"customer": {"id": c.id, "name": c.full_name, "phone": c.phone, "company": c.company_name}})


class AccountPaymentIn(SalePaymentIn):
    branch_id = serializers.IntegerField()


class AccountPaymentView(TenantAPIView):
    """One amount against everything the customer owes this company, oldest first."""
    required_feature = "credit_limits"
    required_permissions = {"POST": "pos.sell"}

    @extend_schema(request=AccountPaymentIn, responses={201: dict})
    @idempotent
    def post(self, request, pk):
        s = AccountPaymentIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = dict(s.validated_data)
        branch = branch_for(request, v.pop("branch_id"))
        return Response({"paid": receivables.pay_account(_customer(pk), branch, sales.PaymentIn(**v), user=request.user)}, status=status.HTTP_201_CREATED)


class HistoryView(TenantAPIView):
    """What the customer bought: totals, the goods they take most, and the invoices."""
    required_feature = "customer_groups"
    required_permissions = {"GET": "customers.view"}

    @extend_schema(parameters=[OpenApiParameter("page", int)], responses=dict)
    def get(self, request, pk):
        from apps.pos.models import CreditNote, Invoice, InvoiceLine
        ids = _customer(pk).all_ids
        inv, back = Invoice.objects.filter(customer_id__in=ids), CreditNote.objects.filter(invoice__customer_id__in=ids)
        allowed = request.membership.branch_ids()
        if allowed is not None:
            inv, back = inv.filter(branch_id__in=allowed), back.filter(invoice__branch_id__in=allowed)
        agg = inv.aggregate(n=Count("id"), s=Sum("total"), last=Max("business_date"))
        returned = back.aggregate(s=Sum("total"))["s"] or 0
        r = paged(request, inv.select_related("branch").order_by("-id"), lambda i: {"id": i.id, "number": i.number, "date": i.business_date, "branch": i.branch.name_ar,
                                                                                    "total": str(i.total), "discount": str(i.discount_total), "is_credit": i.is_credit})
        top = InvoiceLine.objects.filter(invoice__in=inv, product__isnull=False).values("product_id", "name_ar", "name_en").annotate(times=Count("invoice", distinct=True), s=Sum("line_total")).order_by("-times", "-s")[:10]
        r |= {"visits": agg["n"], "spent": str((agg["s"] or 0) - returned or "0.000"), "returned": str(returned or "0.000"), "last": agg["last"],
                   "top": [{"product_id": t["product_id"], "name_ar": t["name_ar"], "name_en": t["name_en"], "times": t["times"], "total": str(t["s"])} for t in top]}
        return Response(r)


class AddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomerAddress
        fields = ["id", "label", "details", "phone", "is_default"]


def _default(address):
    CustomerAddress.objects.filter(customer=address.customer_id, is_default=True).exclude(id=address.id).update(is_default=False)


class AddressesView(TenantAPIView):
    required_feature = "customer_groups"
    required_permissions = {"GET": "customers.view", "POST": "customers.manage"}

    @extend_schema(operation_id="customer_addresses", responses=AddressSerializer(many=True))
    def get(self, request, pk):
        return Response(AddressSerializer(_customer(pk).addresses.order_by("-is_default", "id"), many=True).data)

    @extend_schema(request=AddressSerializer, responses={201: AddressSerializer})
    def post(self, request, pk):
        c = _customer(pk)
        s = AddressSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        with transaction.atomic():
            if s.validated_data.get("is_default"):
                c.addresses.filter(is_default=True).update(is_default=False)
            a = s.save(customer=c)
        return Response(AddressSerializer(a).data, status=status.HTTP_201_CREATED)


class AddressView(TenantAPIView):
    required_feature = "customer_groups"
    required_permissions = {"PATCH": "customers.manage", "DELETE": "customers.manage"}

    @extend_schema(request=AddressSerializer, responses=AddressSerializer)
    def patch(self, request, pk):
        a = get_object_or_404(CustomerAddress.objects.all(), pk=pk)
        s = AddressSerializer(a, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        with transaction.atomic():
            if s.validated_data.get("is_default"):
                _default(a)
            a = s.save()
        return Response(AddressSerializer(a).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        get_object_or_404(CustomerAddress.objects.all(), pk=pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ConsentsView(TenantAPIView):
    required_feature = "customer_groups"
    required_permissions = {"GET": "customers.view"}

    @extend_schema(responses=dict)
    def get(self, request, pk):
        return Response([{"channel": e.channel, "given": e.given, "source": e.source, "at": e.at, "by": (e.recorded_by.full_name or e.recorded_by.email) if e.recorded_by_id else ""}
                         for e in _customer(pk).consents.select_related("recorded_by").order_by("-id")[:100]])


class DuplicatesView(TenantAPIView):
    required_feature = "customer_groups"
    required_permissions = {"GET": "customers.merge"}

    @extend_schema(responses=dict)
    def get(self, request):
        return Response(crm.duplicates())


class MergeIn(serializers.Serializer):
    other_id = serializers.IntegerField()       # the one that disappears
    reason = serializers.CharField(max_length=300)


class MergeView(TenantAPIView):
    required_feature = "customer_groups"
    required_permissions = {"POST": "customers.merge"}

    @extend_schema(request=MergeIn, responses={201: CustomerSerializer})
    @idempotent
    def post(self, request, pk):
        s = MergeIn(data=request.data)
        s.is_valid(raise_exception=True)
        keep, drop = (get_object_or_404(Customer.objects.all(), pk=x) for x in (pk, s.validated_data["other_id"]))
        moves = any(getattr(keep, f) is None and getattr(drop, f) is not None for f in ("credit_limit", "payment_days")) or (keep.group_id is None and groups.has_credit(drop.group))
        if moves and not request.membership.has_perm("customers.credit"):
            raise PermissionDenied("Missing permission: customers.credit")        # the credit terms would come along
        return Response(CustomerSerializer(crm.merge(keep, drop, reason=s.validated_data["reason"], user=request.user)).data, status=status.HTTP_201_CREATED)


class RulesIn(serializers.Serializer):
    groups = serializers.ListField(child=serializers.IntegerField(), required=False, max_length=100)
    kind = serializers.ChoiceField(choices=Customer.Kind.choices, required=False, allow_blank=True)
    tags = serializers.ListField(child=serializers.CharField(max_length=30), required=False, max_length=10)
    min_spent = serializers.DecimalField(**MONEY, required=False, allow_null=True, coerce_to_string=True)
    min_visits = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    within_days = serializers.IntegerField(min_value=1, max_value=3650, required=False, allow_null=True)
    away_days = serializers.IntegerField(min_value=1, max_value=3650, required=False, allow_null=True)
    marketing = serializers.BooleanField(required=False)

    def validate_groups(self, v):
        return list(CustomerGroup.objects.filter(id__in=v).values_list("id", flat=True))


class SegmentSerializer(serializers.ModelSerializer):
    rules = RulesIn()

    class Meta:
        model = CustomerSegment
        fields = ["id", "name", "rules"]

    def validate_rules(self, v):
        return {k: str(x) if k == "min_spent" else x for k, x in v.items() if x not in (None, "", [], False)}


def _save_segment(s):
    try:
        with transaction.atomic():
            return s.save()
    except IntegrityError:
        raise DomainError(code="name_exists")


class SegmentsView(TenantAPIView):
    required_feature = "customer_groups"
    required_permissions = {"GET": "customers.view", "POST": "marketing.manage"}

    @extend_schema(operation_id="customer_segments", responses=SegmentSerializer(many=True))
    def get(self, request):
        return Response([SegmentSerializer(x).data | {"count": crm.segment(x.rules).count()} for x in CustomerSegment.objects.order_by("name")])

    @extend_schema(request=SegmentSerializer, responses={201: SegmentSerializer})
    def post(self, request):
        s = SegmentSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(SegmentSerializer(_save_segment(s)).data, status=status.HTTP_201_CREATED)


class SegmentView(TenantAPIView):
    required_feature = "customer_groups"
    required_permissions = {"GET": "customers.view", "PATCH": "marketing.manage", "DELETE": "marketing.manage"}

    @extend_schema(operation_id="customer_segment", parameters=[OpenApiParameter("page", int)], responses=dict)
    def get(self, request, pk):
        """Who is in it now."""
        x = get_object_or_404(CustomerSegment.objects.all(), pk=pk)
        return Response(paged(request, crm.segment(x.rules), lambda c: {"id": c.id, "full_name": c.full_name, "phone": c.phone, "marketing_opt_in": c.marketing_opt_in}))

    @extend_schema(request=SegmentSerializer, responses=SegmentSerializer)
    def patch(self, request, pk):
        s = SegmentSerializer(get_object_or_404(CustomerSegment.objects.all(), pk=pk), data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        return Response(SegmentSerializer(_save_segment(s)).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        get_object_or_404(CustomerSegment.objects.all(), pk=pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class DebtorsView(TenantAPIView):
    """Everyone who owes, the most first."""
    required_feature = "credit_limits"
    required_permissions = {"GET": "customers.credit"}

    @extend_schema(responses=dict)
    def get(self, request):
        from apps.pos.models import Invoice
        rows, today = {}, business_date()
        mine = request.membership.branch_ids()
        qs = receivables.with_balance(Invoice.objects.filter(is_credit=True, customer__isnull=False, **({} if mine is None else {"branch_id__in": mine}))).filter(due__gt=0).select_related("customer__group", "customer__merged_into__group")
        for inv in qs:
            rows.setdefault(inv.customer.current, []).append(inv)
        out = []
        for c, invs in rows.items():
            t, total = receivables.terms(c), sum(i.due for i in invs)
            out.append({"id": c.id, "name": c.full_name, "phone": c.phone, "owed": str(total), "limit": None if t["limit"] is None else str(t["limit"]), "invoices": len(invs),
                        "oldest": min(i.business_date for i in invs), "late": str(sum((i.due for i in invs if i.business_date + timedelta(days=t["days"]) < today), 0) or "0.000"),
                        "aging": receivables.aging(invs, t["days"], today)})
        return Response(sorted(out, key=lambda r: Decimal(r["owed"]), reverse=True))
