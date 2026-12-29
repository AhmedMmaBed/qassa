"""The employee's own page: which login belongs to which staff member, and what that person may see about themselves.
Everything here is found from the signed-in user, never from an id the app sends."""
from datetime import date, timedelta

from django.db import transaction
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.audit.services.log import record as audit
from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.features.services import resolve
from apps.staff.api.views import _my_staff
from apps.staff.models import CommissionEntry, StaffMember, TimeOff, WorkingHours
from apps.staff.services import commissions
from apps.tenancy.api.base import TenantAPIView
from apps.tenancy.models import Membership

OWN = "commission.view.own"
AHEAD = 31      # days on either side of today


def person_of(user) -> StaffMember | None:
    """The staff member this login belongs to, in the company in use."""
    return StaffMember.objects.filter(user=user, is_active=True).order_by("id").first()


class LoginIn(serializers.Serializer):
    user_id = serializers.IntegerField(allow_null=True)


class StaffLoginView(TenantAPIView):
    """Ties a staff member to one of the company's logins, so that they see their own work in the app. It gives no permission."""
    required_permissions = {"GET": "users.manage", "PUT": "users.manage"}

    def _out(self, staff):
        taken = set(StaffMember.objects.filter(user__isnull=False).exclude(id=staff.id).values_list("user_id", flat=True))
        rows = Membership.objects.filter(tenant_id=staff.tenant_id, is_active=True).exclude(user_id__in=taken).select_related("user").order_by("user__full_name")
        return {"user_id": staff.user_id, "choices": [{"user_id": m.user_id, "name": m.user.full_name or m.user.email, "email": m.user.email} for m in rows]}

    @extend_schema(responses=dict)
    def get(self, request, pk):
        return Response(self._out(get_object_or_404(_my_staff(request, StaffMember.objects.all()), pk=pk)))

    @extend_schema(request=LoginIn, responses=dict)
    def put(self, request, pk):
        s = LoginIn(data=request.data)
        s.is_valid(raise_exception=True)
        user_id = s.validated_data["user_id"]
        with transaction.atomic():
            staff = get_object_or_404(_my_staff(request, StaffMember.objects.all()), pk=pk)
            if user_id is not None:
                # the membership's row is held, so one login is never tied to two people at once
                if not Membership.objects.select_for_update().filter(tenant_id=request.tenant_id, user_id=user_id, is_active=True).exists():
                    raise DomainError(code="user_unknown")
                if StaffMember.objects.filter(user_id=user_id).exclude(id=staff.id).exists():
                    raise DomainError(code="staff_login_taken")
            before, staff.user_id = staff.user_id, user_id
            staff.save(update_fields=["user"])
            audit("staff.login", tenant_id=request.tenant_id, actor=request.user, obj=staff, data={"from": before, "to": user_id})
        return Response(self._out(staff))


class MyWorkView(TenantAPIView):
    """One day of the signed-in person's own work: hours, time off, their appointments, and their commission when allowed."""
    required_feature = "management_app"

    @extend_schema(parameters=[OpenApiParameter("date", str)], responses=dict)
    def get(self, request):
        me = person_of(request.user)
        if me is None:
            raise NotFound()
        today = business_date()
        try:
            day = date.fromisoformat(request.query_params.get("date") or today.isoformat())
        except ValueError:
            raise DomainError(code="bad_dates")
        if abs((day - today).days) > AHEAD:
            raise DomainError(code="date_out_of_range")
        branches = request.membership.branch_ids()
        hours = WorkingHours.objects.filter(staff=me).select_related("branch").order_by("weekday", "starts_at")
        out = {"today": today, "date": day, "name_ar": me.full_name_ar, "name_en": me.full_name_en,
               "hours": [{"weekday": h.weekday, "starts_at": h.starts_at.strftime("%H:%M"), "ends_at": h.ends_at.strftime("%H:%M"),
                          "branch_name": h.branch.name_ar, "branch_name_en": h.branch.name_en} for h in hours],
               "time_off": [{"starts_at": t.starts_at, "ends_at": t.ends_at, "reason": t.reason}
                            for t in TimeOff.objects.filter(staff=me, ends_at__date__gte=today).order_by("starts_at")[:20]],
               "appointments": None, "commission": None}
        if "appointments" in resolve.anywhere(request.tenant_id):
            out["appointments"] = self._appointments(me, day, branches)
        if request.membership.has_perm(OWN):
            entries = CommissionEntry.objects.filter(staff=me).order_by("-id")[:20]
            out["commission"] = {"month": str(commissions.month_earned([me.id])[me.id].quantize(commissions.balance(me))), "balance": str(commissions.balance(me)),
                                 "recent": [{"kind": e.kind, "amount": str(e.amount), "reference": e.reference, "created_at": e.created_at} for e in entries]}
        return Response(out)

    def _appointments(self, me, day, branches):
        """Only this person's part of each visit. No phone number: nobody's own work needs it."""
        from apps.booking.models import AppointmentItem
        q = AppointmentItem.objects.filter(staff=me, active=True, appointment__business_date=day)
        if branches is not None:
            q = q.filter(appointment__branch_id__in=branches)
        out = []
        for i in q.select_related("service", "appointment__customer", "appointment__beneficiary", "appointment__branch").order_by("starts_at"):
            a = i.appointment
            who = a.beneficiary.full_name if a.beneficiary_id else a.customer.full_name if a.customer_id else a.walk_in_name
            out.append({"id": i.id, "starts_at": i.starts_at, "ends_at": i.ends_at, "service_name_ar": i.service.name_ar, "service_name_en": i.service.name_en,
                        "who": who, "status": a.status, "notes": a.notes, "branch_name": a.branch.name_ar, "branch_name_en": a.branch.name_en})
        return out
