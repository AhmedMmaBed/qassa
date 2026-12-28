"""The person's own phones and handhelds with a KUW1 app: listed, and signed out from any of them.

The apps sign in with the same server session as the browser. Signing a device out removes that session, its notifications and its
"remember this device", so the next sign-in there asks for everything again."""
from datetime import timedelta

from django.conf import settings
from django.contrib.sessions.models import Session
from django.db import transaction
from django.utils import timezone

from apps.identity.models import AppDevice, TrustedDevice
from apps.identity.services import second_factor as f2

LISTED = timedelta(days=90)


def version_tuple(v: str) -> tuple:
    """"1.10.2+7" → (1, 10, 2); anything unreadable counts as the oldest."""
    try:
        return tuple(int(x) for x in v.split("+")[0].split("-")[0].split("."))
    except ValueError:
        return (0,)


def minimum(app: str) -> str:
    return settings.QASSA["APP_MIN_VERSIONS"].get(app, "")


@transaction.atomic
def register(request, data: dict) -> AppDevice:
    """Said by the app after each sign-in and start. A push token belongs to one device: a phone that changed hands stops getting the
    last person's notifications the moment the next one signs in, and whatever session it had before, anyone's, ends: otherwise that
    session would live on without being in anybody's list."""
    current = request.session.session_key or ""
    before = list(AppDevice.objects.select_for_update().filter(app=data["app"], install_id=data["install_id"]).exclude(session_key=current))
    sign_out([d for d in before if d.user_id != request.user.id])
    Session.objects.filter(session_key__in=[d.session_key for d in before if d.session_key and d.user_id == request.user.id]).delete()
    token = data.get("push_token")
    if token:
        AppDevice.objects.filter(push_token=token).exclude(user=request.user, app=data["app"], install_id=data["install_id"]).update(push_token="")
    raw = request.COOKIES.get(f2.COOKIE, "").partition(":")[2]
    trusted = TrustedDevice.objects.filter(user=request.user, token_hash=f2._hash(raw), revoked_at__isnull=True).first() if raw else None
    dev, _ = AppDevice.objects.update_or_create(
        user=request.user, app=data["app"], install_id=data["install_id"],
        defaults={"platform": data["platform"], "name": data["name"], "app_version": data["app_version"], "session_key": current,
                  "trusted": trusted, "last_seen_at": timezone.now(), **({} if token is None else {"push_token": token})})
    return dev


def listed(user) -> list[tuple[AppDevice, bool]]:
    rows = list(user.app_devices.filter(last_seen_at__gt=timezone.now() - LISTED).order_by("-last_seen_at"))
    live = set(Session.objects.filter(session_key__in=[d.session_key for d in rows if d.session_key], expire_date__gt=timezone.now()).values_list("session_key", flat=True))
    return [(d, d.session_key in live) for d in rows]


@transaction.atomic
def sign_out(devices) -> int:
    devices = list(devices)
    Session.objects.filter(session_key__in=[d.session_key for d in devices if d.session_key]).delete()
    TrustedDevice.objects.filter(id__in=[d.trusted_id for d in devices if d.trusted_id], revoked_at__isnull=True).update(revoked_at=timezone.now())
    return AppDevice.objects.filter(id__in=[d.id for d in devices]).update(session_key="", push_token="")


def left(request) -> None:
    """Signed out on the device itself: nothing more is sent there."""
    if request.user.is_authenticated and request.session.session_key:
        AppDevice.objects.filter(user=request.user, session_key=request.session.session_key).update(session_key="", push_token="")


def moved(user, old_key: str, new_key: str) -> None:
    AppDevice.objects.filter(user=user, session_key=old_key).update(session_key=new_key)
