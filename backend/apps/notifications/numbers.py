"""The platform's own WhatsApp numbers. Several of them share the sign-in codes, invitations and notices, each in turn, and when one is
disconnected the next one sends. The visitors' conversations have a number of their own, so trouble there never stops a sign-in code.
A company's messages to its customers still leave from the company's own number (D-002).

Whoever holds a number's phone can read what it sends, sign-in codes included. So only a superuser adds, links, pauses or removes one, with
their password; the team is told; and if another phone turns up behind a number, that number is not used until a superuser links it again.

Using them in turn spreads the load and keeps the codes going. It is no protection for unwanted messages: nothing here is for marketing."""
import logging
import secrets
import time
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.core.errors import DomainError
from apps.core.services.infra import enqueue, outbox_handler
from apps.notifications import whatsapp
from apps.notifications.models import PlatformNumber, WhatsAppChannel

OPEN = WhatsAppChannel.State.OPEN
CODES, CHAT = PlatformNumber.Purpose.CODES, PlatformNumber.Purpose.CHAT
MOST = 20
LINK_TIME = timedelta(minutes=10)      # to scan the QR; a phone that comes later is not the one that was approved
log = logging.getLogger(__name__)


def first_number() -> str:
    return settings.QASSA.get("PLATFORM_WA_INSTANCE") or ""


def _own() -> None:
    """The number set on the server before there were several is one of them. It is taken as connected until the gateway says otherwise."""
    if first_number() and not PlatformNumber.objects.filter(instance_name=first_number()).exists():
        PlatformNumber.objects.get_or_create(instance_name=first_number(), defaults={"label": "الرقم الأساسي", "state": OPEN})


def every() -> list[PlatformNumber]:
    _own()
    return list(PlatformNumber.objects.order_by("purpose", "id"))


def usable(n: PlatformNumber) -> bool:
    """Linked, and still to the phone that was approved. The server's own number is chosen in the server's settings, not here."""
    return n.is_active and (n.instance_name == first_number() or bool(n.approved_phone and n.phone == n.approved_phone))


def for_codes() -> list[PlatformNumber]:
    _own()
    return [n for n in PlatformNumber.objects.filter(purpose=CODES).order_by("id") if usable(n)]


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


def send(phone: str, text: str, *, kind: str, last: int = 0) -> str:
    """`last`: a number to use only if no other can send."""
    turn = in_turn()
    for n in [n for n in turn if n.id != last][:3] + [n for n in turn if n.id == last]:
        try:
            whatsapp.send_from(n, phone, text, kind=kind)
            return whatsapp.adapter()
        except whatsapp.DeliveryUnclear:        # it may have arrived: not sent again from another number
            raise
        except whatsapp.ChannelUnavailable as e:
            if isinstance(e.__cause__, whatsapp.GatewayDown):
                raise
            try:                                # disconnected on the phone? then the next message passes it over
                check(n)
            except DomainError:
                pass
    raise whatsapp.ChannelUnavailable(message="No platform WhatsApp number could send this")


# ---------- which phone is behind it ----------
def check(n: PlatformNumber) -> PlatformNumber:
    """Its state on the gateway, and whose phone it is now."""
    whatsapp.refresh(n)
    if n.state != OPEN:
        return n
    found = whatsapp._call("GET", f"/instance/fetchInstances?instanceName={n.instance_name}") or []
    jid = next((i.get("ownerJid") or (i.get("instance") or {}).get("owner") or "" for i in found if isinstance(i, dict)), "")
    phone = str(jid).split("@")[0].split(":")[0]
    if not phone and n.instance_name == first_number():
        return n
    if not phone:           # connected to nobody knows whom: not used until the gateway says
        log.warning("platform number %s is connected, but the gateway does not say to which phone", n.id)
    with transaction.atomic():
        now = PlatformNumber.objects.select_for_update().get(pk=n.pk)
        trusted = now.instance_name == first_number() and not now.approved_phone and not now.link_until      # chosen on the server
        approve = bool(phone) and (trusted or bool(now.link_until and timezone.now() < now.link_until))
        news = bool(phone) and phone != now.approved_phone and not trusted
        now.phone = phone
        if approve:
            now.approved_phone, now.link_until = phone, None
        now.save(update_fields=["phone", "approved_phone", "link_until"])
        if news and now.purpose == CODES:
            _tell(now)
    n.phone, n.approved_phone, n.link_until = now.phone, now.approved_phone, now.link_until
    return n


