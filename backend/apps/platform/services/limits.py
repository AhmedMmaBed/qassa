"""Plan limits enforced on the server when branches or staff are added.

Concurrency: the subscription row is locked (SELECT ... FOR UPDATE) before the
current usage is counted, so two parallel creations for the same tenant are
serialised and cannot both pass the check and together exceed the plan limit
(TOCTOU). The caller MUST already be inside transaction.atomic() and MUST keep
the row locked through its own create/save; pass `current` as a callable so the
count is taken AFTER the lock is held, inside the same transaction.
"""
from apps.core.errors import DomainError
from apps.platform.models import Subscription


def check_limit(tenant_id: int, kind: str, current):
    # of=("self",): lock only the subscription row, not the joined plan row.
    sub = (Subscription.objects.select_for_update(of=("self",)).select_related("plan")
           .filter(tenant_id=tenant_id).first())
    if sub is None:
        raise DomainError(code="no_subscription", message="Tenant has no subscription plan")
    limit = plan_limit(sub, kind)
    if limit is None:   # no limit set for this kind
        return
    count = current() if callable(current) else current  # callable -> counted under the lock
    if count >= limit:
        raise DomainError(code=f"plan_limit_{kind}", message=f"Plan allows {limit} {kind}",
                          details={"limit": limit, "plan": sub.plan.code})


def plan_limit(sub, kind: str) -> int | None:
    """What the plan (or the company's own agreement) allows, and what was bought on top."""
    from apps.platform.services.billing import bought
    limit = (sub.plan.max_branches if kind == "branches" else sub.plan.max_staff if kind == "staff"
             else _configured(sub.tenant_id, sub.plan_id, kind))
    return None if limit is None else limit + bought(sub, kind)


def _configured(tenant_id: int, plan_id: int, kind: str) -> int | None:
    """Limits added with the feature system: the company's own agreement first, then the plan's."""
    from apps.features.models import PlanLimit, TenantLimit
    own = TenantLimit.objects.filter(tenant_id=tenant_id, key=kind).values_list("value", flat=True).first()
    return own if own is not None else PlanLimit.objects.filter(plan_id=plan_id, key=kind).values_list("value", flat=True).first()
