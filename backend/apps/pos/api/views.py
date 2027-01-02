from datetime import date, datetime
from decimal import Decimal

from django.db.models import Q
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_field
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.accounting.services.treasury import FLOAT_SOURCES, UNEXPLAINED, approve_opening, drawer_holds
from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.core.money import qty_number, qty_text
from apps.core.services.infra import again_after_deadlock, idempotent
from apps.pos.models import BadDebt, CashSession, Invoice
from apps.pos.services import sales
from apps.pos.services import cards, shift_rules
from apps.pos.services.approval import approved
from apps.tenancy.api.base import TenantAPIView, branch_for
from apps.tenancy.services.till import switches

AMOUNT = dict(max_digits=18, decimal_places=3)


class SessionOut(serializers.ModelSerializer):
    expected_now = serializers.SerializerMethodField()
    close_due_at = serializers.SerializerMethodField()
    register_name = serializers.CharField(source="register.name", default="", read_only=True)

    class Meta:
        model = CashSession
        fields = ["id", "branch", "register", "register_name", "z_number", "status", "opened_by", "opened_at", "opening_float", "closed_by", "closed_at",
                  "expected_cash", "counted_cash", "denominations", "variance", "variance_status", "variance_approved_by", "notes",
                  "expected_now", "close_due_at", "opening_variance", "opening_status", "float_source", "opening_denominations"]

    def get_expected_now(self, obj) -> str | None:
        """None too for whoever counts this branch's drawer without being told (D-026)."""
        return str(sales.expected_cash(obj)) if obj.status == CashSession.Status.OPEN and not self.context["hidden"] else None

    def get_close_due_at(self, obj) -> datetime | None:
        return shift_rules.due_at(obj.opened_at, obj.branch.closes_at, self.context["every"]) if obj.status == CashSession.Status.OPEN else None


def session_out(request, branch, rows, **kw):
    ctx = {"hidden": shift_rules.hidden_from(request.membership, branch.id), "every": switches(branch.id)["till_shift_end"]}
    return SessionOut(rows, context=ctx, **kw).data


class OpenIn(serializers.Serializer):
    branch_id = serializers.IntegerField()
    opening_float = serializers.DecimalField(**AMOUNT, min_value=0)
    # left out by tills from before this rule: their difference is not refused, it waits for a manager
    float_source = serializers.ChoiceField(choices=[*FLOAT_SOURCES, UNEXPLAINED], required=False, allow_blank=True, default=UNEXPLAINED)
    denominations = serializers.DictField(child=serializers.IntegerField(min_value=0), required=False, default=dict)


class OpeningIn(serializers.Serializer):
    source = serializers.ChoiceField(choices=[*FLOAT_SOURCES, UNEXPLAINED], required=False, allow_blank=True, default="")


class CloseIn(serializers.Serializer):
    counted_cash = serializers.DecimalField(**AMOUNT, min_value=0, required=False, allow_null=True)
    denominations = serializers.DictField(child=serializers.IntegerField(min_value=0), required=False, default=dict)
    notes = serializers.CharField(required=False, allow_blank=True, default="")


# reading the drawer: whoever opens it, approves its difference, or keeps the books (accounting.journal.post); reading only
SEE_DRAWER = ("cash.session.open", "cash.variance.approve", "accounting.journal.post")


class SessionsView(TenantAPIView):
    required_permissions = {"GET": SEE_DRAWER, "POST": "cash.session.open"}

    @extend_schema(parameters=[OpenApiParameter("branch_id", int, required=True)], responses=SessionOut(many=True))
    def get(self, request):
        branch = branch_for(request, request.query_params.get("branch_id"))
        return Response(session_out(request, branch, CashSession.objects.select_related("register", "branch").filter(branch=branch).order_by("-id")[:30], many=True))

    @extend_schema(request=OpenIn, responses={201: SessionOut})
    def post(self, request):
        s = OpenIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        branch = branch_for(request, v["branch_id"])
        session = sales.open_session(branch, v["opening_float"], request.user, source=v["float_source"],
                                     membership=request.membership, denominations=v["denominations"])
        return Response(session_out(request, branch, session), status=status.HTTP_201_CREATED)


class SessionCloseView(TenantAPIView):
    required_permissions = {"POST": "cash.session.open"}

    @extend_schema(request=CloseIn, responses=SessionOut)
    def post(self, request, pk):
        session = get_object_or_404(CashSession.objects.all(), pk=pk)
        branch = branch_for(request, session.branch_id)
        s = CloseIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        with cards.approved(request, branch, "close", needed=cards.on(branch, "till_card_close"), obj=session) as boss:
            done = sales.close_session(session, v.get("counted_cash"), request.user, v["notes"], denominations=v["denominations"],
                                       approved_by=boss.user if boss else None)
        return Response(session_out(request, branch, done))


