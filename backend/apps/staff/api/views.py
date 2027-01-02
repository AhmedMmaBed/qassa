from django.db import transaction
from django.db.models import Q
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.accounting.api.banks import BankIn
from apps.audit.services.log import record as audit
from apps.catalog.models import Service
from apps.core.errors import DomainError
from apps.core.money import money
from apps.core.services.infra import idempotent
from apps.platform.services.limits import check_limit
from apps.staff.models import StaffBranch, StaffMember, StaffSkill
from apps.tenancy.api.base import TenantAPIView
from apps.tenancy.models import Branch


class StaffSerializer(serializers.ModelSerializer):
    branch_ids = serializers.ListField(child=serializers.IntegerField(), required=False)
    service_ids = serializers.ListField(child=serializers.IntegerField(), required=False)

    class Meta:
        model = StaffMember
        fields = ["id", "full_name_ar", "full_name_en", "phone", "commission_percent", "pay_type", "salary", "is_active", "branch_ids", "service_ids"]

    def validate(self, d):
        """What does not belong to the way of pay is dropped, so an older app cannot bring a commission back."""
        now = self.instance or StaffMember()
        pay = d.get("pay_type", now.pay_type)
        if pay == StaffMember.PayType.COMMISSION:
            d["salary"] = 0
            return d
        if d.get("salary", now.salary) <= 0:
            raise DomainError(code="staff_salary_required")
        if pay == StaffMember.PayType.SALARY:
            d["commission_percent"] = 0
        elif d.get("commission_percent", now.commission_percent) <= 0:
            raise DomainError(code="staff_rate_required")
        return d

    def to_representation(self, obj):
        data = super().to_representation(obj)
        # the till reads this list too: what someone is paid is for whoever sets it, and for the books
        m = self.context["membership"]
        if not (m.has_perm("staff.manage") or m.has_perm("accounting.view")):
            data["salary"] = None
        data["branch_ids"] = sorted(link.branch_id for link in obj.branch_links.all())
        data["service_ids"] = sorted(link.service_id for link in obj.skill_links.all())
        return data


def _save_links(staff, branch_ids, service_ids, mine=None):
    """mine: the branches of whoever saves (None: all). Links to other branches stay as they are, and none can be added."""
    if branch_ids is not None:
        if mine is not None:
            away = set(staff.branch_links.exclude(branch_id__in=mine).values_list("branch_id", flat=True))
            if set(branch_ids) - set(mine) - away:
                raise DomainError(code="branch_unknown")
            branch_ids = set(branch_ids) | away
        if Branch.objects.filter(id__in=branch_ids).count() != len(set(branch_ids)):
            raise DomainError(code="branch_unknown")
        StaffBranch.objects.filter(staff=staff).exclude(branch_id__in=branch_ids).delete()
        for b in set(branch_ids) - set(staff.branch_links.values_list("branch_id", flat=True)):
            StaffBranch.objects.create(staff=staff, branch_id=b)
    if service_ids is not None:
        if Service.objects.filter(id__in=service_ids).count() != len(set(service_ids)):
            raise DomainError(code="service_unknown")
        StaffSkill.objects.filter(staff=staff).exclude(service_id__in=service_ids).delete()
        for sv in set(service_ids) - set(staff.skill_links.values_list("service_id", flat=True)):
            StaffSkill.objects.create(staff=staff, service_id=sv)


def _staff_qs():
    return StaffMember.objects.prefetch_related("branch_links", "skill_links").order_by("full_name_ar")


def _my_staff(request, qs):
    """Branch-scoped members only see (and pay) staff of their branches."""
    mine = request.membership.branch_ids()
    return qs if mine is None else qs.filter(id__in=StaffBranch.objects.filter(branch_id__in=mine).values("staff_id"))


def _pay(staff):
    return {"pay_type": str(staff.pay_type), "salary": str(money(staff.salary)), "commission_percent": f"{staff.commission_percent:.2f}"}


def _pay_changed(request, staff, before):
    audit("staff.pay_changed", tenant_id=staff.tenant_id, actor=request.user, obj=staff, data={"before": before, "after": _pay(staff)})


