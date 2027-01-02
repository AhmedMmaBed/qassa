"""An owner opens a company alone on the site: details, a code on WhatsApp, a password.

The visitor chooses names and an activity, nothing else: the plan, the trial, the address and every permission come from here. The
company starts in training and in review (apps/tenancy/services/review.py) until our team approves it.
A sign-up is found only by the secret its browser holds. Whether a phone already has an account is told only to whoever proved the phone."""
import hashlib
import re
import secrets
import unicodedata
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.core import turnstile
from apps.core.errors import DomainError
from apps.core.services.infra import enqueue, outbox_handler
from apps.customers.services.phone import normalize_phone
from apps.features.models import Activity, Feature
from apps.features.services import manage
from apps.identity.models import User
from apps.identity.services import accounts
from apps.notifications import whatsapp
from apps.platform.models import Lead, Plan, PlatformSettings, SignUp, SignUpCode, TenantDomain
from apps.platform.services.leads import save_lead
from apps.platform.services.onboarding import BranchSpec, OnboardingSpec, check_subdomain, onboard_tenant
from apps.tenancy.models import Tenant
from apps.tenancy.services import training

TERMS_VERSION = "2026-12"
CODE_TTL = timedelta(minutes=10)
MAX_ATTEMPTS = 5
COOLDOWN = timedelta(seconds=60)
SENDS_EACH = 3                      # for one sign-up
PHONE_LIMITS = ((timedelta(hours=1), 3), (timedelta(days=1), 5))
# the platform's number also carries staff sign-in codes: many messages to strangers could get it blocked
ALL_LIMITS = ((timedelta(hours=1), 30), (timedelta(days=1), 100))
OPEN_FOR = timedelta(hours=24)      # to enter the code
FINISH_WITHIN = timedelta(minutes=30)   # after the code
FORGET_AFTER = timedelta(days=7)
REVIEW_AFTER_DAYS = 90              # after the trial, a person decides about the data; nothing is erased by itself
KUWAIT_MOBILE = re.compile(r"965[4569]\d{7}")
LINK = re.compile(r"://|www\.|[a-z0-9-]\.(?:com|net|org|info|biz|xyz|top|shop|store|site|online|app|io|co|me|ly|link|click|ru|cn|kw|dev)(?![a-z])", re.I)

# What an owner may leave out at the start, and the features each one switches off (what needs them goes with them). The form can only
# switch off: what a company may use comes from its plan and its trade. The owner switches them on again in the settings.
TOOLS = {"booking": ["appointments"], "packages": ["packages"], "commissions": ["commissions"], "stores": ["warehouses"], "variants": ["variants"],
         "expiry": ["batches"], "serials": ["serials"], "loyalty": ["loyalty"], "offers": ["coupons", "promotions", "gift_cards"], "installments": ["installments"]}


class Busy(DomainError):
    status_code = 429


class Unknown(DomainError):
    status_code = 404
    code = "signup_unknown"


def clean_name(raw: str, field: str) -> str:
    """One line of plain text. These names are later written in messages of ours, so nothing in them may pass for a link or a new line."""
    out = "".join(" " if unicodedata.category(c) in ("Cc", "Zl", "Zp") else c for c in raw or "" if unicodedata.category(c) != "Cf")
    out = " ".join(out.split())
    if len(out) < 2 or not any(c.isalpha() for c in out) or "<" in out or ">" in out or LINK.search(out):
        raise DomainError(code="name_invalid", details={"field": field})
    return out


def activities():
    """What an owner may open: trades we have a plan for. Regulated ones are opened by our team, who ask for the licence first."""
    kinds = set(Plan.objects.filter(is_active=True).values_list("business", flat=True))
    rows = Activity.objects.filter(is_active=True, industry__is_active=True, regulated=False).select_related("industry").order_by("industry__sort", "sort", "id")
    return [a for a in rows if _kind(a.business_type) in kinds]


def _kind(business_type: str) -> str:
    return Plan.Business.SHOP if business_type == "retail" else Plan.Business.SALON


def plan_for(business_type: str) -> Plan | None:
    return Plan.objects.filter(is_active=True, business=_kind(business_type)).order_by("-highlight", "sort", "id").first()


