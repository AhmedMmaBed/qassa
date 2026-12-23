"""Which features a company or a branch can use right now, and why not when it cannot. Called on the server for every
request to a gated endpoint; the screens show the same answer from /api/v1/features."""
from dataclasses import dataclass, field

from django.db.models import Q
from django.utils import timezone

from apps.core.errors import DomainError
from apps.features.models import (Activity, BranchFeature, BranchProfile, Feature, FeatureGrant, PlanFeature, TenantFeature, TenantProfile)
from apps.tenancy.context import remember


class FeatureDisabled(DomainError):
    status_code = 403
    code = "feature_disabled"


@dataclass
class Resolution:
    activity: Activity | None
    pos_mode: str
    usable: set = field(default_factory=set)
    why: dict = field(default_factory=dict)      # code -> reason it is off
    entitled: set = field(default_factory=set)


def _tenant_features(tenant_id):
    """Rows needed for the decision: (features by code, entitled codes, company settings by feature id)."""
    now = timezone.now()
    feats = {f.code: f for f in Feature.objects.all()}
    ids = set(PlanFeature.objects.filter(plan__subscription__tenant_id=tenant_id).values_list("feature_id", flat=True))
    ids |= set(FeatureGrant.objects.filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now), tenant_id=tenant_id, ended_at__isnull=True,
                                           starts_at__lte=now).values_list("feature_id", flat=True))
    settings = {s.feature_id: s for s in TenantFeature.objects.filter(tenant_id=tenant_id)}
    return feats, {c for c, f in feats.items() if f.baseline or f.id in ids}, settings


def _close(state, feats):
    """Switch off whatever depends on something that is off, until nothing changes."""
    changed = True
    while changed:
        changed = False
        for code, reason in state.items():
            if reason is None and (missing := next((r for r in feats[code].requires if state.get(r, "unknown") is not None), None)):
                state[code], changed = f"needs:{missing}", True


def resolve(tenant_id: int, branch_id: int | None = None) -> Resolution:
    """Asked several times by every sale: worked out once for each request, and again after any change to the features (see signals)."""
    return remember(("features", tenant_id, branch_id or None), lambda: _resolve(tenant_id, branch_id))


def _resolve(tenant_id: int, branch_id: int | None = None) -> Resolution:
    feats, entitled, settings = _tenant_features(tenant_id)
    profile = TenantProfile.objects.select_related("activity").filter(tenant_id=tenant_id).first()
    activity, mode = (profile.activity, profile.pos_mode or profile.activity.pos_mode) if profile else (None, "salon")
    at_branch = {}
    if branch_id:
        bp = BranchProfile.unscoped.select_related("activity").filter(tenant_id=tenant_id, branch_id=branch_id).first()
        if bp and bp.activity_id:
            activity, mode = bp.activity, bp.activity.pos_mode
        if bp and bp.pos_mode:
            mode = bp.pos_mode
        at_branch = dict(BranchFeature.unscoped.filter(tenant_id=tenant_id, branch_id=branch_id).values_list("feature_id", "enabled"))
    state = {}
    for code, f in feats.items():
        s = settings.get(f.id)
        default = code in activity.features if activity else f.baseline
        on = s.enabled if s and s.enabled is not None else default
        if s is None or s.enabled is not False:      # a branch cannot turn on what the company turned off
            on = at_branch.get(f.id, on)
        state[code] = ("inactive" if not f.is_active else "not_in_plan" if code not in entitled else "blocked" if s and s.blocked
                       else "needs_approval" if f.regulated and not (s and s.approved) else None if on else "off")
    _close(state, feats)
    return Resolution(activity, mode, {c for c, r in state.items() if r is None}, {c: r for c, r in state.items() if r}, entitled)


def has(tenant_id: int, code: str, branch_id: int | None = None) -> bool:
    return code in resolve(tenant_id, branch_id).usable


def require(tenant_id: int, *codes: str, branch_id: int | None = None) -> Resolution:
    res = resolve(tenant_id, branch_id)
    for code in codes:
        if code not in res.usable:
            raise FeatureDisabled(message=f"Feature {code} is not available", details={"feature": code, "reason": res.why.get(code, "unknown")})
    return res


def anywhere(tenant_id: int) -> set[str]:
    """Usable for the company or in at least one branch: what company-wide screens (products, reports) may show."""
    out = set(resolve(tenant_id).usable)
    special = set(BranchProfile.unscoped.filter(tenant_id=tenant_id).values_list("branch_id", flat=True))
    special |= set(BranchFeature.unscoped.filter(tenant_id=tenant_id, enabled=True).values_list("branch_id", flat=True))
    for branch_id in special:
        out |= resolve(tenant_id, branch_id).usable
    return out
