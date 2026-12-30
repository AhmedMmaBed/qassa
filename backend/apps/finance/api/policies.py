"""The accounting policy sheet: the company's choices, what is fixed, and its approval by someone of the company."""
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.core.dates import accounting_date
from apps.core.errors import DomainError
from apps.core.services.infra import idempotent
from apps.finance.api.views import ENTITY, _company, _valid
from apps.finance.models import AccountingPolicy, PolicyApproval
from apps.finance.services import policies
from apps.tenancy.api.base import TenantAPIView


class PolicyChoiceIn(serializers.Serializer):
    key = serializers.CharField(max_length=30)
    value = serializers.CharField(max_length=30)
    valid_from = serializers.DateField()
    reason = serializers.CharField(max_length=300)


class PolicyWithdrawIn(serializers.Serializer):
    reason = serializers.CharField(max_length=300)


class PolicyRemarkIn(serializers.Serializer):
    code = serializers.CharField(max_length=30)
    agree = serializers.BooleanField()
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class PolicyApproveIn(serializers.Serializer):
    seen = serializers.CharField(max_length=64)
    name = serializers.CharField(max_length=120)
    capacity = serializers.ChoiceField(choices=PolicyApproval.Capacity.choices)
    licence = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    remarks = PolicyRemarkIn(many=True, required=False, default=list)


def _theirs(request) -> bool:
    """The company answers for its policies: nobody of the platform chooses or approves them, even one who may correct its books."""
    u = request.user
    return not (request.support_access or u.is_platform_staff or u.is_platform_accountant or u.is_superuser)


def _by_the_company(request):
    if not _theirs(request):
        raise PermissionDenied("The company chooses and approves its own accounting policies")


def _person(u):
    return u.full_name or u.email


def approval_out(a, full=False):
    return {"id": a.id, "name": a.name, "capacity": a.capacity, "licence": a.licence, "with_remarks": a.with_remarks, "remarks": a.remarks, "created_at": a.created_at,
            "by": _person(a.created_by)} | ({"sheet": a.sheet, "sha256": a.sha256, "intact": policies.digest(a.sheet) == a.sha256} if full else {})


def out(request, e):
    today, now = accounting_date(), policies.sheet(e)
    s = policies.state(e, now)
    rows = AccountingPolicy.objects.filter(legal_entity=e).select_related("created_by", "withdrawn_by")
    return {"sheet": now, "seen": policies.digest(now), "state": s["state"], "changes": s["changes"], "today": today, "year": policies.year_of(e, today),
            "approvals": [approval_out(a) for a in PolicyApproval.objects.filter(legal_entity=e).select_related("created_by")[:50]],
            "history": [{"id": p.id, "key": p.key, "value": p.value, "valid_from": p.valid_from, "reason": p.reason, "withdraws": p.withdraws_id, "by": _person(p.created_by),
                         "created_at": p.created_at, "can_withdraw": p.withdraws_id is None and not hasattr(p, "withdrawn_by") and p.valid_from > today} for p in rows[:100]],
            "may": {"choose": _theirs(request) and request.membership.has_perm("accounting.setup"),
                    "approve": _theirs(request) and request.membership.has_perm("accounting.policies.approve"),
                    "as_owner": request.membership.role.key == "owner"}}


class _Policies(TenantAPIView):
    required_feature = policies.FEATURE
    required_permissions = {"GET": "accounting.view", "POST": "accounting.setup"}


class PoliciesView(_Policies):
    @extend_schema(parameters=[ENTITY], responses=dict)
    def get(self, request):
        return Response(out(request, _company(request)))

    @extend_schema(parameters=[ENTITY], request=PolicyChoiceIn, responses={201: dict})
    @idempotent
    def post(self, request):
        _by_the_company(request)
        e = _company(request)
        policies.choose(e, user=request.user, **_valid(PolicyChoiceIn, request))
        return Response(out(request, e), status=status.HTTP_201_CREATED)


class PolicyWithdrawView(_Policies):
    @extend_schema(parameters=[ENTITY], request=PolicyWithdrawIn, responses={201: dict})
    @idempotent
    def post(self, request, pk):
        _by_the_company(request)
        e = _company(request)
        policies.withdraw(get_object_or_404(AccountingPolicy.objects.filter(legal_entity=e), pk=pk), user=request.user, **_valid(PolicyWithdrawIn, request))
        return Response(out(request, e), status=status.HTTP_201_CREATED)


class PolicyApprovalsView(_Policies):
    required_permissions = {"POST": "accounting.policies.approve"}

    @extend_schema(parameters=[ENTITY], request=PolicyApproveIn, responses={201: dict})
    @idempotent
    def post(self, request):
        _by_the_company(request)
        e, v = _company(request), _valid(PolicyApproveIn, request)
        if v["capacity"] == PolicyApproval.Capacity.OWNER and request.membership.role.key != "owner":
            raise DomainError(code="policy_owner_only")
        policies.approve(e, user=request.user, **v)
        return Response(out(request, e), status=status.HTTP_201_CREATED)


class PolicyApprovalView(_Policies):
    """One approval with the sheet exactly as it was approved."""
    @extend_schema(parameters=[ENTITY], responses=dict)
    def get(self, request, pk):
        a = get_object_or_404(PolicyApproval.objects.filter(legal_entity=_company(request)).select_related("created_by"), pk=pk)
        return Response(approval_out(a, full=True))