def tools_for(acts) -> dict[str, list[str]]:
    """By activity code: the tools its company starts with and may leave out."""
    feats = {f.code: f for f in Feature.objects.filter(is_active=True)}
    sold = {}
    for kind in {_kind(a.business_type) for a in acts}:
        plan = next(p for p in (plan_for(a.business_type) for a in acts if _kind(a.business_type) == kind))
        sold[kind] = set(plan.plan_features.values_list("feature__code", flat=True)) | {c for c, f in feats.items() if f.baseline}
    return {a.code: [t for t, codes in TOOLS.items() if any(c in feats and c in a.features and c in sold[_kind(a.business_type)] for c in codes)] for a in acts}


def _activity(code: str) -> Activity | None:
    return next((a for a in activities() if a.code == code), None)


def is_open(s: PlatformSettings | None = None) -> bool:
    return (s or PlatformSettings.get()).signup_open and check_ready() and whatsapp.platform_available()


def check_ready() -> bool:
    """The check for programs has its keys. Only a developer's machine does without."""
    return turnstile.ready() or not settings.QASSA["TURNSTILE_REQUIRED"]


def _locked_settings() -> PlatformSettings:
    """One at a time: the limits below are counted and used under this lock."""
    return PlatformSettings.objects.select_for_update().get(pk=PlatformSettings.get().pk)


def _check_open(s):
    if not is_open(s):
        raise DomainError(code="signup_closed")
    if SignUp.objects.filter(completed_at__date=timezone.localdate()).count() >= s.signup_daily_limit:
        raise Busy(code="signup_full")


def _hash(token: str) -> str:
    return hashlib.sha256((token or "").encode()).hexdigest()


def _new_code(signup) -> tuple[SignUpCode, str]:
    """Counted before it is sent, so a failed attempt counts too. Runs under the settings lock."""
    now = timezone.now()
    last = signup.codes.order_by("-id").first()
    if last and now - last.created_at < COOLDOWN:
        raise Busy(code="signup_wait", details={"seconds": int((last.created_at + COOLDOWN - now).total_seconds()) + 1})
    if signup.codes.count() >= SENDS_EACH:
        raise Busy(code="signup_busy")
    for rows, limits in ((SignUpCode.objects.filter(phone=signup.phone), PHONE_LIMITS), (SignUpCode.objects.all(), ALL_LIMITS)):
        if any(rows.filter(created_at__gt=now - window).count() >= most for window, most in limits):
            raise Busy(code="signup_busy")
    code = f"{secrets.randbelow(10**6):06d}"
    return SignUpCode.objects.create(signup=signup, phone=signup.phone, code_hash=make_password(code), expires_at=now + CODE_TTL), code


def _send(signup, code: str) -> dict:
    text = (f"كود التسجيل في KUW1: {code}\nصالح لمدة 10 دقائق. لا تشاركه مع أحد، وتجاهل الرسالة إن لم تطلبه." if signup.language == "ar"
            else f"Your KUW1 sign-up code: {code}\nValid for 10 minutes. Do not share it. Ignore this message if you did not ask for it.")
    whatsapp.send_platform_text(signup.phone, text, kind="signup")
    out = {"resend_after": int(COOLDOWN.total_seconds()), "expires_in": int(CODE_TTL.total_seconds())}
    if settings.QASSA["OTP_ECHO"]:
        out["debug_code"] = code      # development and tests only (settings)
    return out


def pretend() -> dict:
    """The answer a program that filled in the hidden field gets: nothing is saved or sent."""
    return {"token": secrets.token_urlsafe(32), "resend_after": int(COOLDOWN.total_seconds()), "expires_in": int(CODE_TTL.total_seconds())}


def start(*, full_name, business_name, phone, activity, email="", wanted_name="", branch_name="", tools_off=(), language="ar", ip=None, check="") -> dict:
    phone = normalize_phone(phone)
    if not KUWAIT_MOBILE.fullmatch(phone):
        raise DomainError(code="signup_kuwait_only")
    full_name, business_name = clean_name(full_name, "full_name"), clean_name(business_name, "business_name")
    branch_name = clean_name(branch_name, "branch_name") if branch_name.strip() else ""
    wanted_name = wanted_name.strip().lower()
    if wanted_name and not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,38}[a-z0-9]", wanted_name):
        raise DomainError(code="subdomain_invalid")
    act = _activity(activity)
    if act is None:
        raise DomainError(code="activity_unknown")
    if not is_open():
        raise DomainError(code="signup_closed")
    if (turnstile.ready() or settings.QASSA["TURNSTILE_REQUIRED"]) and not turnstile.passed(check, "signup"):    # asked before the lock: it can take seconds
        raise DomainError(code="bot_check_failed")
    token = secrets.token_urlsafe(32)
    with transaction.atomic():
        _check_open(_locked_settings())
        signup = SignUp.objects.create(secret_hash=_hash(token), phone=phone, full_name=full_name, business_name=business_name, activity=act.code,
                                       email=email.lower(), wanted_name=wanted_name, branch_name=branch_name, tools_off=sorted(set(tools_off)), language=language, terms_version=TERMS_VERSION, ip=ip)
        _, code = _new_code(signup)
    return {"token": token, **_send(signup, code)}