class StaffListView(TenantAPIView):
    required_permissions = {"GET": "staff.view", "POST": "staff.manage"}

    @extend_schema(responses=StaffSerializer(many=True))
    def get(self, request):
        return Response(StaffSerializer(_my_staff(request, _staff_qs()), many=True, context={"membership": request.membership}).data)

    @extend_schema(request=StaffSerializer, responses={201: StaffSerializer})
    def post(self, request):
        s = StaffSerializer(data=request.data, context={"membership": request.membership})
        s.is_valid(raise_exception=True)
        with transaction.atomic():
            check_limit(request.tenant_id, "staff", lambda: StaffMember.objects.filter(is_active=True).count())
            branch_ids = s.validated_data.pop("branch_ids", [])
            service_ids = s.validated_data.pop("service_ids", [])
            staff = StaffMember.objects.create(**s.validated_data)
            _save_links(staff, branch_ids, service_ids, request.membership.branch_ids())
            if staff.pay_type != StaffMember.PayType.COMMISSION:
                _pay_changed(request, staff, None)
        return Response(StaffSerializer(_staff_qs().get(id=staff.id), context={"membership": request.membership}).data, status=status.HTTP_201_CREATED)


class StaffDetailView(TenantAPIView):
    required_permissions = {"PATCH": "staff.manage"}

    @extend_schema(request=StaffSerializer, responses=StaffSerializer)
    def patch(self, request, pk):
        staff = get_object_or_404(_my_staff(request, StaffMember.objects.all()), pk=pk)
        s = StaffSerializer(staff, data=request.data, partial=True, context={"membership": request.membership})
        before = _pay(staff)
        s.is_valid(raise_exception=True)
        with transaction.atomic():
            branch_ids = s.validated_data.pop("branch_ids", None)
            service_ids = s.validated_data.pop("service_ids", None)
            if s.validated_data.get("is_active") and not staff.is_active:
                check_limit(request.tenant_id, "staff", lambda: StaffMember.objects.filter(is_active=True).count())
            for k, v in s.validated_data.items():
                setattr(staff, k, v)
            staff.save()
            _save_links(staff, branch_ids, service_ids, request.membership.branch_ids())
            if _pay(staff) != before:
                _pay_changed(request, staff, before)
        return Response(StaffSerializer(_staff_qs().get(id=pk), context={"membership": request.membership}).data)


# ---------- commissions ----------
def _entry(e):
    return {"id": e.id, "cancelled": hasattr(e, "cancelled_by"), "reason": e.reason, "kind": e.kind, "amount": str(e.amount), "base": str(e.base),
            "reference": e.reference, "method": e.method, "created_at": e.created_at}


class CommissionsView(TenantAPIView):
    """Per staff member: this month's commission (at one branch when asked), everything not paid out yet since the
    beginning (all branches together), and recent entries."""
    required_permissions = {"GET": "commission.view.all"}

    @extend_schema(parameters=[OpenApiParameter("branch_id", int)], responses=dict)
    def get(self, request):
        from apps.staff.models import CommissionEntry
        from apps.staff.services import commissions
        from apps.tenancy.api.base import branch_for
        asked = request.query_params.get("branch_id")
        people = list(_my_staff(request, _staff_qs()))
        month = commissions.month_earned([s.id for s in people], [branch_for(request, asked).id] if asked else request.membership.branch_ids())
        rows = []
        for s in people:
            entries = CommissionEntry.objects.filter(staff=s).select_related("cancelled_by").order_by("-id")
            earned = Q(kind__in=("accrual", "reversal"))
            rows.append({"staff_id": s.id, "name_ar": s.full_name_ar, "name_en": s.full_name_en, "rate": str(s.commission_percent), "pay_type": s.pay_type,
                         "balance": str(commissions.balance(s)), "month": str(money(month[s.id])),
                         "recent": [_entry(e) for e in entries[:10]],
                         # apart, or a busy employee's services would push a payout to be cancelled off the list
                         "payments": [_entry(e) for e in entries.exclude(earned)[:50]], "earned": [_entry(e) for e in entries.filter(earned)[:30]]})
        return Response(rows)


class PayoutIn(BankIn):
    amount = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0)
    reference = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    branch_id = serializers.IntegerField()
    method = serializers.ChoiceField(choices=["cash", "bank", "payroll"], required=False, default="bank")


