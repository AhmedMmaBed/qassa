"""The retail till: registers, cash moves, held carts, quotations, exchanges, approvals by PIN and store credit.
Everything here belongs to a retail feature; checkout itself is shared with the salon till."""
import json

from django.db import IntegrityError, transaction
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.audit.services.log import record as audit
from apps.core.dates import business_date
from apps.core.errors import ConflictError, DomainError
from apps.core.services.infra import idempotent
from apps.core.throttling import AtomicScopedRateThrottle
from apps.customers.models import Customer
from apps.platform.services.limits import check_limit
from apps.pos.api import views as pos
from apps.pos.models import CashSession, HeldSale, Quotation, Register
from apps.pos.services import approval, cards, quotations, sales, store_credit
from apps.tenancy.api.base import TenantAPIView, branch_for
from apps.tenancy.models import Membership

BRANCH = OpenApiParameter("branch_id", int, required=True)


# ---------- registers ----------
class RegisterSerializer(serializers.ModelSerializer):
    open = serializers.SerializerMethodField()

    class Meta:
        model = Register
        fields = ["id", "branch", "name", "is_active", "open"]
        read_only_fields = ["branch"]

    def get_open(self, obj) -> bool:
        return obj.sessions.filter(status=CashSession.Status.OPEN).exists()


class TillRegisterIn(serializers.Serializer):
    branch_id = serializers.IntegerField()
    name = serializers.CharField(max_length=60)


class RegistersView(TenantAPIView):
    required_feature = "registers"
    required_permissions = {"GET": "pos.sell", "POST": "org.manage"}

    @extend_schema(parameters=[BRANCH], responses=RegisterSerializer(many=True))
    def get(self, request):
        return Response(RegisterSerializer(Register.objects.filter(branch=branch_for(request, request.query_params.get("branch_id"))), many=True).data)

    @extend_schema(request=TillRegisterIn, responses={201: RegisterSerializer})
    def post(self, request):
        s = TillRegisterIn(data=request.data)
        s.is_valid(raise_exception=True)
        branch = branch_for(request, s.validated_data["branch_id"])
        try:
            with transaction.atomic():
                check_limit(request.tenant_id, "registers", lambda: Register.objects.filter(is_active=True).count())
                r = Register.objects.create(branch=branch, name=s.validated_data["name"].strip())
                audit("pos.register_added", tenant_id=r.tenant_id, actor=request.user, obj=r, data={"name": r.name})
        except IntegrityError:
            raise DomainError(code="name_exists")
        return Response(RegisterSerializer(r).data, status=status.HTTP_201_CREATED)


