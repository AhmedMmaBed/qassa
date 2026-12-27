"""First configuration of a new company for its business activity. Runs inside the onboarding transaction and the
company's context, once. Creates setup only: never sample products, customers or sales."""
from django.db import transaction

from apps.core.errors import DomainError
from apps.features.models import BranchProfile, TenantFeature, TenantProfile
from apps.features.services import manage, resolve


def _catalogue(act):
    """The activity's own sections and units, to rename or remove."""
    from apps.inventory.models import ProductCategory
    from apps.inventory.services.units import ensure_units
    ensure_units(act.units)
    for i, (ar, en) in enumerate(act.categories):
        ProductCategory.objects.create(name_ar=ar, name_en=en, sort=i)


@transaction.atomic
def provision(tenant, *, activity: str, branch_activities: dict[int, str], features: list[str] | None, payment_methods: list[dict], actor):
    act = manage.activity(activity)
    TenantProfile.objects.create(tenant=tenant, activity=act)
    if features is not None:       # chosen in the wizard: the difference from the activity's defaults is stored
        wanted = set(features)
        for code in sorted(wanted ^ set(act.features)):
            TenantFeature.objects.create(tenant=tenant, feature=manage.feature(code), enabled=code in wanted)
    res = resolve.resolve(tenant.id)
    if features is not None and (missing := [c for c in features if c not in res.usable]):
        raise DomainError(code="feature_not_available", details={"features": {c: res.why.get(c, "unknown") for c in missing}})
    for branch_id, code in branch_activities.items():
        if code != activity:
            BranchProfile.objects.create(branch_id=branch_id, activity=manage.activity(code))
    if act.business_type == "retail":
        _catalogue(act)
    from apps.pos.models import PaymentMethod
    for i, m in enumerate(payment_methods):
        PaymentMethod.objects.create(name_ar=m["name_ar"], name_en=m.get("name_en", ""), needs_reference=m.get("needs_reference", False), sort=i)
    return res
