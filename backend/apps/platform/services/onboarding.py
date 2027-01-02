"""Create a tenant with its first legal entity, branches, default roles, owner, chart of accounts and fiscal year."""
from dataclasses import dataclass, field

import datetime

from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from apps.accounting.services.ledger import create_fiscal_year, install_chart
from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from django.conf import settings

from apps.platform.middleware import on_shop_domain
from apps.platform.models import Plan, Subscription, TenantDomain
from apps.identity.models import User
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, LegalEntity, Membership, Role, Tenant
from apps.tenancy.permissions_catalog import ROLE_TEMPLATES


@dataclass
class BranchSpec:
    name_ar: str
    code: str
    business_type: str
    name_en: str = ""
    activity: str = ""       # blank → the company's


@dataclass
class OnboardingSpec:
    tenant_name: str
    owner_email: str
    owner_name: str
    legal_name_ar: str
    business_type: str
    branches: list[BranchSpec] = field(default_factory=list)
    legal_name_en: str = ""
    commercial_registration: str = ""
    plan_code: str = "basic"
    owner_password: str | None = None  # None → unusable password + invitation (email delivery is phase 2)
    subdomain: str = ""      # chosen <name>.<base>; blank → from the English name
    owner_phone: str = ""    # the owner's mobile: WhatsApp codes, and signing in with the phone instead of the email
    training: bool = False   # start in training mode (what the platform console does for every new salon)
    activity: str = ""       # business activity (apps/features); blank → a salon as before, by business_type
    features: list[str] | None = None        # chosen in the wizard; None → the activity's defaults
    payment_methods: list[dict] = field(default_factory=list)   # the company's own methods {name_ar, name_en?, needs_reference?}
    base_currency: str = "KWD"
    fiscal_year_start_month: int = 1
    in_review: bool = False  # opened by its owner on the site: a neutral address, off until our team approves; read-only after the trial
    custom_domain: str = ""  # optional own domain (plans with custom_domain); added inactive until its DNS points to us


