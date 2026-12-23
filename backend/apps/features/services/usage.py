"""How much of its plan a company uses, for the owner and the platform. Counts only, no business content."""
from apps.features.models import LIMITS
from apps.platform.models import Subscription
from apps.platform.services.limits import _configured


def _counts(tenant_id) -> dict:
    from apps.inventory.models import Product
    from apps.pos.models import PosDevice
    from apps.staff.models import StaffMember
    from apps.tenancy.models import Branch, Membership
    return {"branches": Branch.unscoped.filter(tenant_id=tenant_id, is_active=True).count(),
            "staff": StaffMember.unscoped.filter(tenant_id=tenant_id, is_active=True).count(),
            "users": Membership.objects.filter(tenant_id=tenant_id, is_active=True).count(),
            "products": Product.unscoped.filter(tenant_id=tenant_id, is_active=True).count(),
            "pos_devices": PosDevice.unscoped.filter(tenant_id=tenant_id, is_active=True).count()}


def usage(tenant_id) -> dict:
    sub = Subscription.objects.select_related("plan").filter(tenant_id=tenant_id).first()
    limits = {"branches": sub.plan.max_branches, "staff": sub.plan.max_staff} if sub else {}
    if sub:
        limits |= {k: _configured(tenant_id, sub.plan_id, k) for k in LIMITS}
    return {k: {"used": n, "limit": limits.get(k)} for k, n in _counts(tenant_id).items()}