class SessionReportView(TenantAPIView):
    """The shift report printed at close (and reprintable later): totals, payments, returns, drawer count, per staff."""
    required_permissions = {"GET": SEE_DRAWER}

    @extend_schema(responses=dict)
    def get(self, request, pk):
        from apps.pos.services.shift_report import shift_report
        session = get_object_or_404(CashSession.objects.select_related("branch", "opened_by", "closed_by"), pk=pk)
        branch = branch_for(request, session.branch_id)
        if session.status == CashSession.Status.OPEN and shift_rules.hidden_from(request.membership, branch.id):
            raise DomainError(code="count_first")
        return Response(shift_report(session))


class SessionApproveView(TenantAPIView):
    required_permissions = {"POST": "cash.variance.approve"}

    @extend_schema(request=None, responses=SessionOut)
    def post(self, request, pk):
        session = get_object_or_404(CashSession.objects.all(), pk=pk)
        branch = branch_for(request, session.branch_id)
        return Response(session_out(request, branch, sales.approve_variance(session, request.user, request.membership)))


@extend_schema_field(float)
class QtyField(serializers.Field):
    """2 for two pieces, 1.25 for a kilo and a quarter: a JSON number, as the tills already read it."""
    def __init__(self, **kw):
        super().__init__(read_only=True, **kw)

    def to_representation(self, value):
        return qty_number(value)


class GiftCardIn(serializers.Serializer):
    amount = serializers.DecimalField(**AMOUNT, min_value=Decimal("0.001"))
    code = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")    # a printed card's own number; empty = the system makes one
    expires_on = serializers.DateField(required=False, allow_null=True)
    recipient = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    message = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class DrawerView(TenantAPIView):
    """What must be in the branch's drawer now, open or closed: the cash the next shift starts from."""
    required_permissions = {"GET": SEE_DRAWER}

    @extend_schema(parameters=[OpenApiParameter("branch_id", int, required=True)], responses=dict)
    def get(self, request):
        branch = branch_for(request, request.query_params.get("branch_id"))
        register = till.id if (till := sales._register(branch)) else None
        busy = CashSession.objects.filter(branch=branch, register_id=register, status=CashSession.Status.OPEN).exists()
        hidden = busy and shift_rules.hidden_from(request.membership, branch.id)
        return Response({"held": None if hidden else str(drawer_holds(branch.id, register))})


