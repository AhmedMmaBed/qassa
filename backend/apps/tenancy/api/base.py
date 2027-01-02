"""Base classes for tenant-scoped API views.

The client chooses a tenant with the `X-Tenant` header (tenant id). The server only accepts it if the
authenticated user has an active membership there; otherwise 403. The tenant id is never read from the body.
"""
import time

from rest_framework import permissions
from rest_framework.exceptions import PermissionDenied
from rest_framework.views import APIView

from apps.tenancy.services.review import InReview
from apps.tenancy.context import set_context, set_register
from apps.tenancy.models import Membership

WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
# all the platform accountant may write in a customer's company: entries, documents of the accounts, periods and accounting setup
BOOKS_WRITES = frozenset({"accounting.journal.post", "accounting.journal.reverse", "accounting.period.close", "accounting.setup"})


class TenantAPIView(APIView):
    required_feature: str | None = None        # e.g. "barcode": refused with feature_disabled when the company cannot use it
    closed_in_review: tuple[str, ...] = ()     # methods refused while our team has not looked at a company opened on the site
    # e.g. {"GET": "accounting.view", "POST": "accounting.journal.post"}; a tuple means any one of them is enough
    required_permissions: dict[str, str | tuple[str, ...]] = {}

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)  # authentication, throttling
        raw = request.headers.get("X-Tenant", "")
        if not raw.isdigit():
            raise PermissionDenied("X-Tenant header is required")
        pin = pin_scope(request)
        if pin and int(raw) != pin["tenant"]:
            raise PermissionDenied("A PIN sign-in is limited to its salon")
        if getattr(request, "domain_tenant_id", None) and int(raw) != request.domain_tenant_id:
            raise PermissionDenied("This address belongs to another salon")
        membership = (Membership.objects.select_related("role", "tenant")
                      .filter(user=request.user, tenant_id=int(raw), is_active=True).first())
        support = False
        if membership is None:
            membership = support_membership(request.user, int(raw))
            support = membership is not None
        if membership is None:
            raise PermissionDenied("No access to this tenant")
        perm = self.required_permissions.get(request.method)
        any_of = (perm,) if isinstance(perm, str) else perm
        if support and request.method in WRITE_METHODS and not (membership.role.key == "books" and BOOKS_WRITES.intersection(any_of or ())):
            raise PermissionDenied("Support access is read-only")
        tenant = membership.tenant
        if tenant.status == tenant.Status.SUSPENDED:
            raise PermissionDenied("Tenant is suspended")
        if request.method in WRITE_METHODS and not tenant.writable:
            raise PermissionDenied("Tenant is read-only")
        if tenant.in_review and request.method in self.closed_in_review:
            raise InReview()
        if pin:   # signed in with a PIN at a till: that branch only, whatever the member's wider access; before the permission check,
            # because a manager's PIN session has fewer permissions
            membership.pin_branch_id = pin["branch"]
        if any_of and not any(membership.has_perm(p) for p in any_of):
            raise PermissionDenied(f"Missing permission: {' or '.join(any_of)}")
        request.tenant_id = tenant.id
        request.membership = membership
        request.support_access = support
        set_context(tenant.id, membership)
        till = request.headers.get("X-Register", "")
        set_register(int(till) if till.isdigit() and len(till) < 10 else None)   # only looked up inside this company and branch
        request.required_feature = self.required_feature
        if self.required_feature:
            from apps.features.services import resolve
            if self.required_feature not in resolve.anywhere(tenant.id):
                resolve.require(tenant.id, self.required_feature)   # raises with the reason


def support_membership(user, tenant_id):
    """An unsaved membership (every *view* permission, all branches) for someone of the platform with an active access to this
    tenant. Writes are refused before any view code runs, except those of the accounts for the platform accountant."""
    from apps.platform.api.console import active_support
    from apps.tenancy.models import Role
    from apps.tenancy.permissions_catalog import ALL
    acc = active_support(user, tenant_id).first()
    if acc is None:
        return None
    views = {p for p in ALL if ".view" in p}
    if acc.kind == acc.Kind.BOOKS:
        role = Role(tenant_id=tenant_id, key="books", name_ar="محاسب المنصة", name_en="Platform accountant", permissions=sorted(views | BOOKS_WRITES))
    else:
        role = Role(tenant_id=tenant_id, key="support", name_ar="دعم فني (قراءة فقط)", name_en="Support (read-only)", permissions=sorted(views))
    return Membership(user=user, tenant=acc.tenant, role=role, all_branches=True, is_active=True)


def pin_scope(request):
    """{tenant, branch} when this session was opened with a till PIN, else None."""
    try:
        return request.session.get("pin_scope")
    except AttributeError:
        return None


PASSWORD_AT, FRESH = "password_at", 600


def signed_in_by_password(request):
    """Called by the password sign-in itself, its second step included; never by a till PIN."""
    request.session[PASSWORD_AT] = int(time.time())


def just_signed_in(request) -> bool:
    """The password was typed in this session in the last ten minutes."""
    at = request.session.get(PASSWORD_AT)
    return not pin_scope(request) and isinstance(at, int) and 0 <= time.time() - at < FRESH


class IsPlatformStaff(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_platform_staff and not pin_scope(request))


class IsPlatformBooks(permissions.BasePermission):
    """Platform staff, who appoint the platform accountants, and the accountants themselves."""
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and (u.is_platform_staff or u.is_platform_accountant) and not pin_scope(request))


def branch_for(request, branch_id):
    """The branch, if it belongs to the tenant and the member may act on it; otherwise a clear error."""
    from apps.core.errors import DomainError
    from apps.tenancy.models import Branch
    try:
        branch = Branch.objects.select_related("legal_entity").filter(id=int(branch_id), is_active=True).first()
    except (TypeError, ValueError):
        branch = None
    if branch is None:
        raise DomainError(code="branch_unknown")
    allowed = request.membership.branch_ids()
    if allowed is not None and branch.id not in allowed:
        raise PermissionDenied("No access to this branch")
    if getattr(request, "required_feature", None):
        from apps.features.services.resolve import require
        require(branch.tenant_id, request.required_feature, branch_id=branch.id)
    return branch
