"""Conversations on the platform's own WhatsApp number. A visitor's message reaches the team's numbers with a suggested reply; whoever of
them replies to that message (WhatsApp's own "reply") answers the visitor from the platform's number. Nothing goes out unless a person says so.

Incoming: gateway webhook → receive(). A few seconds later prepare_waiting() (every 5 s) suggests a reply and queues one alert per number.
A message can be delivered twice and out of order, so each is kept once by its WhatsApp id.

The conversations have a number of their own (notifications/numbers.py), apart from the one that sends sign-in codes. The gateway reports
our own messages too: those are never read or kept."""
import logging
import re
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from apps.core.errors import DomainError
from apps.core.models import OutboxEvent
from apps.core.services.infra import enqueue, outbox_handler
from apps.notifications import numbers, whatsapp
from apps.platform.models import PlatformSettings, SiteChat, SiteChatAlert, SiteChatMessage
from apps.platform.services import drafts
from apps.platform.services.leads import team_numbers

log = logging.getLogger(__name__)
HOOK_PATH = "/api/v1/platform/whatsapp/hook"
HOOK_HEADER = "X-Kuw1-Hook"
WAIT = timedelta(seconds=8)          # people write one thought in several messages: answer them together
CLAIM = timedelta(minutes=3)         # a worker that stops half-way leaves the chat to the next one after this
TOO_OLD = timedelta(days=1)          # what the gateway replays after a long disconnection
KEPT = timedelta(days=180)
PER_CHAT_HOUR = 20                   # above these the messages are kept, and seen on the phone itself, but nobody is alerted
ALERTS_AN_HOUR = 40                  # to all the team's numbers together; then one notice that there are more
ASKED_AN_HOUR, ASKED_A_DAY = 30, 150     # paid calls to Claude; above them the message goes to the team without a suggestion
BY_NUMBER = timedelta(days=1)        # how long "#123 …" works for an alert
TEXT_MAX = 3500
YES = {"تمام", "موافق", "ارسل", "أرسل", "ابعت", "نعم", "ok", "okay", "yes", "send", "👍"}
KINDS = {"audioMessage": "audio", "imageMessage": "image", "videoMessage": "video", "documentMessage": "file", "stickerMessage": "other",
         "locationMessage": "other", "contactMessage": "other"}


# ---------- switching it on ----------
def _instance() -> str:
    n = numbers.for_chat()
    return n.instance_name if n else ""


def hook_secret() -> str:
    return salted_hmac("platform.site-chat", _instance(), algorithm="sha256").hexdigest()


def is_ours(header: str) -> bool:
    return bool(_instance()) and constant_time_compare(header.encode(), hook_secret().encode())


def _team(s: PlatformSettings | None = None) -> list[str]:
    own = (s or PlatformSettings.get()).chat_number
    return [n for n in team_numbers() if n != own]      # the platform's number is not told about its own messages


def state() -> dict:
    s, n = PlatformSettings.get(), numbers.for_chat()
    return {"on": s.chat_on, "available": whatsapp.adapter() == "evolution" and n is not None and n.state == numbers.OPEN and numbers.usable(n), "suggestions": drafts.available(),
            "numbers": len(_team(s))}


def switch(on: bool) -> dict:
    """Ask the gateway to send us this number's messages, or to stop. Off always works: whatever still arrives is ignored."""
    if not on:
        PlatformSettings.objects.filter(pk=1).update(chat_on=False)
        try:
            told = state()["available"] and _register(False)
        except DomainError as e:
            log.warning("site chat is off, but the gateway was not told: %s", e.code)
            told = False
        return {**state(), "gateway_told": told}
    if not state()["available"]:
        raise DomainError(code="site_chat_no_gateway")
    if not _team():
        raise DomainError(code="site_chat_no_numbers")
    _register(True)
    PlatformSettings.objects.filter(pk=1).update(chat_on=True)
    return {**state(), "gateway_told": True}


def _register(on: bool) -> bool:
    instance, url = _instance(), settings.QASSA["PUBLIC_ADMIN_URL"].rstrip("/") + HOOK_PATH
    now = whatsapp._call("GET", f"/webhook/find/{instance}") or {}
    if now.get("enabled") and now.get("url") and now["url"] != url:      # someone else's connection: never replaced without a person
        raise DomainError(code="site_chat_hook_taken")
    whatsapp._call("POST", f"/webhook/set/{instance}", {"webhook": {
        "enabled": on, "url": url, "headers": {HOOK_HEADER: hook_secret()}, "byEvents": False, "base64": False, "events": ["MESSAGES_UPSERT"]}})
    return True