def _tell(n: PlatformNumber) -> None:
    from apps.platform.services.leads import team_numbers
    text = (f"KUW1: تنبيه أمان. رقم الأكواد «{n.label}» مربوط الآن بالتليفون +{n.phone}. من معه هذا التليفون يرى أكواد الدخول التي تخرج منه. "
            "إذا لم يكن هذا منكم أوقفوا الرقم فورًا من إعدادات المنصة.")
    for to in team_numbers():
        enqueue("platform.number_linked", {"to": to, "text": text, "number": n.id}, dedupe_key=f"{n.id}:{n.phone}:{timezone.localdate():%Y%m%d}:{to}")


@outbox_handler("platform.number_linked")
def tell_team(ev):
    """From a number that was already working. From the one it is about only when there is no other: better that than silence."""
    send(ev.payload["to"], ev.payload["text"], kind="number_linked", last=ev.payload["number"])


# ---------- managing them ----------
def add(label: str, purpose: str, per_day: int) -> PlatformNumber:
    if purpose == CHAT and for_chat():
        raise DomainError(code="wa_number_one_chat")
    if PlatformNumber.objects.count() >= MOST:
        raise DomainError(code="wa_number_too_many")
    return PlatformNumber.objects.create(label=label, purpose=purpose, per_day=per_day, instance_name=f"kuw1-{secrets.token_hex(6)}")


def link(n: PlatformNumber) -> dict:
    """The QR to scan. Until a phone is linked the number is not used. A phone that is on it without approval is put off it first, so that
    asking for the QR never approves it."""
    if n.state != WhatsAppChannel.State.NEW:
        check(n)
        if n.state == OPEN and n.phone and n.phone == n.approved_phone:
            raise DomainError(code="wa_number_open")
        try:
            whatsapp._call("DELETE", f"/instance/logout/{n.instance_name}")
        except whatsapp.GatewayError:
            pass            # nobody on it; if somebody is, the next line sees them
        if whatsapp.refresh(n).state == OPEN:
            raise whatsapp.ChannelUnavailable(message="The gateway did not unlink the phone that is on this number")
    n.link_until, n.approved_phone, n.phone = timezone.now() + LINK_TIME, "", ""
    n.save(update_fields=["link_until", "approved_phone", "phone"])
    return whatsapp.link(n)


def _locked(pk: int) -> PlatformNumber:
    """With all the others for codes, so that two people cannot stop the last two together."""
    rows = {r.pk: r for r in PlatformNumber.objects.select_for_update().order_by("pk")}
    if pk not in rows:
        raise PlatformNumber.DoesNotExist
    return rows[pk]


def _others_carry_on(n: PlatformNumber) -> None:
    if n.purpose == CODES and n.is_active and not any(o.id != n.id and o.state == OPEN for o in for_codes()):
        raise DomainError(code="wa_number_last")


@transaction.atomic
def change(pk: int, **fields) -> PlatformNumber:
    n = _locked(pk)
    if fields.get("is_active") is False:
        if n.purpose == CHAT:
            raise DomainError(code="wa_number_chat_switch")
        _others_carry_on(n)
    for k, v in fields.items():
        setattr(n, k, v)
    n.save(update_fields=[*fields])
    return n


def remove(pk: int) -> PlatformNumber:
    """Off the gateway and off the list. The phone itself and its chats are not touched. If the gateway will not let it go it stays, paused."""
    from apps.platform.models import PlatformSettings
    with transaction.atomic():
        n = _locked(pk)
        if n.instance_name == first_number():
            raise DomainError(code="wa_number_first")
        if n.purpose == CHAT and PlatformSettings.get().chat_on:
            raise DomainError(code="wa_number_chat_on")
        _others_carry_on(n)
        n.is_active = False
        n.save(update_fields=["is_active"])
    if n.state != WhatsAppChannel.State.NEW:
        for path in ("logout", "delete"):
            try:
                whatsapp._call("DELETE", f"/instance/{path}/{n.instance_name}")
            except whatsapp.GatewayError as e:
                if path == "delete" and (e.details or {}).get("status") != 404:      # still linked there: keep it on the list
                    raise
    PlatformNumber.objects.filter(pk=pk).delete()
    return n


def check_all() -> int:
    """Ask the gateway how each one is, so that a number that came back is used again and a lost one is passed over."""
    lost = 0
    for n in every():
        try:
            check(n)
        except DomainError:
            continue
        lost += n.state != OPEN
    return lost