def _signup(token: str) -> SignUp:
    """Locked; call inside a transaction."""
    signup = SignUp.objects.select_for_update().filter(secret_hash=_hash(token)).first()
    if signup is None or (signup.completed_at is None and signup.created_at < timezone.now() - OPEN_FOR):
        raise Unknown()
    return signup


def resend(token: str) -> dict:
    with transaction.atomic():
        signup = _signup(token)
        if signup.phone_proven_at:
            raise DomainError(code="signup_proven")
        _check_open(_locked_settings())
        _, code = _new_code(signup)
    return _send(signup, code)


def verify(token: str, code: str) -> dict:
    # the attempt is committed before any error is raised: a wrong guess always counts
    with transaction.atomic():
        signup, error = _signup(token), None
        if not signup.phone_proven_at:
            ch = signup.codes.select_for_update().order_by("-id").first()
            if ch is None or ch.consumed_at or ch.expires_at < timezone.now():
                error = DomainError(code="otp_expired")
            elif ch.attempts >= MAX_ATTEMPTS:
                error = Busy(code="otp_throttled")
            else:
                ch.attempts += 1
                if check_password(code, ch.code_hash):
                    ch.consumed_at = signup.phone_proven_at = timezone.now()
                    signup.save(update_fields=["phone_proven_at"])
                else:
                    error = DomainError(code="otp_invalid", details={"left": MAX_ATTEMPTS - ch.attempts})
                ch.save(update_fields=["attempts", "consumed_at"])
    if error:
        raise error
    return {"proven": True, "has_account": signup.completed_at is None and _has_account(signup.phone)}


def _has_account(phone: str) -> bool:
    return User.objects.filter(phone=phone).exists()


def finish(token: str, password: str) -> dict:
    """Opens the company, once for each sign-up: a repeat, or a second click at the same moment, gets the same answer."""
    with transaction.atomic():
        signup = _signup(token)
        if signup.completed_at:
            return {"ok": True}
        if not signup.phone_proven_at or signup.phone_proven_at < timezone.now() - FINISH_WITHIN:
            raise DomainError(code="signup_code_first")
        _check_open(_locked_settings())
        if _has_account(signup.phone):
            raise DomainError(code="signup_has_account")
        try:
            validate_password(password, User(full_name=signup.full_name))
        except ValidationError as e:
            raise DomainError(code="password_weak", details={"reasons": e.messages})
        act = _activity(signup.activity)
        plan = plan_for(act.business_type) if act else None
        if plan is None:
            raise DomainError(code="signup_closed")
        tenant = onboard_tenant(OnboardingSpec(
            tenant_name=signup.business_name, legal_name_ar=signup.business_name, owner_name=signup.full_name, owner_phone=signup.phone,
            owner_email=accounts.placeholder_email(), owner_password=password, business_type=act.business_type, activity=act.code, plan_code=plan.code,
            branches=[BranchSpec(name_ar=signup.branch_name or "الفرع الرئيسي", name_en=signup.branch_name or "Main branch", code="MAIN", business_type=act.business_type)],
            subdomain=f"new-{secrets.token_hex(5)}", training=True, in_review=True))
        for code in sorted({c for t in signup.tools_off for c in TOOLS.get(t, []) if c in act.features}):
            manage.set_tenant_feature(tenant, code, actor=None, enabled=False, reason="signup")
        User.objects.filter(memberships__tenant=tenant).update(preferred_language=signup.language)
        signup.tenant, signup.completed_at = tenant, timezone.now()
        signup.save(update_fields=["tenant", "completed_at"])
        audit("platform.signup", tenant_id=tenant.id, obj=tenant, data={"terms": signup.terms_version, "plan": plan.code, "activity": act.code})
        _tell_sales(signup, act, tenant)
    return {"ok": True}


def _tell_sales(signup, act, tenant):
    salon = act.business_type != "retail"
    note = f"سجّل بنفسه من الموقع وفتح شركة تجريبية (رقم {tenant.id})، وهي بانتظار المراجعة. النشاط: {act.name_ar}."
    if signup.wanted_name:
        note += f" العنوان المطلوب: {signup.wanted_name}."
    save_lead({"salon_name": signup.business_name, "contact_name": signup.full_name, "phone": signup.phone, "email": signup.email,
               "business_type": act.business_type, "industry": f"salon_{act.business_type}" if salon else "retail", "language": signup.language,
               "contact_method": Lead.ContactMethod.WHATSAPP, "message": note, "tenant_id": tenant.id}, None)