class RegisterView(TenantAPIView):
    required_feature = "registers"
    required_permissions = {"PATCH": "org.manage"}

    @extend_schema(request=RegisterSerializer, responses=RegisterSerializer)
    def patch(self, request, pk):
        r = get_object_or_404(Register.objects.all(), pk=pk)
        branch_for(request, r.branch_id)
        s = RegisterSerializer(r, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        off = s.validated_data.get("is_active") is False
        if off and r.sessions.filter(status=CashSession.Status.OPEN).exists():
            raise DomainError(code="register_has_open_session")
        try:
            with transaction.atomic():
                if s.validated_data.get("is_active") and not r.is_active:
                    check_limit(request.tenant_id, "registers", lambda: Register.objects.filter(is_active=True).count())
                s.save()
                audit("pos.register_changed", tenant_id=r.tenant_id, actor=request.user, obj=r, data=dict(s.validated_data))
        except IntegrityError:
            raise DomainError(code="name_exists")
        return Response(s.data)


# ---------- held carts ----------
class HeldSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(source="created_by.full_name", read_only=True)

    class Meta:
        model = HeldSale
        fields = ["id", "label", "cart", "total", "created_by_name", "created_at"]
        read_only_fields = ["created_at"]

    def validate_cart(self, cart):
        if not isinstance(cart, dict) or not isinstance(cart.get("lines"), list) or not cart["lines"] or len(json.dumps(cart)) > 100_000:
            raise serializers.ValidationError("a cart with lines is expected")
        return cart


class HeldSalesView(TenantAPIView):
    required_feature = "held_sales"
    required_permissions = {"GET": "pos.sell", "POST": "pos.sell"}

    @extend_schema(parameters=[BRANCH], responses=HeldSerializer(many=True))
    def get(self, request):
        branch = branch_for(request, request.query_params.get("branch_id"))
        return Response(HeldSerializer(HeldSale.objects.select_related("created_by").filter(branch=branch, status=HeldSale.Status.HELD).order_by("-id")[:100],
                                       many=True).data)

    @extend_schema(parameters=[BRANCH], request=HeldSerializer, responses={201: HeldSerializer})
    @idempotent
    def post(self, request):
        branch = branch_for(request, request.query_params.get("branch_id"))
        s = HeldSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        if HeldSale.objects.filter(branch=branch, status=HeldSale.Status.HELD).count() >= 100:
            raise DomainError(code="held_too_many")
        return Response(HeldSerializer(s.save(branch=branch, created_by=request.user)).data, status=status.HTTP_201_CREATED)


class HeldSaleView(TenantAPIView):
    """Take a held cart back (`resume`) or throw it away (`cancel`). Whoever comes first gets it; the second till is told."""
    required_feature = "held_sales"
    required_permissions = {"POST": "pos.sell"}

    @extend_schema(operation_id="pos_held_action", request=None, responses=HeldSerializer)
    def post(self, request, pk, action):
        h = get_object_or_404(HeldSale.objects.select_related("created_by"), pk=pk)
        branch = branch_for(request, h.branch_id)
        to = {"resume": HeldSale.Status.RESUMED, "cancel": HeldSale.Status.CANCELLED}.get(action)
        if to is None:
            raise DomainError(code="bad_action")
        with cards.approved(request, branch, "void", needed=action == "cancel" and cards.on(branch, "till_card_void"), obj=h, data={"total": str(h.total)}):
            if not HeldSale.objects.filter(id=h.id, status=HeldSale.Status.HELD).update(status=to, ended_by=request.user, ended_at=timezone.now()):
                raise ConflictError(code="held_taken")
        if action == "cancel":
            audit("pos.held_cancelled", tenant_id=h.tenant_id, actor=request.user, obj=h, data={"label": h.label, "total": str(h.total)})
        return Response(HeldSerializer(h).data)


# ---------- quotations ----------
class QuotationSerializer(serializers.ModelSerializer):
    customer_name = serializers.SerializerMethodField()
    customer_phone = serializers.CharField(source="customer.phone", default="", read_only=True)
    invoice_number = serializers.CharField(source="invoice.number", default="", read_only=True)
    created_by_name = serializers.CharField(source="created_by.full_name", read_only=True)
    expired = serializers.SerializerMethodField()

    class Meta:
        model = Quotation
        fields = ["id", "number", "branch", "customer", "customer_name", "customer_phone", "note", "valid_until", "expired", "lines", "subtotal", "discount_total",
                  "total", "status", "invoice", "invoice_number", "created_by_name", "created_at"]

    def get_customer_name(self, obj) -> str:
        return obj.customer.full_name if obj.customer_id else obj.customer_name

    def get_expired(self, obj) -> bool:
        return obj.status == Quotation.Status.OPEN and obj.valid_until < business_date()


class QuotationIn(pos.CheckoutIn):
    valid_days = serializers.IntegerField(min_value=1, max_value=365, default=7)
    customer_name = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")


def _quotations():
    return Quotation.objects.select_related("customer", "invoice", "created_by")


class QuotationsView(TenantAPIView):
    required_feature = "quotations"
    required_permissions = {"GET": "pos.sell", "POST": "pos.sell"}

    @extend_schema(parameters=[BRANCH, OpenApiParameter("status", str), OpenApiParameter("q", str)], responses=QuotationSerializer(many=True))
    def get(self, request):
        from django.db.models import Q
        qs = _quotations().filter(branch=branch_for(request, request.query_params.get("branch_id"))).order_by("-id")
        if st := request.query_params.get("status"):
            qs = qs.filter(status=st)
        if q := request.query_params.get("q", "").strip():
            qs = qs.filter(Q(number__icontains=q) | Q(customer__full_name__icontains=q) | Q(customer__phone__contains=q) | Q(customer_name__icontains=q))
        return Response(QuotationSerializer(qs[:200], many=True).data)

    @extend_schema(request=QuotationIn, responses={201: QuotationSerializer})
    @idempotent
    def post(self, request):
        s = QuotationIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        branch = branch_for(request, v["branch_id"])
        with approval.approved(v["approval"], cart=v, kind="quotation", **pos.approval_scope(request, branch)) as (approver, _):
            q = quotations.create(pos.cart_of({**v, "quotation_id": None}, branch, approver), valid_days=v["valid_days"], customer_name=v["customer_name"],
                                  user=request.user, membership=request.membership)
        return Response(QuotationSerializer(_quotations().get(id=q.id)).data, status=status.HTTP_201_CREATED)


class QuotationView(TenantAPIView):
    required_feature = "quotations"
    required_permissions = {"GET": "pos.sell", "DELETE": "pos.sell"}

    def _get(self, request, pk):
        q = get_object_or_404(_quotations(), pk=pk)
        branch_for(request, q.branch_id)
        return q

    @extend_schema(responses=QuotationSerializer)
    def get(self, request, pk):
        return Response(QuotationSerializer(self._get(request, pk)).data)

    @extend_schema(responses=QuotationSerializer)
    def delete(self, request, pk):
        return Response(QuotationSerializer(quotations.cancel(self._get(request, pk), request.user)).data)


# ---------- exchange ----------
class ExchangeIn(serializers.Serializer):
    returns = pos.ReturnLineIn(many=True, allow_empty=False)
    reason = serializers.CharField(max_length=300)
    cart = pos.CheckoutIn()
    leftover = serializers.ChoiceField(choices=["cash", "store"], default="cash")


class ExchangeView(TenantAPIView):
    required_feature = "exchanges"
    required_permissions = {"POST": ("pos.return", "pos.sell")}      # a cashier: with a manager's card

    @extend_schema(request=ExchangeIn, responses={201: pos.InvoiceOut})
    @idempotent
    def post(self, request, pk):
        from rest_framework.exceptions import PermissionDenied
        from apps.payments.services.refunds import one_at_a_time
        inv = pos._invoice(request, pk)
        s = ExchangeIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        if not request.membership.has_perm("pos.sell"):
            raise PermissionDenied("Missing permission: pos.sell")
        branch = branch_for(request, v["cart"]["branch_id"])
        cart = {**v["cart"], "customer_id": v["cart"].get("customer_id") or inv.customer_id}
        with approval.approved(v["cart"]["approval"], cart=v["cart"], kind="sale", **pos.approval_scope(request, branch)) as (approver, total), one_at_a_time(inv):
            if approver is not None:
                cart["expected_total"] = total
            # `boss` allows the return, `approver` the new sale's prices
            with cards.approved(request, inv.branch, "return", needed=True, obj=inv, data={"exchange": True, "amount": str(sum(x["amount"] for x in v["returns"]))}) as boss:
                new = sales.exchange(inv, returns=[(x["invoice_line_id"], x["amount"], x["restock_qty"], x["serials"]) for x in v["returns"]], reason=v["reason"],
                                     data=pos.cart_of(cart, branch, approver), leftover=v["leftover"], user=request.user, membership=request.membership,
                                     approved_by=boss.user if boss else None)
        return Response(pos.InvoiceOut(pos._invoices().get(id=new.id)).data, status=status.HTTP_201_CREATED)


# ---------- approval by PIN ----------
class ApproveIn(serializers.Serializer):
    membership_id = serializers.IntegerField(required=False)          # both left out when the manager's card is in X-Manager-Card
    pin = serializers.RegexField(r"^\d{4,6}$", required=False)
    cart = pos.CheckoutIn()      # exactly what will be sold, or put in the quotation: the approval is good for nothing else
    kind = serializers.ChoiceField(choices=["sale", "quotation"], default="sale")


class ApprovalsView(TenantAPIView):
    """A manager types their PIN on the cashier's registered till; the cashier stays signed in."""
    required_feature = "retail_pos"
    required_permissions = {"GET": "pos.sell", "POST": "pos.sell"}
    throttle_classes = [AtomicScopedRateThrottle]

    def get_throttles(self):
        self.throttle_scope = "login" if self.request.method == "POST" else None
        return super().get_throttles()

    def _device(self, request):
        from apps.tenancy.api import pin
        d = pin._device(request)
        if d is None or d.tenant_id != request.tenant_id:
            raise DomainError(code="device_not_registered")
        branch_for(request, d.branch_id)
        return d

    @extend_schema(responses=dict)
    def get(self, request):
        """Who can approve at this till."""
        from apps.tenancy.api import pin
        return Response([{"id": m.id, "name": m.user.full_name or m.user.email.split("@")[0]} for m in pin._eligible(self._device(request))
                         if m.has_perm("pos.discount.override")])

    @extend_schema(request=ApproveIn, responses=dict)
    def post(self, request):
        from apps.tenancy.api import pin
        s = ApproveIn(data=request.data)
        s.is_valid(raise_exception=True)
        cart, kind = s.validated_data["cart"], s.validated_data["kind"]
        branch = branch_for(request, cart["branch_id"]) if request.headers.get("X-Manager-Card") else None
        by_card = branch is not None and cards.on(branch)
        d = None if by_card else self._device(request)               # a card is enough by itself: no registered till needed
        if by_card:
            m = cards.check(request, branch, "discount")
        else:
            if "membership_id" not in s.validated_data or "pin" not in s.validated_data:
                raise serializers.ValidationError({"pin": ["required"]})
            m, refused = pin.verify_pin(d, s.validated_data["membership_id"], s.validated_data["pin"], request.META.get("REMOTE_ADDR"))
            if refused:
                return refused
            m = Membership.objects.select_related("role", "user").get(id=m.id)
            if not m.has_perm("pos.discount.override"):
                raise DomainError(code="approval_not_allowed")
            branch = d.branch
        if cart["branch_id"] != branch.id:
            raise DomainError(code="approval_other_cart")
        priced = sales.quote(pos.cart_of(cart, branch, m), need_stock=kind == "sale")      # by the server: what the till shows is not taken on trust
        audit("pos.approved", tenant_id=request.tenant_id, actor=m.user, data={
            "cashier": request.user.id, "branch": branch.id, "device": d.id if d else None, "card": by_card, "kind": kind, "total": priced["total"], "discount": priced["discount_total"],
            "prices": [{"product": x["product_id"], "price": str(x["override_price"])} for x in cart["lines"] if x.get("override_price") is not None]}, ip=request.META.get("REMOTE_ADDR"))
        return Response({"approval": approval.issue(m, branch_id=branch.id, cashier_id=request.user.id, cart=cart, kind=kind, total=priced["total"]),
                         "total": priced["total"], "by": m.user.full_name, "seconds": approval.MAX_AGE})


# ---------- store credit, and what was taken out of a cart ----------
class StoreCreditView(TenantAPIView):
    required_feature = "store_credit"
    required_permissions = {"GET": "customers.view"}

    @extend_schema(parameters=[BRANCH], responses=dict)
    def get(self, request, pk):
        customer = get_object_or_404(Customer.objects.all(), pk=pk)
        branch = branch_for(request, request.query_params.get("branch_id"))
        rows = customer.store_credit.select_related("payment__invoice").filter(legal_entity_id=branch.legal_entity_id).order_by("-id")[:50]
        return Response({"balance": str(store_credit.balance(customer, branch.legal_entity_id)),
                         "entries": [{"amount": str(e.amount), "invoice": e.payment.invoice.number if e.payment_id else e.note, "at": e.created_at} for e in rows]})


class CartVoidIn(serializers.Serializer):
    branch_id = serializers.IntegerField()
    kind = serializers.ChoiceField(choices=["line", "cart"])
    items = serializers.ListField(child=serializers.CharField(max_length=200), max_length=100)
    total = serializers.DecimalField(max_digits=18, decimal_places=3, required=False, default=0)


class CartVoidsView(TenantAPIView):
    """The till reports a line removed from a cart, or a whole cart cleared, for the audit log."""
    required_feature = "retail_pos"
    required_permissions = {"POST": "pos.sell"}

    @extend_schema(request=CartVoidIn, responses={204: None})
    def post(self, request):
        s = CartVoidIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        branch = branch_for(request, v["branch_id"])
        said = {"items": v["items"], "total": str(v["total"])}
        with cards.approved(request, branch, "void", needed=cards.on(branch, "till_card_void"), obj=branch, data=said):
            audit(f"pos.{v['kind']}_voided", tenant_id=request.tenant_id, actor=request.user, obj=branch, data=said)
        return Response(status=status.HTTP_204_NO_CONTENT)
