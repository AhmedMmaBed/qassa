"""Conversations on the platform's own WhatsApp number. A visitor's message reaches the team's numbers with a suggested reply; whoever of
them replies to that message (WhatsApp's own "reply") answers the visitor from the platform's number. Nothing goes out unless a person says so.

Incoming: gateway webhook → receive(). A few seconds later prepare_waiting() (every 5 s) suggests a reply and queues one alert per number.
A message can be delivered twice and out of order, so each is kept once by its WhatsApp id."""
import re
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from apps.core.errors import DomainError
from apps.core.services.infra import enqueue, outbox_handler
from apps.notifications import whatsapp
from apps.platform.models import PlatformSettings, SiteChat, SiteChatAlert, SiteChatMessage
from apps.platform.services import drafts
from apps.platform.services.leads import team_numbers

HOOK_PATH = "/api/v1/platform/whatsapp/hook"
HOOK_HEADER = "X-Kuw1-Hook"
WAIT = timedelta(seconds=8)          # people write one thought in several messages: answer them together
CLAIM = timedelta(minutes=3)         # a worker that stops half-way leaves the chat to the next one after this
TOO_OLD = timedelta(days=1)          # what the gateway replays after a long disconnection
KEPT = timedelta(days=180)
PER_CHAT_HOUR = 20                   # above these the messages are kept, and seen on the phone itself, but nobody is alerted
ALERTS_AN_HOUR = 150
TEXT_MAX = 3500
YES = {"تمام", "موافق", "ارسل", "أرسل", "ابعت", "نعم", "ok", "okay", "yes", "send", "👍"}
KINDS = {"audioMessage": "audio", "imageMessage": "image", "videoMessage": "video", "documentMessage": "file", "stickerMessage": "other",
         "locationMessage": "other", "contactMessage": "other"}


# ---------- switching it on ----------
def hook_secret() -> str:
    return salted_hmac("platform.site-chat", settings.QASSA["PLATFORM_WA_INSTANCE"], algorithm="sha256").hexdigest()


def is_ours(header: str) -> bool:
    return bool(settings.QASSA["PLATFORM_WA_INSTANCE"]) and constant_time_compare(header.encode(), hook_secret().encode())


def _team(s: PlatformSettings | None = None) -> list[str]:
    own = (s or PlatformSettings.get()).chat_number
    return [n for n in team_numbers() if n != own]      # the platform's number is not told about its own messages


def state() -> dict:
    s = PlatformSettings.get()
    return {"on": s.chat_on, "available": whatsapp.adapter() == "evolution" and whatsapp.platform_available(), "suggestions": drafts.available(),
            "numbers": len(_team(s))}


def switch(on: bool) -> dict:
    """Ask the gateway to send us this number's messages, or to stop."""
    if not state()["available"]:
        raise DomainError(code="site_chat_no_gateway")
    if on and not _team():
        raise DomainError(code="site_chat_no_numbers")
    instance, url = settings.QASSA["PLATFORM_WA_INSTANCE"], settings.QASSA["PUBLIC_ADMIN_URL"].rstrip("/") + HOOK_PATH
    now = whatsapp._call("GET", f"/webhook/find/{instance}") or {}
    if now.get("enabled") and now.get("url") and now["url"] != url:      # someone else's connection: never replaced without a person
        raise DomainError(code="site_chat_hook_taken")
    whatsapp._call("POST", f"/webhook/set/{instance}", {"webhook": {
        "enabled": on, "url": url, "headers": {HOOK_HEADER: hook_secret()}, "byEvents": False, "base64": False, "events": ["MESSAGES_UPSERT"]}})
    PlatformSettings.objects.filter(pk=1).update(chat_on=on)
    return state()


# ---------- incoming ----------
def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def _digits(jid) -> str:
    """The number in 9655…:12@s.whatsapp.net; "" for groups, channels and hidden numbers (@lid)."""
    m = re.fullmatch(r"(\d{8,15})(?::\d+)?@s\.whatsapp\.net", jid if isinstance(jid, str) else "")
    return m[1] if m else ""


def _content(message: dict) -> tuple[str, str]:
    text = message.get("conversation") or _dict(message.get("extendedTextMessage")).get("text")
    if isinstance(text, str) and text.strip():
        return "text", text
    for key, kind in KINDS.items():
        if key in message:
            caption = _dict(message[key]).get("caption")
            return kind, caption if isinstance(caption, str) else ""
    return "", ""        # reactions, deletions, protocol messages