# ---------- incoming ----------
def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def _digits(jid) -> str:
    """The number in 9655…:12@s.whatsapp.net; "" for groups, channels and hidden numbers (@lid)."""
    m = re.fullmatch(r"(\d{8,15})(?::\d+)?@s\.whatsapp\.net", jid if isinstance(jid, str) else "")
    return m[1] if m else ""


def _sender(key: dict) -> str:
    """The other fields are read only when the main one hides the number: in a group they name the member who wrote."""
    jid = key.get("remoteJid")
    hidden = isinstance(jid, str) and jid.endswith("@lid")
    return next((n for n in (_digits(j) for j in ([key.get("remoteJidAlt"), key.get("senderPn")] if hidden else [jid])) if n), "")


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
    if not s.chat_on or body.get("event") != "messages.upsert" or body.get("instance") != _instance():
        return "ignored"
    if key.get("fromMe"):       # our own: replies, but also sign-in codes and invitations. Never looked into
        return "ignored"
    phone = _sender(key)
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
        if kind != "text":
            return "ignored"
        enqueue("platform.chat_reply", {"from": phone, "text": text[:TEXT_MAX], "quoted": _quoted(data)}, dedupe_key=wa_id)
        return "reply"
    with transaction.atomic():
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
    """Suggest a reply for the chat that has been quiet longest, and tell the team. One run at a time and one chat a run: a slow answer
    from Claude holds one worker for seconds, never the messages of the salons."""
    if not cache.add("platform.site-chat", 1, 60):
        return 0
    try:
        return _prepare()
    finally:
        cache.delete("platform.site-chat")


def _suggest(chat: SiteChat, last: SiteChatMessage) -> str:
    now, asked = timezone.now(), SiteChatMessage.objects.filter(asked_at__isnull=False)
    if asked.filter(asked_at__gte=now - timedelta(hours=1)).count() >= ASKED_AN_HOUR or asked.filter(asked_at__gte=now - timedelta(days=1)).count() >= ASKED_A_DAY:
        return ""
    SiteChatMessage.objects.filter(pk=last.pk).update(asked_at=now)
    try:
        return drafts.suggest(chat)
    except Exception as e:  # noqa: BLE001 — the message must reach the team whatever goes wrong here
        log.error("reply suggestion failed: %s", type(e).__name__)
        return ""


def _prepare() -> int:
    """The call to Claude is made with no transaction open."""
    with transaction.atomic():
        chats = list(SiteChat.objects.select_for_update(skip_locked=True).filter(next_at__lte=timezone.now()).order_by("next_at")[:1])
        for c in chats:
            c.next_at = timezone.now() + CLAIM
            c.save(update_fields=["next_at"])
    for c in chats:
        last = c.messages.filter(incoming=True, answered=False).last()
        if last is None:
            SiteChat.objects.filter(pk=c.pk, next_at=c.next_at).update(next_at=None)
            continue
        team = _team()
        room = SiteChatAlert.objects.filter(created_at__gte=timezone.now() - timedelta(hours=1)).count() + len(team) <= ALERTS_AN_HOUR
        draft = _suggest(c, last) if room else ""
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
            for to in team:
                if room:
                    enqueue("platform.chat_alert", {"message": last.id, "to": to}, dedupe_key=f"{last.id}:{to}")
                else:
                    enqueue("platform.chat_note", {"to": to, "text": "KUW1: وصلت رسائل كثيرة خلال ساعة. الباقي على واتساب رقم المنصة نفسه."},
                            dedupe_key=f"more:{timezone.now():%Y%m%d%H}:{to}")
    return len(chats)


def _alert_text(m: SiteChatMessage) -> str:
    waiting = reversed(m.chat.messages.filter(incoming=True, answered=False, id__lte=m.id).order_by("-id")[:5])
    # each line of the visitor's is marked, so that it cannot pass for the suggestion or for a line of ours
    said = "\n".join(f"> {line}" for x in waiting for line in ([f"[{x.get_kind_display()}]"] if x.kind != "text" else []) + x.body[:1000].splitlines())
    head = f"KUW1: رسالة #{m.id} من +{m.chat.phone}" + (f" ({m.chat.name})" if m.chat.name else "")
    if m.draft:
        return f"{head}\n{said}\n\nالرد المقترح:\n{m.draft}\n\nاعمل «رد» على هذه الرسالة: اكتب «تمام» لإرسال المقترح، أو اكتب ردك بنفسك."
    return f"{head}\n{said}\n\nاعمل «رد» على هذه الرسالة واكتب ردك، ويصل للعميل من رقم KUW1."