class SessionApproveOpeningView(TenantAPIView):
    required_permissions = {"POST": "cash.variance.approve"}

    @extend_schema(request=OpeningIn, responses=SessionOut)
    def post(self, request, pk):
        session = get_object_or_404(CashSession.objects.select_related("branch"), pk=pk)
        branch = branch_for(request, session.branch_id)
        s = OpeningIn(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(session_out(request, branch, approve_opening(session, user=request.user, membership=request.membership, source=s.validated_data["source"])))


class SaleLineIn(serializers.Serializer):
    gift_card = GiftCardIn(required=False, allow_null=True)
    service_id = serializers.IntegerField(required=False, allow_null=True)
    product_id = serializers.IntegerField(required=False, allow_null=True)
    package_plan_id = serializers.IntegerField(required=False, allow_null=True)
    redeem_package_id = serializers.IntegerField(required=False, allow_null=True)
    qty = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001"), default="1")   # services and packages: 1 to 50, whole
    unit_id = serializers.IntegerField(required=False, allow_null=True)   # products: the packing it is sold in
    barcode = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")
    discount = serializers.DecimalField(**AMOUNT, min_value=0, default="0")
    staff_id = serializers.IntegerField(required=False, allow_null=True)
    unit_price = serializers.DecimalField(**AMOUNT, min_value=0, required=False, allow_null=True)   # open-price products only
    override_price = serializers.DecimalField(**AMOUNT, min_value=0, required=False, allow_null=True)   # retail POS: needs pos.discount.override or an approval
    serials = serializers.ListField(child=serializers.CharField(max_length=60), required=False, default=list, max_length=500)   # products tracked piece by piece


class SalePaymentIn(serializers.Serializer):
    method = serializers.ChoiceField(choices=["cash", "knet", "transfer", "custom", "store", "gift"])   # gift: the card's code is the reference
    method_id = serializers.IntegerField(required=False, allow_null=True)   # custom: the salon's own method
    amount = serializers.DecimalField(**AMOUNT, min_value=0)
    reference = serializers.CharField(required=False, allow_blank=True, default="", max_length=60)
    # cash that finishes the invoice, where the company rounds cash: how much of `amount` is rounding (1.005 for 1.003 = 0.002)
    rounding = serializers.DecimalField(**AMOUNT, min_value=Decimal("-0.002"), max_value=Decimal("0.002"), required=False, default="0")


class CheckoutIn(serializers.Serializer):
    branch_id = serializers.IntegerField()
    lines = SaleLineIn(many=True, required=False, default=list, max_length=500)
    payments = SalePaymentIn(many=True, required=False, default=list)
    customer_id = serializers.IntegerField(required=False, allow_null=True)
    beneficiary_id = serializers.IntegerField(required=False, allow_null=True)
    appointment_id = serializers.IntegerField(required=False, allow_null=True)
    expected_total = serializers.DecimalField(**AMOUNT, required=False, allow_null=True)
    coupon_code = serializers.CharField(required=False, allow_blank=True, default="", max_length=30)
    redeem_points = serializers.IntegerField(required=False, min_value=0, default=0)
    tip = serializers.DecimalField(**AMOUNT, min_value=0, required=False, default="0")
    tip_staff_id = serializers.IntegerField(required=False, allow_null=True)
    note = serializers.CharField(required=False, allow_blank=True, default="", max_length=300)
    quotation_id = serializers.IntegerField(required=False, allow_null=True)   # its lines and prices are used instead of `lines`
    approval = serializers.CharField(required=False, allow_blank=True, default="", max_length=400)   # from POST /pos/approvals
    age_checked = serializers.BooleanField(required=False, default=False)   # restricted goods: the cashier saw the Civil ID

    def validate_lines(self, lines):
        for ln in lines:
            if sum(1 for k in ("service_id", "product_id", "package_plan_id", "gift_card") if ln.get(k)) != 1:
                raise serializers.ValidationError("each line needs exactly one of service_id, product_id, package_plan_id, gift_card")
        return lines


def cart_of(v, branch, approver=None) -> sales.CheckoutIn:
    """Validated CheckoutIn data as the service takes it."""
    if any(x.get("override_price") is not None for x in v["lines"]) or v.get("quotation_id"):
        from apps.features.services import resolve
        resolve.require(branch.tenant_id, "retail_pos", *(["quotations"] if v.get("quotation_id") else []), branch_id=branch.id)
    return sales.CheckoutIn(
        branch=branch, lines=[sales.LineIn(**x) for x in v["lines"]], payments=[sales.PaymentIn(**x) for x in v["payments"]],
        customer_id=v.get("customer_id"), beneficiary_id=v.get("beneficiary_id"), appointment_id=v.get("appointment_id"),
        expected_total=v.get("expected_total"), coupon_code=v["coupon_code"], redeem_points=v["redeem_points"], tip=v["tip"],
        tip_staff_id=v.get("tip_staff_id"), note=v["note"], quotation_id=v.get("quotation_id"), approver=approver, age_checked=v.get("age_checked", False))


def approval_scope(request, branch) -> dict:
    return dict(permission="pos.discount.override", tenant_id=request.tenant_id, branch_id=branch.id, cashier_id=request.user.id)


class InvoiceLineOut(serializers.Serializer):
    id = serializers.IntegerField()
    kind = serializers.CharField()
    service_id = serializers.IntegerField(allow_null=True)
    product_id = serializers.IntegerField(allow_null=True)
    redeemed_package_id = serializers.IntegerField(allow_null=True)
    staff_id = serializers.IntegerField(allow_null=True)
    name_ar = serializers.CharField()
    name_en = serializers.CharField()
    qty = QtyField()
    quantity = serializers.SerializerMethodField()   # the same, exact, as text
    unit_name = serializers.CharField()
    batches = serializers.ListField(child=serializers.DictField())
    serials = serializers.ListField(child=serializers.DictField())
    bought_back = serializers.SerializerMethodField()    # numbers of its pieces the shop bought again from the customer: nothing more to return
    promotions = serializers.ListField(child=serializers.DictField())
    unit_price = serializers.DecimalField(**AMOUNT)
    discount = serializers.DecimalField(**AMOUNT)
    line_total = serializers.DecimalField(**AMOUNT)
    tax_code = serializers.CharField()
    tax_percent = serializers.DecimalField(max_digits=5, decimal_places=2)
    tax = serializers.DecimalField(**AMOUNT)
    returned = serializers.SerializerMethodField()
    staff_name_ar = serializers.SerializerMethodField()
    staff_name_en = serializers.SerializerMethodField()

    def get_bought_back(self, obj) -> list[str]:
        return list(obj.serial_items.filter(bought_back=True, status="sold").order_by("id").values_list("serial", flat=True)) if obj.serials else []

    def get_staff_name_ar(self, obj) -> str:   # printed on the receipt when the salon turns that on
        return obj.staff.full_name_ar if obj.staff_id else ""

    def get_staff_name_en(self, obj) -> str:
        return (obj.staff.full_name_en or obj.staff.full_name_ar) if obj.staff_id else ""

    def get_quantity(self, obj) -> str:
        return qty_text(obj.qty)

    def get_returned(self, obj) -> str:
        return str(sum((c.amount for c in obj.credit_lines.all()), 0))


class PaymentOut(serializers.Serializer):
    id = serializers.IntegerField()
    direction = serializers.CharField()
    method = serializers.CharField()
    amount = serializers.DecimalField(**AMOUNT)
    rounding = serializers.DecimalField(**AMOUNT)
    reference = serializers.CharField()
    received_at = serializers.DateTimeField()
    credit_note_id = serializers.IntegerField(allow_null=True)
    method_id = serializers.IntegerField(source="custom_method_id", allow_null=True)
    name_ar = serializers.SerializerMethodField()
    name_en = serializers.SerializerMethodField()

    def get_name_ar(self, p) -> str:
        return p.custom_method.name_ar if p.custom_method_id else ""

    def get_name_en(self, p) -> str:
        return (p.custom_method.name_en or p.custom_method.name_ar) if p.custom_method_id else ""


class CreditNoteOut(serializers.Serializer):
    id = serializers.IntegerField()
    number = serializers.CharField()
    reason = serializers.CharField()
    total = serializers.DecimalField(**AMOUNT)
    issued_at = serializers.DateTimeField()
    approved_by_name = serializers.SerializerMethodField()

    def get_approved_by_name(self, obj) -> str:
        return (obj.approved_by.full_name or obj.approved_by.email.split("@")[0]) if obj.approved_by_id else ""


class BadDebtOut(serializers.ModelSerializer):
    left = serializers.SerializerMethodField()
    cancelled = serializers.SerializerMethodField()
    can_cancel = serializers.SerializerMethodField()
    by = serializers.SerializerMethodField()

    class Meta:
        model = BadDebt
        fields = ["id", "number", "amount", "left", "reason", "business_date", "cancelled", "can_cancel", "by"]

    def get_left(self, obj) -> str:
        return str(obj.amount - sum(b.amount for b in obj.backs.all()))

    def get_cancelled(self, obj) -> bool:
        return any(b.kind == "cancelled" for b in obj.backs.all())

    def get_can_cancel(self, obj) -> bool:
        return not obj.backs.all()

    def get_by(self, obj) -> str:
        return obj.created_by.full_name or obj.created_by.email


class InvoiceOut(serializers.ModelSerializer):
    lines = InvoiceLineOut(many=True)
    payments = PaymentOut(many=True)
    credit_notes = CreditNoteOut(many=True)
    bad_debts = BadDebtOut(many=True)
    customer_name = serializers.SerializerMethodField()
    customer_phone = serializers.SerializerMethodField()
    beneficiary_name = serializers.SerializerMethodField()
    issued_by_name = serializers.SerializerMethodField()
    price_approved_by_name = serializers.SerializerMethodField()     # the manager who allowed its prices or discount at the till
    state = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = ["id", "number", "branch", "customer", "customer_name", "customer_phone", "beneficiary", "beneficiary_name",
                  "appointment", "subtotal", "discount_total", "total", "tax_total", "tax_number", "tip", "points_redeemed", "note", "is_credit", "business_date", "issued_at",
                  "issued_by_name", "price_approved_by_name", "lines", "payments", "credit_notes", "bad_debts", "state", "offline_ref", "offline_at"]

    def get_customer_name(self, obj) -> str:
        return obj.customer.full_name if obj.customer_id else ""

    def get_customer_phone(self, obj) -> str:
        return obj.customer.phone if obj.customer_id else ""

    def get_beneficiary_name(self, obj) -> str:
        return obj.beneficiary.full_name if obj.beneficiary_id else ""

    def get_issued_by_name(self, obj) -> str:
        return obj.issued_by.full_name or obj.issued_by.email

    def get_price_approved_by_name(self, obj) -> str:
        u = obj.discount_approved_by
        return (u.full_name or u.email.split("@")[0]) if u and u.id != obj.issued_by_id else ""

    def get_state(self, obj) -> dict:
        return {k: str(v) for k, v in sales.invoice_state(obj).items()}


def _invoices():
    return Invoice.objects.select_related("customer", "beneficiary", "issued_by", "discount_approved_by").prefetch_related(
        "lines__credit_lines", "payments__custom_method", "credit_notes__approved_by", "bad_debts__backs", "bad_debts__created_by")


def _invoice(request, pk):
    inv = get_object_or_404(_invoices(), pk=pk)
    branch_for(request, inv.branch_id)
    return inv


class CheckoutView(TenantAPIView):
    required_permissions = {"POST": "pos.sell"}

    @extend_schema(request=CheckoutIn, responses={201: InvoiceOut})
    @idempotent
    def post(self, request):
        s = CheckoutIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        branch = branch_for(request, v["branch_id"])
        with approved(v["approval"], cart=v, kind="sale", **approval_scope(request, branch)) as (approver, total):
            inv = sales.checkout(cart_of(v if approver is None else {**v, "expected_total": total}, branch, approver), user=request.user, membership=request.membership)
        return Response(InvoiceOut(_invoices().get(id=inv.id)).data, status=status.HTTP_201_CREATED)


class QuoteView(TenantAPIView):
    required_permissions = {"POST": "pos.sell"}

    @extend_schema(request=CheckoutIn, responses=dict)
    def post(self, request):
        s = CheckoutIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        from apps.inventory.api.retail import _sees_cost
        from apps.inventory.services import pricing
        out = sales.quote(cart_of({**v, "payments": [], "appointment_id": None}, branch_for(request, v["branch_id"])))
        if not _sees_cost(request):
            for ln in out["lines"]:
                ln["rule"] = pricing.public(ln["rule"])
        return Response(out)


class InvoicesView(TenantAPIView):
    required_permissions = {"GET": "pos.invoices.view"}

    @extend_schema(parameters=[OpenApiParameter("branch_id", int), OpenApiParameter("date", str), OpenApiParameter("q", str),
                               OpenApiParameter("unpaid", bool)], responses=InvoiceOut(many=True))
    def get(self, request):
        qs = _invoices().order_by("-id")
        if request.query_params.get("branch_id"):
            qs = qs.filter(branch=branch_for(request, request.query_params["branch_id"]))
        else:
            allowed = request.membership.branch_ids()
            if allowed is not None:
                qs = qs.filter(branch_id__in=allowed)
        if q := request.query_params.get("q", "").strip():
            qs = qs.filter(Q(number__icontains=q) | Q(customer__full_name__icontains=q) | Q(customer__phone__contains=q)
                           | Q(offline_ref__istartswith=q))      # OFF-7-12: what the customer's paper says when it was sold without internet
        elif request.query_params.get("unpaid") == "true":
            qs = qs.filter(is_credit=True)
        else:
            day = date.fromisoformat(request.query_params["date"]) if request.query_params.get("date") else business_date()
            qs = qs.filter(business_date=day)
        return Response(InvoiceOut(qs[:200], many=True).data)


class InvoiceDetailView(TenantAPIView):
    required_permissions = {"GET": "pos.invoices.view"}

    @extend_schema(responses=InvoiceOut)
    def get(self, request, pk):
        return Response(InvoiceOut(_invoice(request, pk)).data)


class CollectIn(serializers.Serializer):
    payments = SalePaymentIn(many=True)
    recover = serializers.BooleanField(default=False)      # the money may also pay a part that was written off


class InvoicePaymentsView(TenantAPIView):
    required_permissions = {"POST": "pos.sell"}

    @extend_schema(request=CollectIn, responses={201: InvoiceOut})
    @idempotent
    def post(self, request, pk):
        inv = _invoice(request, pk)
        s = CollectIn(data=request.data)
        s.is_valid(raise_exception=True)
        sales.collect(inv, [sales.PaymentIn(**x) for x in s.validated_data["payments"]], user=request.user, recover=s.validated_data["recover"])
        return Response(InvoiceOut(_invoices().get(id=pk)).data, status=status.HTTP_201_CREATED)


class ReturnLineIn(serializers.Serializer):
    invoice_line_id = serializers.IntegerField()
    amount = serializers.DecimalField(**AMOUNT, min_value=0)
    restock_qty = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=0, default="0")
    serials = serializers.ListField(child=serializers.CharField(max_length=60), required=False, default=list, max_length=500)   # which pieces came back