def _quoted(data: dict) -> str:
    """Where the id of the message being replied to is depends on the gateway's version."""
    places = [data.get("contextInfo"), *(_dict(v).get("contextInfo") for v in _dict(data.get("message")).values())]
    return next((str(_dict(p)["stanzaId"])[:100] for p in places if _dict(p).get("stanzaId")), "")


def receive(body: dict) -> str:
    """Keep one delivery. Returns what was done with it, for the tests and the log."""
    s, data = PlatformSettings.get(), _dict(body.get("data"))
    key = _dict(data.get("key"))
    if not s.chat_on or body.get("event") != "messages.upsert" or body.get("instance") != settings.QASSA["PLATFORM_WA_INSTANCE"]:
        return "ignored"
    phone = next((n for n in (_digits(key.get(k)) for k in ("remoteJid", "remoteJidAlt", "senderPn")) if n), "")
    wa_id, (kind, text) = str(key.get("id") or "")[:100], _content(_dict(data.get("message")))
    try:
        sent_at = int(data.get("messageTimestamp") or 0)
    except (TypeError, ValueError):
        sent_at = 0
    if not phone or not wa_id or not kind or sent_at < (timezone.now() - TOO_OLD).timestamp():
        return "ignored"
    own = _digits(body.get("sender"))
    if own and own != s.chat_number:
        PlatformSettings.objects.filter(pk=1).update(chat_number=own)
        s.chat_number = own
    text = text.replace("\0", "").strip()
    if phone == own:
        return "ignored"
    if phone in _team(s):
        if key.get("fromMe") or kind != "text":
            return "ignored"
        enqueue("platform.chat_reply", {"from": phone, "text": text[:TEXT_MAX], "quoted": _quoted(data)}, dedupe_key=wa_id)
        return "reply"
    with transaction.atomic():
        if key.get("fromMe"):      # answered by hand on the platform's phone
            chat = SiteChat.objects.select_for_update().filter(phone=phone).first()
            if chat is None:
                return "ignored"
            _answered(chat, text, wa_id, kind=kind)
            return "by hand"
        chat, _ = SiteChat.objects.get_or_create(phone=phone)
        chat = SiteChat.objects.select_for_update().get(pk=chat.pk)
        _, new = SiteChatMessage.objects.get_or_create(wa_id=wa_id, defaults={"chat": chat, "incoming": True, "kind": kind, "body": text[:TEXT_MAX]})
        if not new:
            return "repeated"
        chat.name = " ".join(str(data.get("pushName") or chat.name).replace("\0", "").split())[:80]
        chat.last_at = timezone.now()
        if chat.messages.filter(incoming=True, created_at__gte=timezone.now() - timedelta(hours=1)).count() <= PER_CHAT_HOUR:
            chat.next_at = timezone.now() + WAIT
        chat.save()
    return "message"


# ---------- to the team ----------
def prepare_waiting() -> int:
    """Suggest a reply for each chat that has gone quiet, and tell the team. The call to Claude is made with no transaction open."""
    with transaction.atomic():
        chats = list(SiteChat.objects.select_for_update(skip_locked=True).filter(next_at__lte=timezone.now()).order_by("next_at")[:5])
        for c in chats:
            c.next_at = timezone.now() + CLAIM
            c.save(update_fields=["next_at"])
    for c in chats:
        last = c.messages.filter(incoming=True, answered=False).last()
        if last is None:
            SiteChat.objects.filter(pk=c.pk, next_at=c.next_at).update(next_at=None)
            continue
        draft = drafts.suggest(c)
        with transaction.atomic():
            chat = SiteChat.objects.select_for_update().get(pk=c.pk)
            if chat.next_at != c.next_at:       # another message came meanwhile: they are answered together in a few seconds
                continue
            chat.next_at = None
            chat.save(update_fields=["next_at"])
            last.refresh_from_db()
            if last.answered:
                continue
            last.draft = draft
            last.save(update_fields=["draft"])
            for to in _team():
                enqueue("platform.chat_alert", {"message": last.id, "to": to}, dedupe_key=f"{last.id}:{to}")
    return len(chats)


