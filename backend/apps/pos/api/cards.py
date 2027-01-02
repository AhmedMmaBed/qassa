"""The managers' cards: who has one, print it, replace it, stop it, and what they allowed (pos/services/cards.py)."""
from datetime import timedelta

from django.db.models import F
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.audit.models import AuditLog
from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.identity.models import User
from apps.pos.models import Invoice
from apps.pos.services import cards
from apps.tenancy.api.base import TenantAPIView, branch_for
from apps.tenancy.models import Branch, Membership


class ManagerCardSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    role_ar = serializers.CharField()
    role_en = serializers.CharField()
    branches_ar = serializers.ListField(child=serializers.CharField())     # empty: every branch
    branches_en = serializers.ListField(child=serializers.CharField())
    version = serializers.IntegerField()
    stopped = serializers.BooleanField()
    has_pin = serializers.BooleanField()
    two_step = serializers.BooleanField()        # signs in with a second step: no card
    locked = serializers.BooleanField()          # reaches further than the person looking: not theirs to print or stop
    code = serializers.CharField(required=False)     # only in the answer that is printed


def name_of(user) -> str:
    return user.full_name or user.email.split("@")[0]


def card_out(m, names, actor, code=False) -> dict:
    ids = m.branch_ids()
    mine = [] if ids is None else [names[i] for i in sorted(ids) if i in names]
    return {"id": m.id, "name": name_of(m.user), "role_ar": m.role.name_ar, "role_en": m.role.name_en or m.role.name_ar,
            "branches_ar": [x[0] for x in mine], "branches_en": [x[1] or x[0] for x in mine],
            "version": m.card_version, "stopped": m.card_stopped, "has_pin": bool(m.pin_hash), "two_step": m.user.mfa_required, "locked": bool(cards.out_of_reach(actor, m)),
            **({"code": cards.code_of(m)} if code else {})}


def _members(request):
    return Membership.objects.select_related("user", "role").filter(tenant_id=request.tenant_id, is_active=True, user__is_active=True)


def _names():
    return {b.id: (b.name_ar, b.name_en) for b in Branch.objects.all()}


class ManagerCardsView(TenantAPIView):
    """Every manager has a card, ready to print. The number itself is not in the list."""
    required_permissions = {"GET": "org.manage"}

    @extend_schema(parameters=[OpenApiParameter("branch_id", int, description="Only those whose card works in this branch")], responses=ManagerCardSerializer(many=True))
    def get(self, request):
        names = _names()
        at = branch_for(request, request.query_params["branch_id"]).id if "branch_id" in request.query_params else None
        return Response([card_out(m, names, request.membership) for m in _members(request).order_by("id")
                         if m.has_perm("pos.return") and (at is None or m.branch_ids() is None or at in m.branch_ids())])


class ManagerCardView(TenantAPIView):
    """`print` gives the number, `renew` ends the old card and gives a new number, `stop` and `start`."""
    required_permissions = {"POST": "org.manage"}

    @extend_schema(operation_id="manager_card_action", request=None, responses=ManagerCardSerializer)
    def post(self, request, pk, action):
        m = get_object_or_404(_members(request), pk=pk)
        if action not in ("print", "renew", "stop", "start"):
            raise DomainError(code="bad_action")
        why = cards.out_of_reach(request.membership, m)
        if why:
            raise DomainError(code=why)
        if not cards.may_have(m):
            raise DomainError(code="card_not_for_member")
        if action == "renew":
            Membership.objects.filter(id=m.id).update(card_version=F("card_version") + 1, card_stopped=False)
        elif action != "print":
            Membership.objects.filter(id=m.id).update(card_stopped=action == "stop")
        elif m.card_stopped:
            raise DomainError(code="card_stopped")
        m = _members(request).get(id=m.id)
        audit(f"pos.card_{action}", tenant_id=request.tenant_id, actor=request.user, data={"membership": m.id, "card": m.card_version}, ip=request.META.get("REMOTE_ADDR"))
        r = Response(card_out(m, _names(), request.membership, code=action in ("print", "renew")))
        r["Cache-Control"] = "no-store"
        return r


class ApprovalOut(serializers.Serializer):
    id = serializers.IntegerField()
    at = serializers.DateTimeField()
    action = serializers.CharField()                 # return, exchange, void, close, discount
    by = serializers.CharField()
    cashier = serializers.CharField()
    branch_id = serializers.IntegerField(allow_null=True)
    invoice = serializers.CharField()                # the number, for a return or an exchange
    amount = serializers.CharField()                 # "" when there is none
    items = serializers.ListField(child=serializers.CharField())     # taken out of a cart


class ManagerApprovalsView(TenantAPIView):
    """What managers allowed at the tills in the last 30 days, newest first: with the card, or a price with their PIN."""
    required_permissions = {"GET": "org.manage"}
    LIMIT, DAYS = 50, 30

    @extend_schema(parameters=[OpenApiParameter("branch_id", int, description="Only this branch")], responses=ApprovalOut(many=True))
    def get(self, request):
        q = AuditLog.objects.filter(tenant_id=request.tenant_id, action__in=["pos.card_approved", "pos.approved"],
                                    created_at__gte=timezone.now() - timedelta(days=self.DAYS))
        if "branch_id" in request.query_params:
            q = q.filter(data__branch=branch_for(request, request.query_params["branch_id"]).id)
        elif (mine := request.membership.branch_ids()) is not None:
            q = q.filter(data__branch__in=sorted(mine))
        rows = list(q.select_related("actor").order_by("-id")[:self.LIMIT])
        who = {u.id: name_of(u) for u in User.objects.filter(id__in={x.data.get("cashier") for x in rows} - {None})}
        numbers = dict(Invoice.objects.filter(id__in={int(x.object_id) for x in rows if x.object_type == "Invoice"}).values_list("id", "number"))
        return Response([{
            "id": x.id, "at": x.created_at, "action": "exchange" if x.data.get("exchange") else x.data.get("action", "discount"),
            "by": name_of(x.actor) if x.actor else "", "cashier": who.get(x.data.get("cashier"), ""), "branch_id": x.data.get("branch"),
            "invoice": numbers.get(int(x.object_id), "") if x.object_type == "Invoice" else "",
            "amount": x.data.get("amount") or x.data.get("total") or "", "items": x.data.get("items", [])} for x in rows])