class CreditNoteIn(serializers.Serializer):
    lines = ReturnLineIn(many=True)
    reason = serializers.CharField(max_length=300)
    refund = SalePaymentIn(required=False, allow_null=True)


class InvoiceCreditNotesView(TenantAPIView):
    required_permissions = {"POST": ("pos.return", "pos.sell")}      # a cashier: with a manager's card

    @extend_schema(request=CreditNoteIn, responses={201: InvoiceOut})
    @idempotent
    def post(self, request, pk):
        inv = _invoice(request, pk)
        s = CreditNoteIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        refund = sales.PaymentIn(**v["refund"]) if v.get("refund") else None
        if refund and refund.method == "cash" and not request.membership.has_perm("pos.sell"):
            raise PermissionDenied("Cash refunds need POS access")
        from contextlib import nullcontext
        from apps.payments.services.refunds import one_at_a_time
        with (cards.approved(request, inv.branch, "return", needed=True, obj=inv, data={"amount": str(sum(x["amount"] for x in v["lines"]))}) as boss,
              one_at_a_time(inv) if refund else nullcontext()):
            sales.credit_note(inv, lines=[(x["invoice_line_id"], x["amount"], x["restock_qty"], x["serials"]) for x in v["lines"]], reason=v["reason"],
                              refund=refund, user=request.user, approved_by=boss.user if boss else None)
        return Response(InvoiceOut(_invoices().get(id=pk)).data, status=status.HTTP_201_CREATED)