def _alert_text(m: SiteChatMessage) -> str:
    waiting = reversed(m.chat.messages.filter(incoming=True, answered=False, id__lte=m.id).order_by("-id")[:5])
    # each line of the visitor's is marked, so that it cannot pass for the suggestion or for a line of ours
    said = "\n".join(f"> {line}" for x in waiting for line in ([f"[{x.get_kind_display()}]"] if x.kind != "text" else []) + x.body[:1000].splitlines())
    head = f"KUW1: رسالة رقم {m.id} من +{m.chat.phone}" + (f" ({m.chat.name})" if m.chat.name else "")
    if m.draft:
        return f"{head}\n{said}\n\nالرد المقترح:\n{m.draft}\n\nاعمل «رد» على هذه الرسالة: اكتب «تمام» لإرسال المقترح، أو اكتب ردك بنفسك."
    return f"{head}\n{said}\n\nاعمل «رد» على هذه الرسالة واكتب ردك، ويصل للعميل من رقم KUW1."


@outbox_handler("platform.chat_alert")
def send_alert(ev):
    m, to = SiteChatMessage.objects.select_related("chat").filter(pk=ev.payload["message"], answered=False).first(), ev.payload["to"]
    if m is None or to not in _team() or not PlatformSettings.get().chat_on:
        return
    if SiteChatAlert.objects.filter(created_at__gte=timezone.now() - timedelta(hours=1)).count() >= ALERTS_AN_HOUR:
        return
    SiteChatAlert.objects.create(message=m, to=to, wa_id=whatsapp.send_platform_message(to, _alert_text(m)))


@outbox_handler("platform.chat_note")
def send_note(ev):
    if ev.payload["to"] in _team():
        whatsapp.send_platform_message(ev.payload["to"], ev.payload["text"])


# ---------- the team's answer ----------
def _answered(chat: SiteChat, text: str, wa_id: str, *, by: str = "", kind: str = "text") -> None:
    fields = {"chat": chat, "incoming": False, "kind": kind, "body": text[:TEXT_MAX], "by": by}
    if wa_id:        # the gateway may report our own message before we get here
        SiteChatMessage.objects.get_or_create(wa_id=wa_id, defaults=fields)
    else:
        SiteChatMessage.objects.create(**fields)
    chat.messages.filter(incoming=True, answered=False).update(answered=True)
    chat.next_at, chat.last_at = None, timezone.now()
    chat.save(update_fields=["next_at", "last_at"])


def _find_alert(frm: str, text: str, quoted: str) -> tuple[SiteChatAlert | None, str]:
    mine = SiteChatAlert.objects.select_related("message__chat").filter(to=frm)
    if quoted:
        return mine.filter(wa_id=quoted).first(), text
    m = re.fullmatch(r"#?(\d{1,9})\s+(.+)", text, re.DOTALL)      # "123 تمام": for a phone or gateway that loses what was replied to
    return (mine.filter(message_id=int(m[1])).first(), m[2].strip()) if m else (None, text)


@outbox_handler("platform.chat_reply")
def send_reply(ev):
    frm, team = ev.payload["from"], _team()
    if frm not in team or not PlatformSettings.get().chat_on:
        return

    def tell(to, text):
        enqueue("platform.chat_note", {"to": to, "text": text}, dedupe_key=f"{ev.id}:{to}")
    alert, text = _find_alert(frm, ev.payload["text"], ev.payload["quoted"])
    if alert is None:      # a guess could reach the wrong person
        if SiteChatMessage.objects.filter(incoming=True, answered=False, alerts__to=frm).exists():
            tell(frm, "KUW1: لم يُرسل شيء. اعمل «رد» على رسالة العميل نفسها حتى نعرف لمن الرد.")
        return
    m = alert.message
    chat = SiteChat.objects.select_for_update().get(pk=m.chat_id)
    if text.lower().strip(" .!،") in YES:
        m.refresh_from_db()
        if m.answered:
            return tell(frm, "KUW1: لم يُرسل شيء، تم الرد على هذا العميل من قبل.")
        if chat.messages.filter(incoming=True, id__gt=m.id).exists():
            return tell(frm, "KUW1: لم يُرسل شيء، العميل كتب رسالة جديدة. رد على آخر رسالة منه.")
        if not m.draft:
            return tell(frm, "KUW1: لا يوجد رد مقترح لهذه الرسالة. اكتب الرد بنفسك.")
        text = m.draft
    _answered(chat, text, whatsapp.send_platform_message(chat.phone, text), by=frm)
    tell(frm, f"KUW1: ✅ وصل ردك إلى +{chat.phone}")
    for n in team:
        if n != frm:
            tell(n, f"KUW1: +{frm} رد على +{chat.phone}:\n{text[:500]}")


def forget_old() -> int:
    return SiteChat.objects.filter(last_at__lt=timezone.now() - KEPT).delete()[0]
