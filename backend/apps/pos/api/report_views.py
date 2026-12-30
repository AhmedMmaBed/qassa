"""Reports (branch and company), salon settings and data export."""
import csv
import io
from datetime import date
from decimal import Decimal

from django.http import HttpResponse
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.pos.services import reports
from apps.tenancy.api.till import till_field
from apps.tenancy.api.base import TenantAPIView, branch_for


_NUMBER = __import__("re").compile(r"^[+-]?[\d.]+$")


class _SafeCsv:
    """Text a spreadsheet would run as a formula (=, +, -, @ at the start) gets a leading apostrophe. Numbers and phones stay as they are."""
    def __init__(self, w):
        self.w = w

    def writerow(self, row):
        self.w.writerow([("'" + x) if isinstance(x, str) and x[:1] in ("=", "+", "-", "@", "\t", "\r") and not _NUMBER.match(x) else x
                         for x in row])


def _range(request):
    try:
        d_to = date.fromisoformat(request.query_params.get("to") or business_date().isoformat())
        d_from = date.fromisoformat(request.query_params.get("from") or d_to.replace(day=1).isoformat())
    except ValueError:
        raise DomainError(code="bad_dates")
    if d_from > d_to or (d_to - d_from).days > 366:
        raise DomainError(code="date_out_of_range")
    return d_from, d_to


def _scope(request):
    """A branch (if asked, and allowed), else every branch the member can see."""
    if request.query_params.get("branch_id"):
        return [branch_for(request, request.query_params["branch_id"]).id]
    allowed = request.membership.branch_ids()
    return None if allowed is None else sorted(allowed)


class SalesReportView(TenantAPIView):
    required_permissions = {"GET": "pos.invoices.view"}

    @extend_schema(parameters=[OpenApiParameter("from", str), OpenApiParameter("to", str), OpenApiParameter("branch_id", int)], responses=dict)
    def get(self, request):
        d_from, d_to = _range(request)
        return Response(reports.sales(d_from=d_from, d_to=d_to, branch_ids=_scope(request),
                                      show_cost=request.membership.has_perm("report.view.cost_profit")))


class BranchesReportView(TenantAPIView):
    required_permissions = {"GET": "pos.invoices.view"}

    @extend_schema(responses=dict)
    def get(self, request):
        today = business_date()
        return Response(reports.branches(today=today, month_start=today.replace(day=1), branch_ids=_scope(request)))


class SalonSettingsSerializer(serializers.Serializer):
    training = serializers.BooleanField(source="tenant.training", read_only=True)   # changed only by going live
    receipt_header_ar = serializers.CharField(max_length=300, required=False, allow_blank=True, trim_whitespace=False)
    receipt_header_en = serializers.CharField(max_length=300, required=False, allow_blank=True, trim_whitespace=False)
    receipt_footer_ar = serializers.CharField(max_length=300, required=False, allow_blank=True, trim_whitespace=False)
    receipt_footer_en = serializers.CharField(max_length=300, required=False, allow_blank=True, trim_whitespace=False)
    commercial_registration = serializers.CharField(max_length=40, required=False, allow_blank=True)
    show_staff_on_receipt = serializers.BooleanField(required=False)
    show_customer_on_receipt = serializers.BooleanField(required=False)
    show_payments_on_receipt = serializers.BooleanField(required=False)
    staff_assignment = serializers.ChoiceField(choices=["line", "invoice"], required=False)
    knet_reference = serializers.BooleanField(required=False)
    cash_rounding = serializers.BooleanField(required=False)
    till_keep_cart = serializers.BooleanField(required=False)
    till_quick_cash = serializers.BooleanField(required=False)
    till_one_press = serializers.BooleanField(required=False)
    till_auto_print = serializers.BooleanField(required=False)
    till_together = serializers.BooleanField(required=False)
    till_card = serializers.BooleanField(required=False)
    till_card_pin = serializers.BooleanField(required=False)
    till_card_void = serializers.BooleanField(required=False)
    till_card_close = serializers.BooleanField(required=False)
    till_shift_end = till_field("till_shift_end")
    till_blind_count = till_field("till_blind_count")
    till_variance_limit = till_field("till_variance_limit")
    transfer_limit = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0, required=False, allow_null=True)
    phone_country_code = serializers.RegexField(r"^[1-9]\d{0,3}$", required=False)
    cash_limit = serializers.SerializerMethodField()   # set by the platform for every salon; a shop follows cash_rules of its branch

    def get_cash_limit(self, obj) -> str:
        from apps.pos.services.sales import cash_limit
        return "0.000" if self.context.get("retail") else str(cash_limit())