class GiveBackIn(serializers.Serializer):
    method = serializers.ChoiceField(choices=["cash", "store", "gift"])
    amount = serializers.DecimalField(**AMOUNT, min_value=0)


class InvoiceRefundsView(TenantAPIView):
    """Give back what an earlier return left owed to the customer."""
    required_permissions = {"POST": "pos.return"}

    @extend_schema(request=GiveBackIn, responses={201: InvoiceOut})
    @idempotent
    def post(self, request, pk):
        from apps.payments.services.refunds import one_at_a_time
        inv = _invoice(request, pk)
        s = GiveBackIn(data=request.data)
        s.is_valid(raise_exception=True)
        if s.validated_data["method"] == "cash" and not request.membership.has_perm("pos.sell"):
            raise PermissionDenied("Cash refunds need POS access")
        with one_at_a_time(inv):
            sales.give_back(inv, user=request.user, **s.validated_data)
        return Response(InvoiceOut(_invoices().get(id=pk)).data, status=status.HTTP_201_CREATED)


# ---------- offline selling (D-013) ----------
class DeviceIn(serializers.Serializer):
    branch_id = serializers.IntegerField()
    name = serializers.CharField(max_length=60)


class DevicesView(TenantAPIView):
    """Register this browser/tablet for offline selling and staff PIN sign-in. The secret is returned once and kept only
    on that device. Only a manager at the till (pos.discount.override: owner, branch manager) registers one: a device
    signs receipts made without internet, so a cashier must not be able to mint their own."""
    required_permissions = {"GET": "pos.invoices.view", "POST": "pos.discount.override"}

    @extend_schema(responses=dict)
    def get(self, request):
        from apps.pos.models import OfflineSale, PosDevice
        from apps.pos.services import offline
        out = []
        for d in PosDevice.objects.select_related("branch").order_by("-id"):
            allowed = request.membership.branch_ids()
            if allowed is not None and d.branch_id not in allowed:
                continue
            out.append({"id": d.id, "name": d.name, "branch_id": d.branch_id, "is_active": d.is_active, "last_sync_at": d.last_sync_at,
                        "received": OfflineSale.objects.filter(device=d).count(), "missing_seq": offline.gaps(d)})
        return Response(out)

    @extend_schema(request=DeviceIn, responses={201: dict})
    def post(self, request):
        from apps.pos.services import offline
        s = DeviceIn(data=request.data)
        s.is_valid(raise_exception=True)
        d = offline.register_device(branch=branch_for(request, s.validated_data["branch_id"]), name=s.validated_data["name"], user=request.user)
        return Response({"id": d.id, "secret": d.secret, "branch_id": d.branch_id, "name": d.name}, status=status.HTTP_201_CREATED)