def _send(to: str, text: str) -> tuple[str, bool]:
    """The message's id and whether it surely left. A slow gateway may have sent it, so it is not sent again."""
    try:
        n = numbers.for_chat()
        return whatsapp.send_from(n if n and numbers.usable(n) else None, to, text, kind="chat"), True
    except whatsapp.DeliveryUnclear:
        return "", False


@outbox_handler("platform.chat_alert")
def send_alert(ev):
    m, to = SiteChatMessage.objects.select_related("chat").filter(pk=ev.payload["message"], answered=False).first(), ev.payload["to"]
    if m is None or to not in _team() or not PlatformSettings.get().chat_on:
        return
    SiteChatAlert.objects.create(message=m, to=to, wa_id=_send(to, _alert_text(m))[0])


@outbox_handler("platform.chat_note")
def send_note(ev):
    if ev.payload["to"] in _team():
        _send(ev.payload["to"], ev.payload["text"])
    ev.payload = {}      # what was said stays in the conversation only, and goes when that is deleted


# ---------- the team's answer ----------
def _answered(m: SiteChatMessage, chat: SiteChat, text: str, wa_id: str, by: str) -> None:
    """Closes what the person had written up to the message answered. Anything newer still waits for the team."""
    SiteChatMessage.objects.create(chat=chat, incoming=False, body=text[:TEXT_MAX], by=by, wa_id=wa_id or None)
    chat.messages.filter(incoming=True, answered=False, id__lte=m.id).update(answered=True)
    if not chat.messages.filter(incoming=True, answered=False).exists():
        chat.next_at = None
    chat.last_at = timezone.now()
    chat.save(update_fields=["next_at", "last_at"])


def _find_alert(frm: str, text: str, quoted: str) -> tuple[SiteChatAlert | None, str]:
    mine = SiteChatAlert.objects.select_related("message__chat").filter(to=frm)
    if quoted:
        return mine.filter(wa_id=quoted).first(), text
    m = re.fullmatch(r"#(\d{1,9})\s+(.+)", text, re.DOTALL)      # "#123 تمام": for a phone or gateway that loses what was replied to
    recent = mine.filter(message__answered=False, created_at__gte=timezone.now() - BY_NUMBER)
    return (recent.filter(message_id=int(m[1])).first(), m[2].strip()) if m else (None, text)


@outbox_handler("platform.chat_reply")
def on_reply(ev):
    send_reply(ev)
    ev.payload = {}


def send_reply(ev):
    frm, team = ev.payload["from"], _team()
    if frm not in team or not PlatformSettings.get().chat_on:
        return

    def tell(to, text):
        enqueue("platform.chat_note", {"to": to, "text": text}, dedupe_key=f"{ev.id}:{to}")
    alert, text = _find_alert(frm, ev.payload["text"], ev.payload["quoted"])
    if alert is None:      # a guess could reach the wrong person
        if SiteChatMessage.objects.filter(incoming=True, answered=False, alerts__to=frm).exists():
            tell(frm, "KUW1: لم يُرسل شيء. اعمل «رد» على رسالة العميل نفسها حتى نعرف لمن الرد، أو ابدأ بالرقم المكتوب فيها، مثل: #123 ثم الرد.")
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
    wa_id, sure = _send(chat.phone, text)
    _answered(m, chat, text, wa_id, frm)
    tell(frm, f"KUW1: ✅ أُرسل ردك إلى +{chat.phone}" if sure else
         f"KUW1: ⚠️ لم نتأكد أن ردك وصل إلى +{chat.phone}. راجع واتساب رقم المنصة قبل أن تعيد إرساله.")
    for n in team:
        if n != frm:
            tell(n, f"KUW1: +{frm} رد على +{chat.phone}:\n{text[:500]}")


# ---------- forgetting ----------
def _forget(chats) -> int:
    """Delete conversations, with what is left of them in the queue."""
    queue = OutboxEvent.objects.filter(topic__in=("platform.chat_reply", "platform.chat_note"))
    queue.exclude(status=OutboxEvent.Status.PENDING).exclude(payload={}).update(payload={})     # those that could never be sent
    phones = list(chats.values_list("phone", flat=True))
    for phone in phones:
        queue.filter(topic="platform.chat_note", payload__text__icontains=phone).delete()     # "contains" on JSON means the whole value
    chats.delete()
    return len(phones)


def forget_person(phone: str) -> int:
    return _forget(SiteChat.objects.filter(phone=phone))


def forget_old() -> int:
    return _forget(SiteChat.objects.filter(last_at__lt=timezone.now() - KEPT))
