"""Moves of the company's own cash, and what each place holds (services/treasury.py)."""
from django.db.models import Q
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.accounting.models import CashTransfer
from apps.accounting.services import treasury
from apps.core.errors import DomainError
from apps.core.services.infra import idempotent
from apps.pos.models import CashSession, Register
from apps.pos.services import shift_rules
from apps.tenancy.api.base import TenantAPIView, branch_for
from apps.tenancy.models import Branch, LegalEntity

ASK = ("cash.session.open", "cash.variance.approve", "accounting.journal.post")
SEE = (*ASK, "accounting.view")


class TransferOut(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()
    approved_by_name = serializers.SerializerMethodField()

    class Meta:
        model = CashTransfer
        fields = ["id", "from_kind", "from_branch", "from_register", "from_bank", "to_kind", "to_branch", "to_register", "to_bank", "amount", "currency", "moved_on", "business_date", "status", "reference",
                  "note", "confirmed_on", "created_by", "created_by_name", "approved_by_name", "created_at", "opening_session", "cancel_reason"]

    def _name(self, u) -> str:
        return (u.full_name or u.email) if u else ""

    def get_created_by_name(self, t) -> str:
        return self._name(t.created_by)

    def get_approved_by_name(self, t) -> str:
        return self._name(t.approved_by)


class CashTransferIn(serializers.Serializer):
    legal_entity_id = serializers.IntegerField()
    from_kind = serializers.ChoiceField(choices=CashTransfer.Place.choices)
    from_branch_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    to_kind = serializers.ChoiceField(choices=CashTransfer.Place.choices)
    to_branch_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    # a drawer of a branch with several: its register; 0 = the branch's single drawer; left out = the till that asks
    from_register = serializers.IntegerField(required=False, allow_null=True, default=None, min_value=0)
    to_register = serializers.IntegerField(required=False, allow_null=True, default=None, min_value=0)
    # which bank, for a side that is the bank; left out = "Bank" itself
    from_bank_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    to_bank_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    amount = serializers.DecimalField(max_digits=18, decimal_places=3)
    moved_on = serializers.DateField(required=False, allow_null=True, default=None)
    confirmed_on = serializers.DateField(required=False, allow_null=True, default=None)
    reference = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    note = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class ActionIn(serializers.Serializer):
    confirmed_on = serializers.DateField(required=False)
    reference = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


def sees_safes(m) -> bool:
    return any(m.has_perm(p) for p in ("cash.variance.approve", "accounting.view", "accounting.journal.post"))


def visible(request, qs):
    """A member of some branches sees the moves that touch them; a cashier, those of a drawer and their own requests."""
    allowed = request.membership.branch_ids()
    if allowed is not None:
        qs = qs.filter(Q(from_branch_id__in=allowed) | Q(to_branch_id__in=allowed))
    return qs if sees_safes(request.membership) else qs.filter(Q(from_kind="drawer") | Q(to_kind="drawer") | Q(created_by=request.user))


class TreasuryView(TenantAPIView):
    """What each drawer, safe and petty cash holds, cash on its way to the bank, and the latest moves."""
    required_permissions = {"GET": SEE}

    @extend_schema(parameters=[OpenApiParameter("legal_entity_id", int, required=True)], responses=dict)
    def get(self, request):
        entity = get_object_or_404(LegalEntity.objects.all(), pk=request.query_params.get("legal_entity_id") or 0)
        m = request.membership
        allowed = m.branch_ids()
        branches = Branch.objects.filter(legal_entity=entity, is_active=True).order_by("id")
        if allowed is not None:
            branches = branches.filter(id__in=allowed)
        safes = sees_safes(m)   # a cashier sees the drawer only
        places = []
        for b in branches:
            tills = treasury.drawers(b.id)
            # an open drawer's cash is not shown to whoever counts it without being told (D-026)
            hidden = set(CashSession.objects.filter(branch=b, status=CashSession.Status.OPEN).values_list("register_id", flat=True)) if shift_rules.hidden_from(m, b.id) else set()
            names = dict(Register.objects.filter(id__in=[x for x in tills if x]).values_list("id", "name"))
            if not CashSession.objects.filter(branch=b).exists():   # nothing says yet which drawer holds the opening balance
                places.append({"kind": "drawer", "branch": b.id, "register": None, "name": "", "amount": str(treasury.drawer_holds(b.id))})
                tills = [x for x in tills if x]
                places += [{"kind": "drawer", "branch": b.id, "register": x, "name": names[x], "amount": "0.000"} for x in tills]
            else:
                places += [{"kind": "drawer", "branch": b.id, "register": x, "name": names.get(x, ""), "amount": None if x in hidden else str(treasury.drawer_holds(b.id, x))} for x in tills]
            if safes:
                places += [{"kind": k, "branch": b.id, "amount": str(treasury.balance(entity.id, k, b.id))} for k in ("safe", "petty")]
        if safes and allowed is None:
            places.append({"kind": "safe", "branch": None, "amount": str(treasury.balance(entity.id, "safe"))})
            places += [{"kind": "bank", "branch": None, "bank": a.id if i else None, "name_ar": a.name_ar, "name_en": a.name_en, "amount": str(v)}
                       for i, (a, v) in enumerate(treasury.in_banks(entity.id))]
        moves = visible(request, CashTransfer.objects.filter(legal_entity=entity)).select_related("created_by", "approved_by")
        waiting = moves.filter(status__in=("pending", "in_transit"))
        rows = [*waiting, *moves.exclude(status__in=("pending", "in_transit"))[:200]]
        return Response({"places": places, "transfers": TransferOut(rows, many=True).data})


class TransfersView(TenantAPIView):
    required_permissions = {"POST": ASK}

    @extend_schema(request=CashTransferIn, responses={201: TransferOut})
    @idempotent
    def post(self, request):
        s = CashTransferIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = dict(s.validated_data)
        entity = get_object_or_404(LegalEntity.objects.all(), pk=v.pop("legal_entity_id"))
        sides = {side: branch_for(request, v.pop(f"{side}_id")) if v.get(f"{side}_id") is not None else v.pop(f"{side}_id") for side in ("from_branch", "to_branch")}
        if not any(sides.values()) and request.membership.branch_ids() is not None:
            raise DomainError(code="all_branches_required")
        try:
            t = treasury.transfer(entity=entity, user=request.user, membership=request.membership, **sides, **v)
        except DomainError as e:
            if e.code == "transfer_not_enough" and any(b and shift_rules.hidden_from(request.membership, b.id) for b in sides.values()):
                raise DomainError(code=e.code)       # without how much there is
            raise
        return Response(TransferOut(t).data, status=status.HTTP_201_CREATED)


class TransferActionView(TenantAPIView):
    required_permissions = {"POST": SEE}

    @extend_schema(operation_id="v1_accounting_transfer_action", request=ActionIn, responses=TransferOut)
    @idempotent
    def post(self, request, pk, action):
        t = get_object_or_404(visible(request, CashTransfer.objects.all()), pk=pk)
        s = ActionIn(data=request.data)
        s.is_valid(raise_exception=True)
        v, can = s.validated_data, request.membership.has_perm
        if action == "approve" and can("cash.variance.approve"):
            t = treasury.approve(t, user=request.user, membership=request.membership)
        elif action == "confirm" and treasury.may_confirm(request.membership):
            if "confirmed_on" not in v:
                raise DomainError(code="transfer_date_invalid")
            t = treasury.confirm(t, confirmed_on=v["confirmed_on"], reference=v["reference"], user=request.user)
        elif action == "cancel":   # who may is decided on the locked row
            t = treasury.cancel(t, reason=v["reason"], user=request.user, membership=request.membership)
        elif action in ("approve", "confirm"):
            raise PermissionDenied("Not allowed")
        else:
            raise DomainError(code="bad_action")
        return Response(TransferOut(t).data)