class OfflineBundleView(TenantAPIView):
    required_permissions = {"GET": "pos.sell"}

    @extend_schema(parameters=[OpenApiParameter("branch_id", int, required=True)], responses=dict)
    def get(self, request):
        from apps.pos.services import offline
        return Response(offline.bundle(branch_for(request, request.query_params.get("branch_id")), request.membership))


class SyncIn(serializers.Serializer):
    device_id = serializers.IntegerField()
    sales = serializers.ListField(child=serializers.DictField(), max_length=200)


def _late_out(x):
    """Cash that reached the server after its drawer was counted, and what that shift's difference still leaves unexplained."""
    late = getattr(x, "late_cash", None)
    if late is None:
        return None
    from apps.pos.services.late_cash import overage_left
    s, left = late.session, overage_left(late.session, but=late)
    return {"amount": str(late.amount), "status": late.status, "session_id": s.id, "closed_at": s.closed_at, "variance": str(s.variance),
            "covered": str(min(left, late.amount))}


def _sale_out(x):
    return {"id": x.id, "uuid": str(x.uuid), "seq": x.seq, "ref": f"OFF-{x.device_id}-{x.seq}", "status": x.status, "flags": x.flags,
            "error": x.error, "invoice_id": x.invoice_id, "invoice_number": x.invoice.number if x.invoice_id else None,
            "created_at": x.created_at_client, "total": x.payload.get("total"), "device": x.device.name, "late_cash": _late_out(x)}


