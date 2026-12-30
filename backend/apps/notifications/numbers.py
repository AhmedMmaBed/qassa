"""The platform's own WhatsApp numbers. Several of them share the sign-in codes, invitations and notices, each in turn, and when one is
disconnected the next one sends. The visitors' conversations have a number of their own, so trouble there never stops a sign-in code.
A company's messages to its customers still leave from the company's own number (D-002).

Using them in turn spreads the load and keeps the codes going. It is no protection for unwanted messages: nothing here is for marketing."""
import secrets
import time

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from apps.core.errors import DomainError
from apps.notifications import whatsapp
from apps.notifications.models import PlatformNumber, WhatsAppChannel

OPEN = WhatsAppChannel.State.OPEN
CODES, CHAT = PlatformNumber.Purpose.CODES, PlatformNumber.Purpose.CHAT
MOST = 20


def first_number() -> str:
    return settings.QASSA.get("PLATFORM_WA_INSTANCE") or ""


def _own() -> None:
    """The number set on the server before there were several is one of them. It is taken as connected until the gateway says otherwise."""
    if first_number() and not PlatformNumber.objects.filter(instance_name=first_number()).exists():
        PlatformNumber.objects.get_or_create(instance_name=first_number(), defaults={"label": "الرقم الأساسي", "state": OPEN})


def every() -> list[PlatformNumber]:
    _own()
    return list(PlatformNumber.objects.order_by("purpose", "id"))


def for_codes() -> list[PlatformNumber]:
    _own()
    return list(PlatformNumber.objects.filter(purpose=CODES, is_active=True).exclude(state=WhatsAppChannel.State.NEW).order_by("id"))


def for_chat() -> PlatformNumber | None:
    return PlatformNumber.objects.filter(purpose=CHAT).first()


def _day_key(n: PlatformNumber) -> str:
    return f"wa.number.{n.id}.{timezone.localdate():%Y%m%d}"


def sent_today(n: PlatformNumber) -> int:
    return cache.get(_day_key(n)) or 0


def used(n: PlatformNumber) -> None:
    cache.add(_day_key(n), 0, 2 * 86400)
    cache.incr(_day_key(n))
    cache.set(f"wa.number.{n.id}.last", time.time(), 7 * 86400)


def in_turn() -> list[PlatformNumber]:
    """Who sends the next message, then who tries if that one cannot. Connected ones first, then those with some of their daily share left,
    then whoever has rested longest. A code is never held back: with every share used up they simply go on in turn."""
    return sorted(for_codes(), key=lambda n: (n.state != OPEN, sent_today(n) >= n.per_day, cache.get(f"wa.number.{n.id}.last") or 0, n.id))


# ---------- managing them ----------
def add(label: str, purpose: str, per_day: int) -> PlatformNumber:
    if purpose == CHAT and for_chat():
        raise DomainError(code="wa_number_one_chat")
    if PlatformNumber.objects.count() >= MOST:
        raise DomainError(code="wa_number_too_many")
    return PlatformNumber.objects.create(label=label, purpose=purpose, per_day=per_day, instance_name=f"kuw1-{secrets.token_hex(6)}")


def _others_carry_on(n: PlatformNumber) -> None:
    if n.purpose == CODES and n.is_active and not any(o.id != n.id and o.state == OPEN for o in for_codes()):
        raise DomainError(code="wa_number_last")


def change(n: PlatformNumber, **fields) -> PlatformNumber:
    if fields.get("is_active") is False:
        if n.purpose == CHAT:
            raise DomainError(code="wa_number_chat_switch")
        _others_carry_on(n)
    for k, v in fields.items():
        setattr(n, k, v)
    n.save(update_fields=[*fields])
    return n


def remove(n: PlatformNumber) -> None:
    """Off the gateway and off the list. The phone itself and its chats are not touched."""
    from apps.platform.models import PlatformSettings
    if n.instance_name == first_number():
        raise DomainError(code="wa_number_first")
    if n.purpose == CHAT and PlatformSettings.get().chat_on:
        raise DomainError(code="wa_number_chat_on")
    _others_carry_on(n)
    if n.state != WhatsAppChannel.State.NEW:
        for path in ("logout", "delete"):
            try:
                whatsapp._call("DELETE", f"/instance/{path}/{n.instance_name}")
            except whatsapp.GatewayError as e:
                if path == "delete" and (e.details or {}).get("status") != 404:      # still linked there: keep it on the list
                    raise
    n.delete()


def check_all() -> int:
    """Ask the gateway how each one is, so that a number that came back is used again and a lost one is passed over."""
    lost = 0
    for n in every():
        try:
            whatsapp.refresh(n)
        except DomainError:
            continue
        lost += n.state != OPEN
    return lost