def approve(tenant_id: int, address: str, *, actor) -> Tenant:
    """Our team looked at the company: its address opens, with the name they give it, and its owner may invite people. Training goes on
    until our team ends it (go_live)."""
    try:
        with transaction.atomic():
            tenant = Tenant.objects.select_for_update().get(pk=tenant_id)
            if not tenant.in_review:
                raise DomainError(code="not_in_review")
            if tenant.status == Tenant.Status.SUSPENDED:
                raise DomainError(code="tenant_suspended")
            old = f"{tenant.slug}.{settings.TENANT_BASE_DOMAIN}"
            if address.strip():
                tenant.slug = check_subdomain(address)
            tenant.in_review = False
            tenant.save(update_fields=["slug", "in_review"])
            host = f"{tenant.slug}.{settings.TENANT_BASE_DOMAIN}"
            TenantDomain.objects.filter(tenant=tenant, host=old).update(host=host, is_active=True, activated_at=timezone.now())
            audit("platform.signup_approved", tenant_id=tenant.id, actor=actor, obj=tenant, data={"host": host})
            enqueue("platform.signup_approved", {"tenant": tenant.id, "host": host}, dedupe_key=f"approved:{tenant.id}")
    except IntegrityError:            # someone took the name in the same moment
        raise DomainError(code="domain_taken")
    from apps.platform.middleware import forget_host
    from apps.platform.services import coolify
    forget_host(host)
    coolify.request_sync()
    return tenant


def go_live(tenant_id: int, *, actor) -> Tenant:
    """Our team ends the training of a company opened on the site: the practice work is erased for good. The owner cannot do it alone."""
    with transaction.atomic():
        tenant = Tenant.objects.select_for_update().get(pk=tenant_id)
        if not tenant.self_opened:
            raise DomainError(code="owner_only")       # one our team opened: its owner decides
        if tenant.in_review:
            raise DomainError(code="in_review")
        if tenant.status == Tenant.Status.SUSPENDED:
            raise DomainError(code="tenant_suspended")
        tenant = training.go_live(tenant.id, actor=actor)
        enqueue("platform.signup_live", {"tenant": tenant.id}, dedupe_key=f"live:{tenant.id}")
    return tenant


def owner_of(tenant_id) -> User | None:
    return User.objects.filter(memberships__tenant_id=tenant_id, memberships__role__key="owner", memberships__is_active=True, is_active=True).exclude(
        phone="").order_by("id").first()


@outbox_handler("platform.signup_live")
def _tell_owner_live(ev):
    owner = owner_of(ev.payload["tenant"])
    if owner and whatsapp.platform_available():
        whatsapp.send_platform_text(owner.phone, "KUW1: بدأ العمل الفعلي في شركتك. مُسحت بيانات التدريب، وكل ما تسجّله الآن حقيقي."
                                    if owner.preferred_language == "ar" else
                                    "KUW1: your company is live. The practice data was erased, and everything you record now is real.", kind="signup")


@outbox_handler("platform.signup_approved")
def _tell_owner(ev):
    owner = owner_of(ev.payload["tenant"])
    if owner and whatsapp.platform_available():
        host = ev.payload["host"]
        whatsapp.send_platform_text(owner.phone, f"KUW1: راجعنا شركتك وأصبحت جاهزة. عنوانها: https://{host}\nيمكنك الآن دعوة موظفيك وربط واتساب. عندما تصبح مستعدًا لبدء العمل الفعلي راسلنا."
                                    if owner.preferred_language == "ar" else
                                    f"KUW1: we have reviewed your company and it is ready. Its address: https://{host}\nYou can now invite your staff and connect WhatsApp. Message us when you are ready to go live.",
                                    kind="signup")


def forget_old(now=None) -> int:
    """Unfinished sign-ups go after a week; of the finished ones, the codes and the address they came from."""
    old = (now or timezone.now()) - FORGET_AFTER
    n, _ = SignUp.objects.filter(completed_at__isnull=True, created_at__lt=old).delete()
    SignUpCode.objects.filter(created_at__lt=old).delete()
    SignUp.objects.filter(created_at__lt=old, ip__isnull=False).update(ip=None)
    return n