class OfflineSyncView(TenantAPIView):
    """Receive offline receipts in order. Each one is answered separately; resending is safe.
    One without an answer was not taken this time (services/sync_turns.py): the device keeps it and sends it again."""
    required_permissions = {"POST": "pos.sell"}

    @extend_schema(request=SyncIn, responses=dict)
    def post(self, request):
        from django.utils import timezone

        from apps.pos.models import PosDevice
        from apps.pos.services import offline, sync_turns
        s = SyncIn(data=request.data)
        s.is_valid(raise_exception=True)
        device = get_object_or_404(PosDevice.objects.select_related("branch").filter(is_active=True), pk=s.validated_data["device_id"])
        branch_for(request, device.branch_id)
        results = []
        def seq_of(i):
            try:
                return int(i["payload"]["seq"])
            except (KeyError, TypeError, ValueError):
                return 0
        with sync_turns.turn(device.tenant_id) as more:
            for item in sorted(s.validated_data["sales"], key=seq_of):
                if not more():
                    break
                uid = str(item["payload"].get("uuid")) if isinstance(item.get("payload"), dict) else None
                try:
                    sale = again_after_deadlock(lambda: offline.receive(device, item, user=request.user, membership=request.membership))
                    results.append(_sale_out(sale))
                except offline.AttemptRunning:
                    continue      # no answer about this one: the device keeps it and sends it again
                except DomainError as e:
                    results.append({"uuid": uid, "rejected": e.code})
                except (KeyError, ValueError, TypeError, AttributeError, ArithmeticError):   # malformed receipt: refuse it, keep going
                    results.append({"uuid": uid, "rejected": "offline_payload_invalid"})
        if results:
            PosDevice.objects.filter(id=device.id).update(last_sync_at=timezone.now())
        return Response({"results": results})


class OfflineSalesView(TenantAPIView):
    required_permissions = {"GET": "pos.invoices.view"}

    @extend_schema(parameters=[OpenApiParameter("status", str)], responses=dict)
    def get(self, request):
        from apps.pos.models import OfflineSale
        qs = OfflineSale.objects.select_related("device", "invoice", "late_cash__session").order_by("-id")
        if request.query_params.get("status") == "late_cash":     # cash settled after the count, by itself or by a person
            qs = qs.filter(late_cash__isnull=False)
        elif request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        allowed = request.membership.branch_ids()
        if allowed is not None:
            qs = qs.filter(device__branch_id__in=allowed)
        return Response([_sale_out(x) for x in qs[:300]])


class OfflineSaleActionView(TenantAPIView):
    required_permissions = {"POST": "pos.discount.override"}

    @extend_schema(request=None, responses=dict)
    def post(self, request, pk, action):
        from apps.pos.models import OfflineSale
        from apps.pos.services import offline
        sale = get_object_or_404(OfflineSale.objects.select_related("device__branch"), pk=pk)
        branch_for(request, sale.device.branch_id)
        if action == "retry":
            sale = offline.retry(sale, user=request.user, membership=request.membership)
        elif action == "acknowledge":
            sale = offline.acknowledge(sale, user=request.user)
        else:
            raise DomainError(code="bad_action")
        return Response(_sale_out(OfflineSale.objects.select_related("device", "invoice").get(id=sale.id)))


class OfflineCashView(TenantAPIView):
    """A second person accepts that this late sale's cash was in, or missing from, the drawer as it was counted."""
    required_permissions = {"POST": "cash.variance.approve"}

    @extend_schema(operation_id="v1_pos_offline_sale_approve_cash", request=None, responses=dict)
    def post(self, request, pk):
        from apps.pos.models import OfflineSale
        from apps.pos.services import offline
        sale = get_object_or_404(OfflineSale.objects.select_related("device__branch"), pk=pk)
        branch_for(request, sale.device.branch_id)
        offline.approve_cash(sale, user=request.user)
        return Response(_sale_out(OfflineSale.objects.select_related("device", "invoice", "late_cash__session").get(id=sale.id)))


# ---------- the salon's own payment methods ----------

class PaymentMethodSerializer(serializers.ModelSerializer):
    class Meta:
        from apps.pos.models import PaymentMethod
        model = PaymentMethod
        fields = ["id", "name_ar", "name_en", "needs_reference", "is_active", "sort"]


class PaymentMethodsView(TenantAPIView):
    """Every till reads the list, and so does whoever reads a shift report (it names the methods); the owner adds and edits."""
    required_permissions = {"GET": ("pos.sell", *SEE_DRAWER), "POST": "org.manage"}

    @extend_schema(responses=PaymentMethodSerializer(many=True))
    def get(self, request):
        from apps.pos.models import PaymentMethod
        return Response(PaymentMethodSerializer(PaymentMethod.objects.all(), many=True).data)

    @extend_schema(request=PaymentMethodSerializer, responses={201: PaymentMethodSerializer})
    def post(self, request):
        from apps.audit.services.log import record as audit
        s = PaymentMethodSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        m = s.save()
        audit("pos.payment_method_added", tenant_id=request.tenant_id, actor=request.user, obj=m, data={"name": m.name_ar})
        return Response(PaymentMethodSerializer(m).data, status=status.HTTP_201_CREATED)


