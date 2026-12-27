"""Gift cards at the till (check, print the code) and in the office (list, block, replace)."""
from django.db.models import Q, Sum
from django.http import Http404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.core.services.infra import idempotent
from apps.core.throttling import AtomicScopedRateThrottle
from apps.inventory.api.retail import paged
from apps.core.errors import DomainError
from apps.pos.models import GiftCard, Invoice
from apps.pos.services import gift_cards
from apps.tenancy.api.base import TenantAPIView, branch_for


def card_out(c) -> dict:
    return {"id": c.id, "last4": c.last4, "digital": c.digital, "amount": str(c.amount), "balance": str(gift_cards.balance(c)), "status": c.status,
            "expires_on": c.expires_on, "expired": gift_cards.expired_on(c), "customer": c.customer_id, "customer_name": c.customer.full_name if c.customer_id else "",
            "recipient": c.recipient, "message": c.message, "created_at": c.created_at, "legal_entity": c.legal_entity_id}


class GiftCardCheckIn(serializers.Serializer):
    code = serializers.CharField(max_length=60)


class GiftCardCheckView(TenantAPIView):
    """What is on a card. The code travels in the body, never in an address that would be written to logs."""
    required_feature = "gift_cards"
    required_permissions = {"POST": "pos.sell"}
    throttle_classes = [AtomicScopedRateThrottle]
    throttle_scope = "gift_check"

    @extend_schema(request=GiftCardCheckIn, responses=dict)
    def post(self, request):
        s = GiftCardCheckIn(data=request.data)
        s.is_valid(raise_exception=True)
        c = gift_cards.find(request.tenant_id, s.validated_data["code"], request.user)
        return Response({k: v for k, v in card_out(c).items() if k in ("id", "last4", "balance", "status", "expires_on", "expired", "legal_entity")})


class InvoiceGiftCardsView(TenantAPIView):
    """The cards an invoice sold, with their codes while they can still be read: for the paper or message given to the buyer."""
    required_feature = "gift_cards"
    required_permissions = {"POST": "pos.sell"}

    @extend_schema(request=None, responses=dict)
    def post(self, request, pk):
        inv = get_object_or_404(Invoice.objects.all(), pk=pk)
        branch_for(request, inv.branch_id)
        out = []
        for c in GiftCard.objects.select_related("customer").filter(sold_on_line__invoice=inv, status="active").order_by("id"):
            try:
                code = gift_cards.read_code(c, request.user) if c.digital else ""
            except DomainError:
                code = ""
            out.append(card_out(c) | {"code": code})
        return Response(out)


class GiftCardsView(TenantAPIView):
    required_feature = "gift_cards"
    required_permissions = {"GET": "pos.giftcards.manage"}

    @extend_schema(parameters=[OpenApiParameter("q", str), OpenApiParameter("status", str), OpenApiParameter("page", int)], responses=dict)
    def get(self, request):
        qs = GiftCard.objects.select_related("customer").order_by("-id")
        if q := request.query_params.get("q", "").strip():
            qs = qs.filter(Q(last4__iexact=q[-4:]) if len(q) == 4 else Q(recipient__icontains=q) | Q(customer__full_name__icontains=q) | Q(sold_on_line__invoice__number__iexact=q))
        if (st := request.query_params.get("status")) in GiftCard.Status.values:
            qs = qs.filter(status=st)
        r = paged(request, qs, card_out)
        owed = {x["legal_entity__name_ar"]: str(x["s"] or 0) for x in GiftCard.objects.values("legal_entity__name_ar").annotate(s=Sum("entries__amount"))}
        return Response(r | {"outstanding": owed})


class CardStepIn(serializers.Serializer):
    reason = serializers.CharField(max_length=300)
    code = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")    # replace: the new printed card's number
    expires_on = serializers.DateField(required=False, allow_null=True)      # extend: the new last day, empty = never


class GiftCardView(TenantAPIView):
    required_feature = "gift_cards"
    required_permissions = {"GET": "pos.giftcards.manage"}

    @extend_schema(operation_id="gift_card_one", responses=dict)
    def get(self, request, pk):
        c = get_object_or_404(GiftCard.objects.select_related("customer"), pk=pk)
        return Response(card_out(c) | {"entries": [
            {"kind": e.kind, "amount": str(e.amount), "invoice": e.payment.invoice.number if e.payment_id else c.sold_on_line.invoice.number if e.kind == "sold" else "",
             "by": e.created_by.full_name or e.created_by.email, "at": e.created_at} for e in c.entries.select_related("payment__invoice", "created_by")]})


class GiftCardStepView(TenantAPIView):
    """block, reopen, replace or extend."""
    required_feature = "gift_cards"
    required_permissions = {"POST": "pos.giftcards.manage"}

    @extend_schema(operation_id="gift_card_step", request=CardStepIn, responses={201: dict})
    @idempotent
    def post(self, request, pk, action):
        if action not in {"block", "reopen", "replace", "extend"}:
            raise Http404
        c = get_object_or_404(GiftCard.objects.select_related("customer"), pk=pk)
        s = CardStepIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        if action == "replace":
            c = gift_cards.replace(c, code=v["code"], reason=v["reason"], user=request.user)
        elif action == "extend":
            c = gift_cards.extend(c, expires_on=v.get("expires_on"), reason=v["reason"], user=request.user)
        else:
            c = gift_cards.set_status(c, "blocked" if action == "block" else "active", v["reason"], request.user)
        return Response(card_out(GiftCard.objects.select_related("customer").get(id=c.id)), status=status.HTTP_201_CREATED)


class GiftCardCodeView(TenantAPIView):
    """The code of a card made within the last day (a replacement, or a sale whose paper was lost)."""
    required_feature = "gift_cards"
    required_permissions = {"POST": "pos.giftcards.manage"}

    @extend_schema(request=None, responses=dict)
    def post(self, request, pk):
        return Response({"code": gift_cards.read_code(get_object_or_404(GiftCard.objects.all(), pk=pk), request.user)})