def check_subdomain(name: str) -> str:
    """The salon's address label: lower-case letters, digits and hyphens; not reserved, not taken. Returns it cleaned."""
    import re
    from apps.platform.models import TenantDomain
    label = (name or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?", label) or len(label) < 3:
        raise DomainError(code="subdomain_invalid")
    if label in settings.RESERVED_SUBDOMAINS:
        raise DomainError(code="domain_reserved")
    if Tenant.objects.filter(slug=label).exists() or TenantDomain.objects.filter(host=f"{label}.{settings.TENANT_BASE_DOMAIN}").exists():
        raise DomainError(code="domain_taken")
    return label


def onboard_tenant(spec: OnboardingSpec, actor=None) -> Tenant:
    plan = Plan.objects.filter(code=spec.plan_code, is_active=True).first()
    if plan is None:
        raise DomainError(code="plan_unknown", message=f"Unknown plan {spec.plan_code}")
    if spec.activity:        # the activity decides the business type of the company and of each branch
        from apps.features.services.manage import activity as find_activity
        spec.business_type = find_activity(spec.activity).business_type
        for b in spec.branches:
            b.business_type = find_activity(b.activity or spec.activity).business_type
    if len(spec.branches) > plan.max_branches:
        raise DomainError(code="plan_limit_branches", details={"limit": plan.max_branches, "plan": plan.code})
    with transaction.atomic():
        base = slugify(spec.legal_name_en or spec.tenant_name, allow_unicode=False) or "tenant"
        slug, n = base, 1
        if spec.subdomain:
            slug = base = check_subdomain(spec.subdomain)
        while Tenant.objects.filter(slug=slug).exists() or slug in settings.RESERVED_SUBDOMAINS:
            n += 1
            slug = f"{base}-{n}"
        tenant = Tenant.objects.create(name=spec.tenant_name, slug=slug, default_business_type=spec.business_type,
                                       training=spec.training, in_review=spec.in_review, self_opened=spec.in_review)
        TenantDomain.objects.create(tenant=tenant, host=f"{slug}.{settings.TENANT_BASE_DOMAIN}",
                                    kind=TenantDomain.Kind.SUBDOMAIN, is_active=not spec.in_review,
                                    activated_at=None if spec.in_review else timezone.now())
        if spec.custom_domain:
            if not plan.custom_domain:
                raise DomainError(code="plan_no_custom_domain", details={"plan": plan.code})
            host = spec.custom_domain.strip().lower().rstrip(".")
            if host.endswith("." + settings.TENANT_BASE_DOMAIN) or host in settings.PLATFORM_HOSTS or host == settings.TENANT_BASE_DOMAIN or on_shop_domain(host):
                raise DomainError(code="domain_reserved")
            if TenantDomain.objects.filter(host=host).exists():
                raise DomainError(code="domain_taken")
            TenantDomain.objects.create(tenant=tenant, host=host, kind=TenantDomain.Kind.CUSTOM, is_active=False)
        if not spec.in_review:
            from apps.platform.services import coolify
            coolify.request_sync()
        today = timezone.localdate()
        Subscription.objects.create(tenant=tenant, plan=plan, started_on=today, trial_closes=spec.in_review,
                                    current_period_end=today + datetime.timedelta(days=_trial_days()))
        with tenant_context(tenant.id):
            entity = LegalEntity.objects.create(name_ar=spec.legal_name_ar, name_en=spec.legal_name_en,
                                                commercial_registration=spec.commercial_registration,
                                                base_currency=spec.base_currency, fiscal_year_start_month=spec.fiscal_year_start_month)
            own_activity = {}
            for b in spec.branches or [BranchSpec(name_ar="الفرع الرئيسي", name_en="Main branch", code="MAIN",
                                                  business_type=spec.business_type)]:
                br = Branch.objects.create(legal_entity=entity, name_ar=b.name_ar, name_en=b.name_en, code=b.code,
                                      business_type=b.business_type)
                if b.activity:
                    own_activity[br.id] = b.activity
            roles = {key: Role.objects.create(key=key, name_ar=t["name_ar"], name_en=t["name_en"],
                                              permissions=sorted(t["permissions"]), is_system=True)
                     for key, t in ROLE_TEMPLATES.items()}
            from apps.identity.services.accounts import owner_phone_for, refuse_platform
            owner = User.objects.select_for_update().filter(email=spec.owner_email.lower()).first()
            refuse_platform(owner)
            phone = owner_phone_for(spec.owner_phone, except_user_id=owner.id if owner else None)
            if owner is None:
                # two-step verification is the owner's choice (they can turn it on from Settings); platform staff keep it mandatory
                owner = User.objects.create_user(spec.owner_email, spec.owner_password, full_name=spec.owner_name, phone=phone)
                existed = False
            else:
                existed = True
            m = Membership.objects.create(user=owner, tenant=tenant, role=roles["owner"], all_branches=True)
            if existed:   # the account may have been made by another company: its person accepts first
                from apps.identity.services import joining
                joining.ask(m, phone)
            install_chart(entity)
            create_fiscal_year(entity, _fiscal_year(spec.fiscal_year_start_month))
            if spec.activity:
                from apps.features.services.provision import provision
                provision(tenant, activity=spec.activity, branch_activities=own_activity, features=spec.features,
                          payment_methods=spec.payment_methods, actor=actor)
            audit("tenant.onboarded", tenant_id=tenant.id, actor=actor, obj=tenant,
                  data={"entity": entity.id, "branches": [b.code for b in spec.branches], "plan": plan.code, "activity": spec.activity})
        return tenant


def _fiscal_year(start_month: int) -> int:
    """The fiscal year today falls in: before its first month it is still last year's."""
    today = timezone.localdate()
    return today.year if today.month >= start_month else today.year - 1


def _trial_days() -> int:
    from apps.platform.models import PlatformSettings
    return PlatformSettings.get().trial_days or 30
