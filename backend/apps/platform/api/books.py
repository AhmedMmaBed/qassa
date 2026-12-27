"""The platform company's finance department: its accountants, and their way into a customer's books to review and correct them.
An access is for one company, for a limited time and a written reason; everything done during it is in that company's audit log.
Posted entries stay protected as for everyone: they are corrected by a reversal or by cancelling their document."""
from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.models import AuditLog
from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.identity.models import User
from apps.identity.services import accounts
from apps.platform.api.console import SupportIn, may_enter_books, start_access
from apps.platform.models import SupportAccess
from apps.tenancy.api.base import IsPlatformBooks, IsPlatformStaff
from apps.tenancy.models import Membership, Tenant

BOOKS_MINUTES = 120
BOOKS = SupportAccess.Kind.BOOKS


def _person(u) -> dict:
    return {"id": u.id, "full_name": u.full_name, "email": u.email, "phone": u.phone, "ready": u.has_usable_password()}


class PlatformBooksView(APIView):
    """Platform staff see the accountants and every access; an accountant sees the companies and their own accesses."""
    permission_classes = [IsPlatformBooks]

    @extend_schema(responses=dict)
    def get(self, request):
        me = request.user
        log = SupportAccess.objects.filter(kind=BOOKS).select_related("staff", "tenant").order_by("-id")
        if not me.is_platform_staff:
            log = log.filter(staff=me)
        now = timezone.now()
        return Response({
            "can_enter": may_enter_books(me), "can_appoint": me.is_platform_staff, "minutes": BOOKS_MINUTES,
            "accountants": [_person(u) for u in User.objects.filter(is_platform_accountant=True).order_by("id")] if me.is_platform_staff else [],
            "companies": [{"id": t.id, "name": t.name, "slug": t.slug, "status": t.status, "business_type": t.default_business_type, "training": t.training}
                          for t in Tenant.objects.order_by("name", "id")] if may_enter_books(me) else [],
            "accesses": [{"id": a.id, "who": a.staff.full_name or a.staff.email, "tenant_id": a.tenant_id, "company": a.tenant.name, "reason": a.reason,
                          "started_at": a.started_at, "ended_at": a.ended_at or (a.expires_at if a.expires_at <= now else None)} for a in log[:50]]})


def _former(u) -> bool:
    """Only an account that was made for this job may be used for it again."""
    return (u.is_active and not accounts.of_platform(u) and not Membership.objects.filter(user=u).exists()
            and AuditLog.objects.filter(action="platform.accountant_added", object_type="User", object_id=str(u.pk)).exists())


class AccountantIn(serializers.Serializer):
    full_name = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")


class AccountantsView(APIView):
    permission_classes = [IsPlatformStaff]

    @extend_schema(request=AccountantIn, responses={201: dict})
    def post(self, request):
        from apps.customers.services.phone import normalize_phone
        s = AccountantIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        phone = normalize_phone(v["phone"]) if v["phone"].strip() else ""
        with transaction.atomic():
            u = User.objects.select_for_update().filter(email__iexact=v["email"]).first()
            if u is None:
                u = User.objects.create_user(v["email"], None, full_name=v["full_name"], phone=phone)
            elif not _former(u):
                raise DomainError(code="accountant_email_used")
            else:   # appointed again: a new password, which also ends every session opened before
                u.set_unusable_password()
                u.full_name, u.phone = v["full_name"], phone
            u.is_platform_accountant = u.mfa_required = True
            u.save(update_fields=["is_platform_accountant", "mfa_required", "password", "full_name", "phone"])
            audit("platform.accountant_added", actor=request.user, obj=u)
        link = {**accounts.deliver(u, "invite"), "email": u.email, "purpose": "invite"}
        return Response({**_person(u), "invite": link}, status=status.HTTP_201_CREATED)


class AccountantView(APIView):
    permission_classes = [IsPlatformStaff]

    @extend_schema(operation_id="v1_platform_books_accountant_send_link", request=None, responses=dict, description="Sends the link to set or reset the password again.")
    def post(self, request, pk):
        u = get_object_or_404(User.objects.filter(is_platform_accountant=True, is_active=True, is_platform_staff=False, is_superuser=False), pk=pk)
        purpose = "reset" if u.has_usable_password() else "invite"
        out = accounts.deliver(u, purpose)
        audit(f"platform.accountant_{purpose}", actor=request.user, obj=u, data={"channel": out["channel"]})
        return Response({**out, "email": u.email, "purpose": purpose})

    @extend_schema(responses={204: None}, description="Takes the right away and ends any access in use.")
    def delete(self, request, pk):
        with transaction.atomic():
            u = get_object_or_404(User.objects.select_for_update().filter(is_platform_accountant=True), pk=pk)
            u.is_platform_accountant = False
            u.save(update_fields=["is_platform_accountant"])
            SupportAccess.objects.filter(staff=u, kind=BOOKS, ended_at__isnull=True).update(ended_at=timezone.now())
            audit("platform.accountant_removed", actor=request.user, obj=u)
        return Response(status=status.HTTP_204_NO_CONTENT)


class BooksAccessView(APIView):
    """The accountant opens one company's books, or leaves them."""
    permission_classes = [IsPlatformBooks]

    @extend_schema(request=SupportIn, responses={201: dict})
    def post(self, request, pk):
        if not may_enter_books(request.user):
            raise PermissionDenied("Only a platform accountant opens the books")
        tenant = get_object_or_404(Tenant.objects.all(), pk=pk)
        s = SupportIn(data=request.data)
        s.is_valid(raise_exception=True)
        acc = start_access(request.user, tenant, s.validated_data["reason"], BOOKS, BOOKS_MINUTES)
        return Response({"tenant_id": tenant.id, "expires_at": acc.expires_at}, status=status.HTTP_201_CREATED)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        n = SupportAccess.objects.filter(staff=request.user, tenant_id=pk, kind=BOOKS, ended_at__isnull=True).update(ended_at=timezone.now())
        if n:
            audit("platform.books_access_ended", tenant_id=pk, actor=request.user, acting_as_support=True)
        return Response(status=status.HTTP_204_NO_CONTENT)
