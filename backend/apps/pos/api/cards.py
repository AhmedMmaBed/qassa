"""The managers' cards: who has one, print it, replace it, stop it (pos/services/cards.py)."""
from django.db.models import F
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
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


def card_out(m, names, actor, code=False) -> dict:
    ids = m.branch_ids()
    mine = [] if ids is None else [names[i] for i in sorted(ids) if i in names]
    return {"id": m.id, "name": m.user.full_name or m.user.email.split("@")[0], "role_ar": m.role.name_ar, "role_en": m.role.name_en or m.role.name_ar,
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