def _shop(request) -> dict:
    return {"retail": request.membership.tenant.default_business_type == "retail"}


class SalonSettingsView(TenantAPIView):
    """Receipt texts. Read by every till; changed by the owner / operations."""
    required_permissions = {"GET": "pos.sell", "PATCH": "org.manage"}

    @extend_schema(parameters=[OpenApiParameter("branch_id", int, description="The till switches as they are in this branch")], responses=SalonSettingsSerializer)
    def get(self, request):
        from apps.tenancy.models import SalonSettings
        from apps.tenancy.services import till
        obj = SalonSettings.objects.get_or_create(tenant_id=request.tenant_id)[0]
        here = till.switches(branch_for(request, request.query_params["branch_id"]).id) if "branch_id" in request.query_params else {}
        return Response({**SalonSettingsSerializer(obj, context=_shop(request)).data, **here})

    @extend_schema(request=SalonSettingsSerializer, responses=SalonSettingsSerializer)
    def patch(self, request):
        from apps.audit.services.log import record as audit
        from apps.tenancy.api.till import whole_company
        from apps.tenancy.models import SalonSettings
        from apps.tenancy.services import till
        s = SalonSettingsSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        obj = SalonSettings.objects.get_or_create(tenant_id=request.tenant_id)[0]
        if any((k in till.SWITCHES or k == "cash_rounding") and getattr(obj, k) != v for k, v in s.validated_data.items()):
            whole_company(request)          # these hold in every branch (a till switch: in each that did not decide for itself)
        for k, v in s.validated_data.items():
            setattr(obj, k, v)
        obj.save(update_fields=list(s.validated_data))      # only what was sent: someone else may be changing another setting now
        audit("org.salon_settings", tenant_id=request.tenant_id, actor=request.user, obj=obj,
              data={k: str(v) if isinstance(v, Decimal) else v for k, v in s.validated_data.items()})
        return Response(SalonSettingsSerializer(obj, context=_shop(request)).data)


class ExportView(TenantAPIView):
    """CSV (UTF-8 with BOM, opens in Excel) of the company's customers or invoices. Audited."""
    required_permissions = {"GET": "data.export"}

    @extend_schema(parameters=[OpenApiParameter("from", str), OpenApiParameter("to", str)], responses={200: bytes})
    def get(self, request, kind):
        from apps.audit.services.log import record as audit
        buf = io.StringIO()
        w = _SafeCsv(csv.writer(buf))
        if kind == "customers":
            from apps.customers.models import Customer
            w.writerow(["id", "name", "phone", "email", "language", "whatsapp_opt_in", "marketing_opt_in", "beneficiaries", "created_at"])
            for c in Customer.objects.prefetch_related("beneficiaries").order_by("id"):
                w.writerow([c.id, c.full_name, c.phone, c.email, c.preferred_language, c.whatsapp_opt_in, c.marketing_opt_in,
                            " | ".join(b.full_name for b in c.beneficiaries.all()), c.created_at.isoformat()])
        elif kind == "invoices":
            from apps.pos.models import Invoice
            d_from, d_to = _range(request)
            w.writerow(["number", "date", "branch", "customer", "subtotal", "discount", "total", "tip", "credit", "offline_ref"])
            qs = Invoice.objects.filter(business_date__gte=d_from, business_date__lte=d_to).select_related("branch", "customer").order_by("id")
            allowed = request.membership.branch_ids()
            if allowed is not None:
                qs = qs.filter(branch_id__in=allowed)
            for i in qs:
                w.writerow([i.number, i.business_date.isoformat(), i.branch.name_ar, i.customer.full_name if i.customer_id else "",
                            i.subtotal, i.discount_total, i.total, i.tip, i.is_credit, i.offline_ref])
        else:
            raise DomainError(code="bad_action")
        audit("data.exported", tenant_id=request.tenant_id, actor=request.user, data={"kind": kind})
        resp = HttpResponse("﻿" + buf.getvalue(), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="qassa-{kind}.csv"'
        return resp
