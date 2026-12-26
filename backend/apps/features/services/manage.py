"""Changing plans' features, companies' features and their activity. Every change is audited."""
from django.db import transaction
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.tenancy.context import forget
from apps.features.models import (LIMITS, Activity, BranchFeature, BranchProfile, Feature, FeatureGrant, PlanFeature, PlanLimit, TenantFeature,
                                  TenantLimit, TenantProfile)


def feature(code) -> Feature:
    f = Feature.objects.filter(code=code).first()
    if f is None:
        raise DomainError(code="feature_unknown", details={"feature": code})
    return f


def activity(code) -> Activity:
    a = Activity.objects.filter(code=code, is_active=True, industry__is_active=True).first()
    if a is None:
        raise DomainError(code="activity_unknown", details={"activity": code})
    return a


def check_dependencies(codes: set[str]):
    """A set of features sold together must contain what each of them needs (baseline ones are always there)."""
    feats = {f.code: f for f in Feature.objects.all()}
    unknown = codes - feats.keys()
    if unknown:
        raise DomainError(code="feature_unknown", details={"feature": sorted(unknown)[0]})
    have = codes | {c for c, f in feats.items() if f.baseline}
    for c in sorted(codes):
        missing = [r for r in feats[c].requires if r not in have]
        if missing:
            raise DomainError(code="feature_dependency", details={"feature": c, "needs": missing})
    return {c: feats[c] for c in codes}


def check_no_cycle(code: str, requires: list[str]):
    graph = {f.code: f.requires for f in Feature.objects.all()}
    if unknown := set(requires) - graph.keys():
        raise DomainError(code="feature_unknown", details={"feature": sorted(unknown)[0]})
    graph[code] = requires
    seen, todo = set(), list(requires)
    while todo:
        c = todo.pop()
        if c == code:
            raise DomainError(code="feature_cycle", details={"feature": code})
        if c not in seen:
            seen.add(c)
            todo += graph.get(c, [])


def _clean_limits(limits: dict) -> dict:
    for k in limits:
        if k not in LIMITS:
            raise DomainError(code="limit_unknown", details={"limit": k})
    return limits


@transaction.atomic
def set_plan(plan, *, codes=None, limits=None, actor):
    if codes is not None:
        feats = check_dependencies(set(codes))
        PlanFeature.objects.filter(plan=plan).exclude(feature__code__in=codes).delete()
        for f in feats.values():
            PlanFeature.objects.get_or_create(plan=plan, feature=f)
    if limits is not None:
        _clean_limits(limits)
        for k, v in limits.items():
            if v is None:
                PlanLimit.objects.filter(plan=plan, key=k).delete()
            else:
                PlanLimit.objects.update_or_create(plan=plan, key=k, defaults={"value": v})
    audit("platform.plan.features", actor=actor, obj=plan, data={"features": sorted(codes) if codes is not None else None, "limits": limits})


@transaction.atomic
def set_activity(tenant, code: str, *, actor, pos_mode="") -> TenantProfile:
    p, _ = TenantProfile.objects.update_or_create(tenant=tenant, defaults={"activity": activity(code), "pos_mode": pos_mode})
    audit("tenant.activity", tenant_id=tenant.id, actor=actor, obj=tenant, data={"activity": code, "pos_mode": pos_mode})
    return p


@transaction.atomic
def set_tenant_feature(tenant, code: str, *, actor, reason="", **values) -> TenantFeature:
    row, _ = TenantFeature.objects.get_or_create(tenant=tenant, feature=feature(code))
    for k, v in values.items():
        setattr(row, k, v)
    row.save(update_fields=list(values))
    audit("tenant.feature", tenant_id=tenant.id, actor=actor, obj=tenant, reason=reason, data={"feature": code, **values})
    return row


@transaction.atomic
def grant(tenant, code: str, *, source: str, actor, expires_at=None, monthly_price=0, note="") -> FeatureGrant:
    """Give a feature outside the plan and switch it on. A grant that ran out is ended first."""
    f = feature(code)
    now = timezone.now()
    if expires_at is not None and expires_at <= now:
        raise DomainError(code="grant_expiry_past")
    if source == FeatureGrant.Source.TRIAL and expires_at is None:
        raise DomainError(code="trial_needs_end")
    live = FeatureGrant.objects.select_for_update().filter(tenant=tenant, feature=f, ended_at__isnull=True).first()
    if live and (live.expires_at is None or live.expires_at > now):
        raise DomainError(code="grant_exists", details={"feature": code})
    if live:
        live.ended_at = live.expires_at
        live.save(update_fields=["ended_at"])
    g = FeatureGrant.objects.create(tenant=tenant, feature=f, source=source, starts_at=now, expires_at=expires_at,
                                    monthly_price=monthly_price, note=note, created_by=actor)
    TenantFeature.objects.update_or_create(tenant=tenant, feature=f, defaults={"enabled": True})
    audit("tenant.feature_granted", tenant_id=tenant.id, actor=actor, obj=g, reason=note,
          data={"feature": code, "source": source, "until": expires_at.isoformat() if expires_at else None, "price": str(monthly_price)})
    return g


def end_grant(tenant, code: str, *, actor, reason: str):
    if not reason.strip():
        raise DomainError(code="reason_required")
    n = FeatureGrant.objects.filter(tenant=tenant, feature=feature(code), ended_at__isnull=True).update(ended_at=timezone.now())
    forget()
    if not n:
        raise DomainError(code="grant_unknown", details={"feature": code})
    audit("tenant.feature_grant_ended", tenant_id=tenant.id, actor=actor, obj=tenant, reason=reason, data={"feature": code})


@transaction.atomic
def set_tenant_limits(tenant, limits: dict, *, actor):
    for k, v in _clean_limits(limits).items():
        if v is None:
            TenantLimit.objects.filter(tenant=tenant, key=k).delete()
        else:
            TenantLimit.objects.update_or_create(tenant=tenant, key=k, defaults={"value": v})
    audit("tenant.limits", tenant_id=tenant.id, actor=actor, obj=tenant, data=limits)


@transaction.atomic
def set_branch(branch, *, actor, activity_code=None, pos_mode=None, features: dict | None = None, site=None, platform=False):
    """Runs inside the company's context. features: {code: true | false | null (follow the company)}"""
    if activity_code is not None or pos_mode is not None or site is not None:
        p, _ = BranchProfile.objects.get_or_create(branch=branch)
        if activity_code is not None:
            p.activity = activity(activity_code) if activity_code else None
        if pos_mode is not None:
            p.pos_mode = pos_mode
        if site is not None:
            if site == "coop" and p.site != "coop" and not platform:     # it lifts bans, so the licence is seen first
                raise DomainError(code="site_by_platform")
            p.site = site
        p.save()
    for code, on in (features or {}).items():
        if on is None:
            BranchFeature.objects.filter(branch=branch, feature=feature(code)).delete()
        else:
            BranchFeature.objects.update_or_create(branch=branch, feature=feature(code), defaults={"enabled": on})
    audit("branch.features", tenant_id=branch.tenant_id, actor=actor, obj=branch,
          data={"activity": activity_code, "pos_mode": pos_mode, "features": features or {}, **({"site": site} if site is not None else {})})