class CommissionPayoutView(TenantAPIView):
    required_permissions = {"POST": "commission.pay"}

    @extend_schema(request=PayoutIn, responses={201: dict})
    @idempotent
    def post(self, request, pk):
        from apps.staff.services import commissions
        from apps.tenancy.api.base import branch_for
        staff = get_object_or_404(_my_staff(request, StaffMember.objects.all()), pk=pk)
        s = PayoutIn(data=request.data)
        s.is_valid(raise_exception=True)
        branch = branch_for(request, s.validated_data["branch_id"])
        commissions.pay_out(staff=staff, amount=s.validated_data["amount"], reference=s.validated_data["reference"],
                            legal_entity_id=branch.legal_entity_id, branch_id=branch.id, user=request.user, method=s.validated_data["method"], bank_id=s.validated_data["bank_id"])
        return Response({"balance": str(commissions.balance(staff))}, status=status.HTTP_201_CREATED)


def _not_their_own(request, staff):
    """Nobody forgives or undoes money of their own, except the company's owner."""
    if staff.user_id == request.user.id and request.membership.role.key != "owner":
        raise DomainError(code="commission_own")


class CommissionCancelIn(serializers.Serializer):
    reason = serializers.CharField(max_length=300)


class CommissionCancelView(TenantAPIView):
    """Undoes a payout or a recovery recorded by mistake, in full and once. Its own permission: whoever pays commissions out
    does not have it by default."""
    required_permissions = {"POST": "commission.correct"}

    @extend_schema(request=CommissionCancelIn, responses={201: dict})
    @idempotent
    def post(self, request, pk, entry_id):
        from apps.staff.models import CommissionEntry
        from apps.staff.services import commissions
        from apps.tenancy.api.base import branch_for
        staff = get_object_or_404(_my_staff(request, StaffMember.objects.all()), pk=pk)
        _not_their_own(request, staff)
        original = get_object_or_404(CommissionEntry, pk=entry_id, staff=staff, kind__in=commissions.POSTED)
        s = CommissionCancelIn(data=request.data)
        s.is_valid(raise_exception=True)
        branch_for(request, commissions.journal_of(original).branch_id)   # recorded at another branch: not theirs to undo
        commissions.cancel(original=original, reason=s.validated_data["reason"], user=request.user)
        return Response({"balance": str(commissions.balance(staff))}, status=status.HTTP_201_CREATED)


class RecoveryIn(BankIn):
    amount = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0)
    method = serializers.ChoiceField(choices=["cash", "bank", "payroll", "waived"])
    reference = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    branch_id = serializers.IntegerField()


class CommissionRecoveryView(TenantAPIView):
    """An employee settles a commission that was paid out before its sale was returned. Waiving it needs commission.correct."""
    required_permissions = {"POST": "commission.pay"}

    @extend_schema(request=RecoveryIn, responses={201: dict})
    @idempotent
    def post(self, request, pk):
        from apps.staff.services import commissions
        from apps.tenancy.api.base import branch_for
        staff = get_object_or_404(_my_staff(request, StaffMember.objects.all()), pk=pk)
        s = RecoveryIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        if v["method"] == "waived":
            if not request.membership.has_perm("commission.correct"):
                raise PermissionDenied()
            _not_their_own(request, staff)
        branch = branch_for(request, v["branch_id"])
        commissions.recover(staff=staff, amount=v["amount"], method=v["method"], reference=v["reference"], reason=v["reason"],
                            legal_entity_id=branch.legal_entity_id, branch_id=branch.id, user=request.user, bank_id=v["bank_id"])
        return Response({"balance": str(commissions.balance(staff))}, status=status.HTTP_201_CREATED)


class TipPayoutIn(BankIn):
    branch_id = serializers.IntegerField()
    amount = serializers.DecimalField(max_digits=18, decimal_places=3)
    method = serializers.ChoiceField(choices=["cash", "bank", "payroll"])
    reference = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")


class TipsView(TenantAPIView):
    """Tips owed per employee (collected with invoices minus what was paid out)."""
    required_permissions = {"GET": "commission.view.all"}

    @extend_schema(responses=dict)
    def get(self, request):
        from apps.staff.services import tips
        return Response([{"staff_id": m.id, "name_ar": m.full_name_ar, "name_en": m.full_name_en, "owed": str(tips.owed(m))}
                         for m in _my_staff(request, StaffMember.objects.order_by("full_name_ar"))])


class TipPayoutView(TenantAPIView):
    required_permissions = {"POST": "commission.pay"}

    @extend_schema(request=TipPayoutIn, responses={201: dict})
    @idempotent
    def post(self, request, pk):
        from apps.staff.services import tips
        from apps.tenancy.api.base import branch_for
        staff = get_object_or_404(_my_staff(request, StaffMember.objects.all()), pk=pk)
        s = TipPayoutIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        tips.pay_out(staff=staff, branch=branch_for(request, v["branch_id"]), amount=v["amount"], method=v["method"],
                     reference=v["reference"], user=request.user, bank_id=v["bank_id"])
        return Response({"owed": str(tips.owed(staff))}, status=status.HTTP_201_CREATED)


