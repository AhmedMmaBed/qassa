"""The accounting policy sheet: the company's choices, what is fixed, and its approval by someone of the company."""
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.accounting.models import FiscalYear
from apps.core.dates import accounting_date
from apps.core.errors import DomainError
from apps.core.services.infra import idempotent
from apps.finance.api.views import ENTITY, _company, _valid
from apps.finance.models import AccountingPolicy, PolicyApproval
from apps.features.services import resolve
from apps.finance.policy_text import ESTIMATES, FIFO_RULES, STOCK_METHOD, STOCK_METHODS
from apps.finance.services import estimates, policies
from apps.tenancy.api.base import TenantAPIView
from apps.tenancy.models import LegalEntity


class PolicyChoiceIn(serializers.Serializer):
    key = serializers.CharField(max_length=30)
    value = serializers.CharField(max_length=30)
    valid_from = serializers.DateField()
    reason = serializers.CharField(max_length=300)


class StockMethodIn(serializers.Serializer):
    method = serializers.ChoiceField(choices=LegalEntity.StockMethod.choices)
    accountant = serializers.CharField(max_length=120)
    agreed = serializers.BooleanField()

    def validate_agreed(self, v):
        if not v:
            raise serializers.ValidationError("the accountant has to agree first")
        return v


class PolicyWithdrawIn(serializers.Serializer):
    reason = serializers.CharField(max_length=300)


class EstimateIn(serializers.Serializer):
    year = serializers.IntegerField(min_value=1)
    key = serializers.ChoiceField(choices=list(ESTIMATES))
    entry = serializers.CharField(max_length=30, required=False, allow_blank=True, default="")
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class EstimateAccountsIn(serializers.Serializer):
    key = serializers.ChoiceField(choices=list(ESTIMATES))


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


def approval_out(a, full=False):
    return {"id": a.id, "name": a.name, "capacity": a.capacity, "licence": a.licence, "with_remarks": a.with_remarks, "remarks": a.remarks, "created_at": a.created_at,
            "by": policies.person(a.created_by)} | ({"sheet": a.sheet, "sha256": a.sha256, "intact": policies.digest(a.sheet) == a.sha256} if full else {})


def stock_method_out(request, e) -> dict | None:
    """The choice of a costing method; None while the company may not use anything but the average."""
    if policies.FIFO not in resolve.anywhere(e.tenant_id):
        return None
    locked = policies.goods_moved(e.id)
    return {"name": STOCK_METHOD, "values": STOCK_METHODS, "rules": {"fifo": list(FIFO_RULES.values())}, "value": policies.stock_method(e.id), "locked": locked,
            "may": not locked and _theirs(request) and request.membership.has_perm("org.manage")}


def out(request, e):
    today, now = accounting_date(), policies.sheet(e)
    s = policies.state(e, now)
    rows = AccountingPolicy.objects.filter(legal_entity=e).select_related("created_by", "withdrawn_by")
    return {"sheet": now, "seen": policies.digest(now), "state": s["state"], "changes": s["changes"], "today": today, "year": policies.year_of(e, today),
            "stock_method": stock_method_out(request, e),
            "approvals": [approval_out(a) for a in PolicyApproval.objects.filter(legal_entity=e).select_related("created_by")[:50]],
            "history": [{"id": p.id, "key": p.key, "value": p.value, "valid_from": p.valid_from, "reason": p.reason, "withdraws": p.withdraws_id, "by": policies.person(p.created_by),
                         "created_at": p.created_at, "can_withdraw": p.withdraws_id is None and not hasattr(p, "withdrawn_by") and p.valid_from > today} for p in rows[:100]],
            "estimates": estimates.years(e),
            "may": {"estimate": _theirs(request) and request.membership.has_perm("accounting.journal.post"), "choose": _theirs(request) and request.membership.has_perm("accounting.setup"),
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


class StockMethodView(_Policies):
    """Average cost or first in, first out, before the first goods arrive. For whoever manages the whole company: it is never changed again."""
    required_feature = policies.FIFO
    required_permissions = {"POST": "org.manage"}

    @extend_schema(parameters=[ENTITY], request=StockMethodIn, responses={201: dict})
    @idempotent
    def post(self, request):
        _by_the_company(request)
        e, v = _company(request), _valid(StockMethodIn, request)
        policies.set_stock_method(e, method=v["method"], accountant=v["accountant"], user=request.user)
        return Response(out(request, e), status=status.HTTP_201_CREATED)


class EstimatesView(_Policies):
    """A year-end estimate is answered for: the number of the entry that carries it, or why there is none."""
    required_permissions = {"POST": "accounting.journal.post"}

    @extend_schema(parameters=[ENTITY], request=EstimateIn, responses={201: dict})
    @idempotent
    def post(self, request):
        _by_the_company(request)
        e, v = _company(request), _valid(EstimateIn, request)
        fy = get_object_or_404(FiscalYear.objects.filter(legal_entity=e), pk=v["year"])
        estimates.answer(fy, key=v["key"], number=v["entry"], note=v["note"], user=request.user)
        return Response(out(request, e), status=status.HTTP_201_CREATED)


class EstimateAccountsView(_Policies):
    """Add the two accounts such an estimate is usually entered on. Only when asked; an account already there is left alone."""
    @extend_schema(parameters=[ENTITY], request=EstimateAccountsIn, responses={201: dict})
    @idempotent
    def post(self, request):
        _by_the_company(request)
        e = _company(request)
        estimates.add_accounts(e, key=_valid(EstimateAccountsIn, request)["key"], user=request.user)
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