class PaymentMethodDetailView(TenantAPIView):
    required_permissions = {"PATCH": "org.manage"}

    @extend_schema(request=PaymentMethodSerializer, responses=PaymentMethodSerializer)
    def patch(self, request, pk):
        from apps.audit.services.log import record as audit
        from apps.pos.models import PaymentMethod
        m = get_object_or_404(PaymentMethod.objects.all(), pk=pk)
        s = PaymentMethodSerializer(m, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        audit("pos.payment_method_changed", tenant_id=request.tenant_id, actor=request.user, obj=m, data=dict(request.data))
        return Response(s.data)



# ---------- instalments ----------
class InstallmentsIn(serializers.Serializer):
    parts = serializers.IntegerField(min_value=2, max_value=24, required=False, default=3)
    first_due = serializers.DateField()
    every = serializers.ChoiceField(choices=["month", "2weeks", "week"], default="month")
    amounts = serializers.ListField(child=serializers.DecimalField(max_digits=18, decimal_places=3), required=False, max_length=24)
    note = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


def _plans():
    from apps.pos.models import InstallmentPlan
    return InstallmentPlan.objects.select_related("invoice", "customer", "tenant").prefetch_related("items")


class InvoiceInstallmentsView(TenantAPIView):
    """The invoice's instalment plan: see it, create it (split what is owed), or cancel it (the debt stays)."""
    required_permissions = {"GET": "pos.invoices.view", "POST": "pos.credit_sale", "DELETE": "pos.credit_sale"}

    @extend_schema(responses=dict)
    def get(self, request, pk):
        from apps.pos.services.installments import plan_out
        inv = _invoice(request, pk)
        plan = _plans().filter(invoice=inv).first()
        return Response({"plan": plan_out(plan) if plan else None})

    @extend_schema(request=InstallmentsIn, responses={201: dict})
    @idempotent
    def post(self, request, pk):
        from apps.pos.services import installments
        inv = _invoice(request, pk)
        s = InstallmentsIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        plan = installments.create_plan(inv, user=request.user, parts=v["parts"], first_due=v["first_due"], every=v["every"],
                                        amounts=v.get("amounts"), note=v["note"])
        return Response(installments.plan_out(_plans().get(id=plan.id)), status=status.HTTP_201_CREATED)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        from apps.pos.services import installments
        installments.cancel_plan(_invoice(request, pk), user=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class InstallmentsView(TenantAPIView):
    """Who owes what and when: late first, then the next due. ?show=late|open|all, optional branch_id."""
    required_permissions = {"GET": "pos.invoices.view"}

    @extend_schema(parameters=[OpenApiParameter("show", str), OpenApiParameter("branch_id", int)], responses=dict)
    def get(self, request):
        from apps.pos.services.installments import plan_out
        qs = _plans().order_by("-id")
        mine = request.membership.branch_ids()
        if mine is not None:
            qs = qs.filter(invoice__branch_id__in=mine)
        if request.query_params.get("branch_id"):
            qs = qs.filter(invoice__branch=branch_for(request, request.query_params["branch_id"]))
        show = request.query_params.get("show", "open")
        rows = [plan_out(p) for p in qs[:500]]
        if show == "late":
            rows = [r for r in rows if r["late"] != "0.000"]
        elif show == "open":
            rows = [r for r in rows if r["next"]]
        rows.sort(key=lambda r: (r["late"] == "0.000", r["next"]["due_date"] if r["next"] else "9999"))
        return Response(rows)


class InstallmentRemindView(TenantAPIView):
    """Send the reminder for the next open part now, from the salon's WhatsApp."""
    required_permissions = {"POST": "pos.invoices.view"}
    throttle_scope = "send"
    from apps.core.throttling import AtomicScopedRateThrottle as _T
    throttle_classes = [_T]

    @extend_schema(request=None, responses=dict)
    def post(self, request, pk):
        from apps.identity.services.second_factor import mask
        from apps.notifications import whatsapp
        from apps.notifications.auto import installment_text
        from apps.pos.services.installments import schedule
        plan = get_object_or_404(_plans(), pk=pk)
        branch_for(request, plan.invoice.branch_id)
        row = next((r for r in schedule(plan) if r.left > 0), None)
        if row is None:
            raise DomainError(code="installments_all_paid")
        if not plan.customer.whatsapp_opt_in:
            raise DomainError(code="whatsapp_opted_out")
        text, kind = installment_text(plan, row)
        whatsapp.send_text(plan.customer.phone, text, kind=kind, preview=f"installment {plan.invoice.number} #{row.seq}")
        return Response({"sent": True, "to": mask(plan.customer.phone), "text": text})