# ---------- working hours & time off ----------
class HourIn(serializers.Serializer):
    branch_id = serializers.IntegerField()
    weekday = serializers.IntegerField(min_value=0, max_value=6)
    starts_at = serializers.TimeField()
    ends_at = serializers.TimeField()


class ScheduleIn(serializers.Serializer):
    hours = HourIn(many=True)


class StaffScheduleView(TenantAPIView):
    """Weekly hours (replaced as a whole, within the branches of whoever saves) and time off of one staff member."""
    required_permissions = {"GET": "staff.view", "PUT": "staff.manage"}

    def _out(self, staff):
        from apps.staff.models import TimeOff, WorkingHours
        return {"hours": [{"branch_id": h.branch_id, "weekday": h.weekday, "starts_at": h.starts_at.strftime("%H:%M"),
                           "ends_at": h.ends_at.strftime("%H:%M")} for h in WorkingHours.objects.filter(staff=staff).order_by("weekday", "starts_at")],
                "time_off": [{"id": t.id, "starts_at": t.starts_at, "ends_at": t.ends_at, "reason": t.reason}
                             for t in TimeOff.objects.filter(staff=staff).order_by("-starts_at")[:30]]}

    @extend_schema(responses=dict)
    def get(self, request, pk):
        return Response(self._out(get_object_or_404(_my_staff(request, StaffMember.objects.all()), pk=pk)))

    @extend_schema(request=ScheduleIn, responses=dict)
    def put(self, request, pk):
        from apps.staff.models import WorkingHours
        staff = get_object_or_404(_my_staff(request, StaffMember.objects.all()), pk=pk)
        s = ScheduleIn(data=request.data)
        s.is_valid(raise_exception=True)
        linked = set(staff.branch_links.values_list("branch_id", flat=True))
        with transaction.atomic():
            mine, hours = request.membership.branch_ids(), WorkingHours.objects.filter(staff=staff)
            key = lambda b, d, a, z: (b, d, a.strftime("%H:%M"), z.strftime("%H:%M"))  # noqa: E731
            away = set() if mine is None else {key(h.branch_id, h.weekday, h.starts_at, h.ends_at) for h in hours.exclude(branch_id__in=mine)}
            (hours if mine is None else hours.filter(branch_id__in=mine)).delete()
            for h in s.validated_data["hours"]:
                if mine is not None and h["branch_id"] not in mine:
                    # the page sends back all it was shown: another branch's hours pass unchanged, and only so
                    if key(h["branch_id"], h["weekday"], h["starts_at"], h["ends_at"]) in away:
                        continue
                    raise DomainError(code="staff_not_in_branch")
                if h["branch_id"] not in linked:
                    raise DomainError(code="staff_not_in_branch")
                if h["ends_at"] <= h["starts_at"]:
                    raise DomainError(code="hours_invalid")
                WorkingHours.objects.create(staff=staff, **h)
        return Response(self._out(staff))


class TimeOffIn(serializers.Serializer):
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    reason = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class StaffTimeOffView(TenantAPIView):
    required_permissions = {"POST": "staff.manage"}

    @extend_schema(request=TimeOffIn, responses={201: dict})
    def post(self, request, pk):
        from apps.staff.models import TimeOff
        staff = get_object_or_404(_my_staff(request, StaffMember.objects.all()), pk=pk)
        s = TimeOffIn(data=request.data)
        s.is_valid(raise_exception=True)
        if s.validated_data["ends_at"] <= s.validated_data["starts_at"]:
            raise DomainError(code="hours_invalid")
        TimeOff.objects.create(staff=staff, **s.validated_data)
        return Response(StaffScheduleView()._out(staff), status=status.HTTP_201_CREATED)



class StaffTimeOffDetailView(TenantAPIView):
    required_permissions = {"DELETE": "staff.manage"}

    @extend_schema(responses={204: None})
    def delete(self, request, pk, off_id):
        from apps.staff.models import TimeOff
        get_object_or_404(TimeOff.objects.filter(staff__in=_my_staff(request, StaffMember.objects.all())), pk=off_id, staff_id=pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
