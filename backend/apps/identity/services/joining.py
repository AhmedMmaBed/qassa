"""An account that already exists joins another company only when its own person accepts.

The company that made the account may know its password, and the company that invites may hold the link, so neither is
enough alone. Accepting takes the link plus the account itself: signed in with the full sign-in, or the account's own
mailbox. It always ends with a new password and the person's own phone, which nobody else set."""
import secrets

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.identity.models import Join, User
from apps.identity.services import accounts, app_devices, second_factor

SALT = "identity.join"
MAX_AGE = 7 * 24 * 3600


def ask(membership, phone: str) -> Join:
    """Turns a membership just made for an existing account into one that waits for its person."""
    membership.is_active = False
    membership.save(update_fields=["is_active"])
    return Join.objects.create(membership=membership, phone=phone, key=secrets.token_hex(16))


def waiting(membership) -> bool:
    return Join.objects.filter(membership=membership).exists()


def withdraw(membership) -> None:
    """The links sent so far stop; sending again makes a new one."""
    Join.objects.filter(membership=membership).update(key=secrets.token_hex(16))


def message(join: Join, channel: str) -> tuple[str, str]:
    m = join.membership
    token = signing.dumps({"j": join.id, "k": join.key, "c": channel}, salt=SALT, compress=True)
    link = f"{settings.QASSA['PUBLIC_ADMIN_URL'].rstrip('/')}/set-password?join={token}"
    return link, (f"شركة {m.tenant.name} تدعوك للانضمام إليها على KUW1. اضغط الرابط للموافقة (صالح 7 أيام):\n{link}" if m.user.preferred_language == "ar"
                  else f"{m.tenant.name} invites you to join it on KUW1. Open this link to accept (valid for 7 days):\n{link}")


def deliver(membership) -> dict:
    withdraw(membership)
    join = Join.objects.select_related("membership__user", "membership__tenant").get(membership=membership)
    user = join.membership.user
    subject = "دعوة إلى KUW1" if user.preferred_language == "ar" else "Your KUW1 invitation"
    return {**accounts.send(user.email, join.phone, subject, "staff_join", lambda channel: message(join, channel), tenant_whatsapp=True), "joining": True}


def _open(token: str, *, lock: bool = False) -> tuple[Join, str]:
    try:
        d = signing.loads(token, salt=SALT, max_age=MAX_AGE)
    except signing.BadSignature:
        raise DomainError(code="link_invalid")
    qs = Join.objects.select_related("membership__user", "membership__tenant", "membership__role")
    join = (qs.select_for_update(of=("self",)) if lock else qs).filter(id=d["j"], key=d["k"]).first()
    if join is None or not join.membership.user.is_active or accounts.of_platform(join.membership.user):
        raise DomainError(code="link_invalid")
    return join, d["c"]


def _needs(user, channel: str, membership) -> str:
    """signin: the account must be signed in. password: the link is enough to choose one. other: neither can be proved here."""
    if user.has_usable_password():
        return "password" if channel == "email" and not user.mfa_required else "signin"
    if channel != "email" and user.memberships.exclude(id=membership.id).exists():
        return "other"
    return "password"


def info(token: str) -> dict:
    join, channel = _open(token)
    m = join.membership
    return {"company": m.tenant.name, "email": m.user.email, "role_name": {"ar": m.role.name_ar, "en": m.role.name_en}, "needs": _needs(m.user, channel, m)}


def accept(token: str, *, signed_in, current: str, password: str, phone: str) -> User:
    """`signed_in`: who holds a full session in this browser (never a till PIN one), or None."""
    from apps.platform.services.limits import check_limit
    from apps.tenancy.models import Membership
    with transaction.atomic():
        join, channel = _open(token, lock=True)
        m = join.membership
        user = User.objects.select_for_update().get(id=m.user_id)
        needs = _needs(user, channel, m)
        if needs == "other":
            raise DomainError(code="join_other_first")
        if needs == "signin":
            if signed_in is None or signed_in.id != user.id:
                raise DomainError(code="join_sign_in")
            if not user.check_password(current):
                raise DomainError(code="invalid_credentials")
        try:
            validate_password(password, user)
        except ValidationError as e:
            raise DomainError(code="password_weak", details={"reasons": e.messages})
        if user.check_password(password):
            raise DomainError(code="password_same")   # whoever knew the old one must not keep it
        check_limit(m.tenant_id, "users", lambda: Membership.objects.filter(tenant_id=m.tenant_id, is_active=True).count())
        user.phone = accounts.owner_phone_for(phone, except_user_id=user.id)
        user.set_password(password)
        user.save(update_fields=["password", "phone"])
        app_devices.sign_out(user.app_devices.all())  # as with any new password: the phones signed in before too
        second_factor.revoke_all(user)
        Membership.objects.filter(id=m.id).update(is_active=True)
        join.delete()
        audit("users.joined", tenant_id=m.tenant_id, actor=user, obj=m, data={"email": user.email, "channel": channel})
    return user
