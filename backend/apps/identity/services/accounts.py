"""Staff invitations and password reset. Links use Django's token generator, which stops working as soon as the
password changes (one use). Delivery: email if SMTP is configured, else the platform WhatsApp number, else the
link is returned to the administrator to pass on — never silently dropped."""
import uuid

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from apps.core.errors import DomainError
from apps.identity.models import User
from apps.identity.services import second_factor
from apps.notifications import whatsapp


def link_for(user, purpose: str) -> str:
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    return f"{settings.QASSA['PUBLIC_ADMIN_URL'].rstrip('/')}/set-password?uid={uid}&token={token}&p={purpose}"


NO_EMAIL = "@no-email.invalid"      # ".invalid" is never a real domain (RFC 2606)


def placeholder_email() -> str:
    """Someone who signed up with their phone has proved no email yet. The account needs one, so it gets one nobody can own."""
    return f"{uuid.uuid4().hex}{NO_EMAIL}"


def shown_email(user) -> str:
    return "" if user.email.endswith(NO_EMAIL) else user.email


def of_platform(user) -> bool:
    return user.is_platform_staff or user.is_platform_accountant or user.is_superuser


def refuse_platform(user) -> None:
    """The accounts of the platform's own people never belong to a customer's company, nor get a link from one."""
    if user is not None and of_platform(user):
        raise DomainError(code="email_not_available")


def message(user, purpose: str) -> tuple[str, str]:
    """(link, the text to send with it)"""
    link = link_for(user, purpose)
    return link, (f"اضغط الرابط لتعيين كلمة المرور (صالح مرة واحدة):\n{link}" if user.preferred_language == "ar"
                  else f"Open this link to set your password (single use):\n{link}")


def deliver(user, purpose: str, *, tenant_whatsapp: bool = False) -> dict:
    """Send an invitation / reset link. Returns how it went out; includes the link only when nothing could send it."""
    link, body = message(user, purpose)
    ar = user.preferred_language == "ar"
    subject = ("دعوة إلى KUW1" if purpose == "invite" else "تغيير كلمة المرور — KUW1") if ar else \
        ("Your KUW1 invitation" if purpose == "invite" else "Reset your KUW1 password")
    return send(user.email, user.phone, subject, f"staff_{purpose}", lambda _channel: (link, body), tenant_whatsapp=tenant_whatsapp)


def send(email: str, phone: str, subject: str, kind: str, compose, *, tenant_whatsapp: bool = False) -> dict:
    """`compose(channel)` gives (link, text): a link may say how it travelled."""
    if settings.QASSA["EMAIL_CONFIGURED"] and not email.endswith(NO_EMAIL):
        send_mail(subject, compose("email")[1], None, [email])
        return {"channel": "email"}
    if phone and whatsapp.platform_available():
        try:
            whatsapp.send_platform_text(phone, compose("whatsapp")[1], kind=kind)
            return {"channel": "whatsapp", "to": second_factor.mask(phone)}
        except DomainError:
            pass
    if phone and tenant_whatsapp:
        try:   # the salon's own connected number (inside the salon's request); the link is not kept in the message log
            whatsapp.send_text(phone, compose("whatsapp")[1], kind=kind, preview=kind)
            return {"channel": "whatsapp", "to": second_factor.mask(phone)}
        except DomainError:
            pass
    link, body = compose("manual")
    return {"channel": "manual", "link": link, "text": body, "phone": phone}


def set_password(uidb64: str, token: str, password: str) -> User:
    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(uidb64)), is_active=True)
    except (User.DoesNotExist, ValueError, TypeError, OverflowError):
        raise DomainError(code="link_invalid")
    if not default_token_generator.check_token(user, token):
        raise DomainError(code="link_invalid", message="The link is invalid, used or expired")
    try:
        validate_password(password, user)
    except ValidationError as e:
        raise DomainError(code="password_weak", details={"reasons": e.messages})
    user.set_password(password)
    user.save(update_fields=["password"])
    from apps.identity.services import app_devices
    app_devices.sign_out(user.app_devices.all())
    second_factor.revoke_all(user)  # a new password forgets remembered devices
    return user


def owner_phone_for(raw: str, *, except_user_id: int | None = None) -> str:
    """A staff member's phone (Kuwait 8 digits get 965), unique among staff so it can be used to sign in."""
    from apps.core.errors import DomainError
    from apps.customers.services.phone import normalize_phone
    from apps.identity.models import User
    if not (raw or "").strip():
        return ""
    phone = normalize_phone(raw)
    if User.objects.filter(phone=phone).exclude(id=except_user_id).exists():
        raise DomainError(code="phone_in_use", message="This phone number belongs to another account")
    return phone


def user_for_login(identifier: str):
    """Sign-in with an email or a phone number: returns the email to authenticate, or the identifier unchanged."""
    from apps.core.errors import DomainError
    from apps.customers.services.phone import normalize_phone
    from apps.identity.models import User
    ident = (identifier or "").strip()
    if "@" in ident:
        return ident.lower()
    try:
        phone = normalize_phone(ident)
    except DomainError:
        return ident
    users = list(User.objects.filter(phone=phone, is_active=True)[:2])
    return users[0].email if len(users) == 1 else ident
