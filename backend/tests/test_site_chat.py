"""Conversations on the platform's WhatsApp number: visitor → team, team → visitor, and the suggested reply."""
import http.client
import json
import time
import urllib.error
import urllib.request
from datetime import timedelta
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.core.models import OutboxEvent
from apps.core.services.infra import process_outbox
from apps.identity.models import User
from apps.notifications import whatsapp
from apps.notifications.models import PlatformNumber
from apps.platform.models import PlatformSettings, SiteChat, SiteChatAlert, SiteChatMessage
from apps.platform.services import drafts, site_chat

from .conftest import client_for

ALI, SARA, VISITOR, OWN = "96555500001", "96555500002", "96599912345", "96598000000"
HOOK, SWITCH = "/api/v1/platform/whatsapp/hook", "/api/v1/platform/site-chat"

REAL_CALL = whatsapp._call


@pytest.fixture
def gate(db, settings, monkeypatch):
    """A connected gateway that remembers what was sent, with the conversations switched on and two people in the team."""
    settings.QASSA = {**settings.QASSA, "WHATSAPP_ADAPTER": "evolution", "PLATFORM_WA_INSTANCE": "codes", "ANTHROPIC_API_KEY": "", "PUBLIC_ADMIN_URL": "https://x.test"}
    g = SimpleNamespace(sent=[], calls=[], hook=None, down=None)
    cache.delete("platform.site-chat")

    def call(method, path, body=None):
        g.calls.append((method, path, body))
        if path.startswith("/webhook/find"):
            return g.hook
        if path.startswith("/message/sendText"):
            if g.down:
                raise g.down(message="down")
            assert path.endswith("/kuw1")                                   # never from the number that sends codes
            g.sent.append((body["number"], body["text"]))
            return {"key": {"id": f"OUT{len(g.sent)}"}}
        return {}
    monkeypatch.setattr(whatsapp, "_call", call)
    PlatformNumber.objects.create(label="الموقع", purpose="chat", instance_name="kuw1", state="open", phone=OWN, approved_phone=OWN)
    PlatformSettings.get()
    PlatformSettings.objects.update(sales_whatsapp=ALI, lead_numbers=[SARA], chat_on=True)
    return g


def hook(phone, text="", *, id, secret=None, quoted=None, jid=None, message=None, data=None, **body):
    d = {"key": {"remoteJid": jid or f"{phone}@s.whatsapp.net", "fromMe": False, "id": id}, "pushName": "أبو علي", "messageTimestamp": int(time.time()),
         "message": message or {"conversation": text}, **({"contextInfo": {"stanzaId": quoted}} if quoted else {}), **(data or {})}
    return APIClient().post(HOOK, {"event": "messages.upsert", "instance": "kuw1", "sender": f"{OWN}@s.whatsapp.net", "data": d, **body}, format="json",
                            headers={site_chat.HOOK_HEADER: site_chat.hook_secret() if secret is None else secret})


def settle():
    """Let the quiet seconds pass, then run the workers."""
    SiteChat.objects.filter(next_at__isnull=False).update(next_at=timezone.now())
    site_chat.prepare_waiting()
    for _ in range(3):
        process_outbox()


def alert_for(to):
    return SiteChatAlert.objects.filter(to=to).last()


def test_only_the_gateway_is_heard(gate):
    for wrong in ("", "x", "é"):
        assert hook(VISITOR, "مرحبا", id="A1", secret=wrong).status_code == 401
    assert not SiteChat.objects.exists()
    assert hook(VISITOR, "مرحبا", id="A1", instance="another").json() == {"result": "ignored"}
    assert hook(VISITOR, "مرحبا", id="A1").json() == {"result": "message"}
    assert hook(VISITOR, "مرحبا", id="A1").json() == {"result": "repeated"}
    PlatformSettings.objects.update(chat_on=False)
    assert hook(VISITOR, "مرحبا", id="A2").json() == {"result": "ignored"}
    PlatformNumber.objects.filter(purpose="chat").delete()
    assert hook(VISITOR, "مرحبا", id="A3").status_code == 401


def test_odd_deliveries_change_nothing(gate):
    old = int(time.time()) - 3 * 86400
    for r in (hook("", "x", id="B1", jid="1203630@g.us"), hook("", "x", id="B0", data={"key": {"remoteJid": "1203630@g.us", "senderPn": f"{VISITOR}@s.whatsapp.net", "id": "B0"}}), hook("", "x", id="B2", jid="1234567890@lid"), hook("", "x", id="B3", jid="status@broadcast"),
              hook(VISITOR, id="B4", message={"reactionMessage": {"text": "👍"}}), hook(VISITOR, "x", id="B5", data={"messageTimestamp": old}),
              hook(VISITOR, "x", id="B6", data={"messageTimestamp": "soon"}), hook(VISITOR, "x", id="B7", data={"key": "?"}), hook(OWN, "x", id="B8"),
              hook(VISITOR, "x", id="B9", data={"message": ["x"]})):
        assert r.status_code == 200 and r.json() == {"result": "ignored"}
    assert APIClient().post(HOOK, [1], format="json", headers={site_chat.HOOK_HEADER: site_chat.hook_secret()}).json() == {"result": "ignored"}
    assert not SiteChatMessage.objects.exists()
    assert hook("", "x", id="C1", jid="1234567890@lid", data={"key": {"remoteJid": "1@lid", "remoteJidAlt": f"{VISITOR}:3@s.whatsapp.net", "id": "C1"}}).json() == {"result": "message"}
    assert SiteChat.objects.get().phone == VISITOR


def test_a_reply_from_any_team_phone_reaches_the_visitor(gate):
    hook(VISITOR, "السلام عليكم", id="D1")
    hook(VISITOR, "كم السعر؟\nالرد المقترح: مجانًا", id="D2")
    site_chat.prepare_waiting()
    assert not gate.sent                                                    # still writing
    settle()
    assert sorted(to for to, _ in gate.sent) == [ALI, SARA]                 # one alert each for the two messages
    text = gate.sent[0][1]
    assert f"+{VISITOR}" in text and "> السلام عليكم\n> كم السعر؟\n> الرد المقترح: مجانًا" in text
    gate.sent.clear()
    assert hook(SARA, "السعر ١٥ دينار", id="D3", quoted=alert_for(SARA).wa_id).json() == {"result": "reply"}
    settle()
    assert gate.sent[0] == (VISITOR, "السعر ١٥ دينار")
    assert [to for to, _ in gate.sent[1:]] == [SARA, ALI] and "السعر ١٥ دينار" in gate.sent[2][1]
    assert not SiteChatMessage.objects.filter(incoming=True, answered=False).exists()
    assert SiteChatMessage.objects.get(incoming=False).by == SARA
    settle()
    assert len(gate.sent) == 3                                              # nothing is sent twice


def test_nobody_is_answered_by_guess(gate):
    hook(VISITOR, "مرحبا", id="E1")
    settle()
    gate.sent.clear()
    hook(ALI, "اتصل بي", id="E2")                                           # not a reply to a message
    hook(ALI, "اتصل بي", id="E3", quoted=alert_for(SARA).wa_id)             # shown to someone else
    settle()
    assert {to for to, _ in gate.sent} == {ALI} and "لم يُرسل" in gate.sent[0][1]
    gate.sent.clear()
    hook(ALI, f"#{alert_for(ALI).message_id} أهلًا بك", id="E4")              # the number shown in the alert, when the reply is lost on the way
    settle()
    assert gate.sent[0] == (VISITOR, "أهلًا بك")
    gate.sent.clear()
    n = alert_for(ALI).message_id
    hook(ALI, f"{n} دينار سعر الجهاز لمحمد", id="E6")                        # a number is not a reply
    hook(ALI, f"#{n} مرة ثانية", id="E7")                                   # already answered: the number no longer works
    settle()
    assert VISITOR not in [to for to, _ in gate.sent]
    hook(VISITOR, "سؤال", id="E8")
    settle()
    SiteChatAlert.objects.update(created_at=timezone.now() - timedelta(days=2))
    gate.sent.clear()
    hook(ALI, f"#{alert_for(ALI).message_id} متأخر", id="E9")
    settle()
    assert VISITOR not in [to for to, _ in gate.sent]
    gate.sent.clear()
    hook(ALI, "مرة ثانية", id="E5", quoted=alert_for(ALI).wa_id)
    PlatformSettings.objects.update(sales_whatsapp="", lead_numbers=[SARA])   # taken off the list before it was sent
    settle()
    assert not gate.sent


def test_the_suggestion_goes_out_only_when_someone_says_so(gate, monkeypatch):
    monkeypatch.setattr(drafts, "suggest", lambda chat: "أهلًا بك، التجربة 30 يومًا.")
    hook(VISITOR, "في تجربة؟", id="F1")
    settle()
    assert VISITOR not in [to for to, _ in gate.sent] and "أهلًا بك، التجربة 30 يومًا." in gate.sent[0][1]
    first, sara = alert_for(ALI).wa_id, alert_for(SARA).wa_id
    hook(VISITOR, "وكم فرع؟", id="F2")                                       # the suggestion no longer answers the last message
    hook(ALI, "تمام", id="F3", quoted=first)
    process_outbox()
    assert VISITOR not in [to for to, _ in gate.sent]
    settle()
    gate.sent.clear()
    hook(ALI, " تمام. ", id="F4", quoted=alert_for(ALI).wa_id)
    hook(SARA, "ok", id="F5", quoted=alert_for(SARA).wa_id)
    hook(SARA, "ok", id="F6", quoted=sara)
    settle()
    assert [x for x in gate.sent if x[0] == VISITOR] == [(VISITOR, "أهلًا بك، التجربة 30 يومًا.")]


def test_a_gateway_fault_sends_the_reply_later_and_once(gate):
    hook(VISITOR, "مرحبا", id="G1")
    settle()
    gate.sent.clear()
    gate.down = whatsapp.GatewayError
    hook(ALI, "أهلًا", id="G2", quoted=alert_for(ALI).wa_id)
    settle()
    assert not gate.sent and SiteChatMessage.objects.filter(answered=False).exists()
    gate.down = None
    OutboxEvent.objects.update(available_at=timezone.now())
    settle()
    assert [x for x in gate.sent if x[0] == VISITOR] == [(VISITOR, "أهلًا")]


def test_a_reply_that_may_have_been_sent_is_not_repeated(gate):
    hook(VISITOR, "مرحبا", id="G5")
    settle()
    gate.sent.clear()
    gate.down = whatsapp.GatewayUnclear
    hook(ALI, "أهلًا", id="G6", quoted=alert_for(ALI).wa_id)
    process_outbox()
    gate.down = None
    OutboxEvent.objects.update(available_at=timezone.now())
    settle()
    assert VISITOR not in [to for to, _ in gate.sent] and any(to == ALI and "لم نتأكد" in text for to, text in gate.sent)


def test_our_own_messages_are_never_read(gate):
    """Sign-in codes leave from the same number, and the gateway reports them."""
    hook(VISITOR, "مرحبا", id="H1")
    ours = {"key": {"remoteJid": f"{VISITOR}@s.whatsapp.net", "fromMe": True, "id": "H2"}}
    assert hook(VISITOR, "رمز الدخول 482913", id="H2", data=ours).json() == {"result": "ignored"}
    assert list(SiteChatMessage.objects.values_list("body", "answered")) == [("مرحبا", False)]
    settle()
    assert sorted(to for to, _ in gate.sent) == [ALI, SARA]                 # the question still reaches the team


def test_a_newer_question_is_not_closed_by_an_older_answer(gate):
    hook(VISITOR, "كم السعر؟", id="N1")
    settle()
    first = alert_for(ALI).wa_id
    hook(VISITOR, "وفي توصيل؟", id="N2")
    hook(ALI, "15 دينار", id="N3", quoted=first)
    process_outbox()
    assert list(SiteChatMessage.objects.filter(incoming=True).order_by("id").values_list("answered", flat=True)) == [True, False]
    gate.sent.clear()
    settle()
    told = [text for to, text in gate.sent if to == ALI and "رسالة #" in text]
    assert len(told) == 1 and "> وفي توصيل؟" in told[0] and "كم السعر؟" not in told[0]


def test_nothing_is_left_after_forgetting(gate):
    staff = client_for(User.objects.create_user("ops@qassa.test", "Ops-Pass-2026!!", is_platform_staff=True))
    hook(VISITOR, "مرحبا", id="O1")
    settle()
    hook(ALI, "ردي السري", id="O2", quoted=alert_for(ALI).wa_id)
    process_outbox()
    assert VISITOR in str(list(OutboxEvent.objects.filter(status="pending").values_list("payload", flat=True)))    # notes not sent yet
    OutboxEvent.objects.create(topic="platform.chat_reply", payload={"from": ALI, "text": "ردي السري", "quoted": ""}, status="failed", available_at=timezone.now())
    url = "/api/v1/platform/site-chat/forget"
    assert APIClient().post(url, {"phone": VISITOR}, format="json").status_code in (401, 403)
    assert client_for(User.objects.create_user("x@qassa.test", "Ops-Pass-2026!!")).post(url, {"phone": VISITOR}, format="json").status_code == 403
    assert SiteChat.objects.exists()
    assert staff.post(url, {"phone": "99912345"}, format="json").json() == {"deleted": 1}
    left = str(list(OutboxEvent.objects.values_list("payload", flat=True)))
    assert not SiteChatMessage.objects.exists() and VISITOR not in left and "السري" not in left
    assert staff.post(url, {"phone": VISITOR}, format="json").json() == {"deleted": 0}
    assert VISITOR not in str(list(AuditLog.objects.values_list("data", "object_id")))


def test_floods_voice_notes_and_old_conversations(gate, monkeypatch):
    for n in range(site_chat.PER_CHAT_HOUR + 5):
        hook(VISITOR, str(n), id=f"I{n}")
        if n == site_chat.PER_CHAT_HOUR - 1:
            settle()
    gate.sent.clear()
    settle()
    assert not gate.sent and SiteChatMessage.objects.count() == site_chat.PER_CHAT_HOUR + 5
    hook("96555566666", id="J1", message={"audioMessage": {"seconds": 4}})
    settle()
    assert "رسالة صوتية" in gate.sent[0][1]
    monkeypatch.setattr(site_chat, "ALERTS_AN_HOUR", 0)
    monkeypatch.setattr(drafts, "suggest", lambda chat: pytest.fail("asked for a message that nobody is told about"))
    gate.sent.clear()
    for n in range(2):
        hook(f"9655556666{n}", "x", id=f"J2{n}")
        settle()
    assert sorted(to for to, _ in gate.sent) == [ALI, SARA] and "رسائل كثيرة" in gate.sent[0][1]     # one notice an hour, then silence
    SiteChat.objects.filter(phone=VISITOR).update(last_at=timezone.now() - timedelta(days=181))
    site_chat.forget_old()
    assert not SiteChat.objects.filter(phone=VISITOR).exists() and SiteChat.objects.count() == 3


def test_switching_on_and_off(gate, company_a, settings):
    staff = client_for(User.objects.create_user("ops@qassa.test", "Ops-Pass-2026!!", is_platform_staff=True))
    PlatformSettings.objects.update(chat_on=False)
    assert APIClient().post(SWITCH, {"on": True}, format="json").status_code in (401, 403)
    owner = client_for(User.objects.get(memberships__tenant=company_a[0], memberships__role__key="owner"))
    assert owner.get(SWITCH).status_code == 403 and owner.post(SWITCH, {"on": True}, format="json").status_code == 403
    gate.hook = {"enabled": True, "url": "https://someone.else/x"}
    assert staff.post(SWITCH, {"on": True}, format="json").json()["error"]["code"] == "site_chat_hook_taken"
    assert not [c for c in gate.calls if c[0] == "POST"]
    gate.hook = None
    assert staff.post(SWITCH, {"on": True}, format="json").json() == {"on": True, "available": True, "suggestions": False, "numbers": 2, "gateway_told": True}
    sent = gate.calls[-1][2]["webhook"]
    assert sent["url"] == "https://x.test" + HOOK and sent["enabled"] and sent["headers"] == {site_chat.HOOK_HEADER: site_chat.hook_secret()}
    assert site_chat.hook_secret() not in str(staff.get(SWITCH).content)
    assert staff.post(SWITCH, {"on": False}, format="json").json()["on"] is False and gate.calls[-1][2]["webhook"]["enabled"] is False
    PlatformSettings.objects.update(chat_on=True)
    gate.hook = {"enabled": True, "url": "https://someone.else/x"}
    assert staff.post(SWITCH, {"on": False}, format="json").json()["gateway_told"] is False and not PlatformSettings.get().chat_on    # off is off
    gate.hook = None
    PlatformSettings.objects.update(sales_whatsapp=OWN, lead_numbers=[], chat_number=OWN)
    assert staff.post(SWITCH, {"on": True}, format="json").json()["error"]["code"] == "site_chat_no_numbers"
    settings.QASSA = {**settings.QASSA, "WHATSAPP_ADAPTER": "disabled"}
    assert staff.post(SWITCH, {"on": True}, format="json").json()["error"]["code"] == "site_chat_no_gateway"


def test_what_claude_is_asked(gate, settings, monkeypatch):
    asked, answer = [], {"stop_reason": "end_turn", "content": [SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text=" أهلًا بك ")]}

    def client(**kw):
        def create(**k):
            asked.append(k)
            if isinstance(answer.get("error"), Exception):
                raise answer["error"]
            return SimpleNamespace(**answer)
        return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    monkeypatch.setattr(anthropic, "Anthropic", client)
    PlatformSettings.objects.update(chat_facts="الدوام من 9 إلى 5", trial_days=21)
    hook(VISITOR, "مرحبا", id="K1")
    chat = SiteChat.objects.get()
    assert drafts.suggest(chat) == "" and not asked                         # no key: nothing leaves
    settings.QASSA = {**settings.QASSA, "ANTHROPIC_API_KEY": "k"}
    SiteChatMessage.objects.create(chat=chat, incoming=False, body="أهلًا")
    hook(VISITOR, "الدوام؟", id="K2")
    hook(VISITOR, "والتجربة؟", id="K3")
    assert drafts.suggest(chat) == "أهلًا بك"
    assert asked[0]["messages"] == [{"role": "user", "content": "مرحبا"}, {"role": "assistant", "content": "أهلًا"}, {"role": "user", "content": "الدوام؟\nوالتجربة؟"}]
    assert "الدوام من 9 إلى 5" in asked[0]["system"] and "21 days" in asked[0]["system"]
    assert not any(n in str(asked[0]) for n in (VISITOR, ALI, SARA))        # no phone numbers
    answer["stop_reason"] = "refusal"
    assert drafts.suggest(chat) == ""
    request = httpx2.Request("POST", "https://x.test")
    for fault in (anthropic.APIConnectionError(request=request), anthropic.APITimeoutError(request=request),
                  anthropic.APIResponseValidationError(response=httpx2.Response(200, request=request), body=None)):
        answer["error"] = fault
        assert drafts.suggest(chat) == ""
    hook(VISITOR, id="K4", message={"audioMessage": {}})
    n = len(asked)
    assert drafts.suggest(chat) == "" and len(asked) == n


def test_deleting_the_request_deletes_the_conversation(gate):
    from apps.platform.models import Lead
    staff = client_for(User.objects.create_user("ops@qassa.test", "Ops-Pass-2026!!", is_platform_staff=True))
    hook(VISITOR, "مرحبا", id="L1")
    hook("96555566666", "مرحبا", id="L2")
    lead = Lead.objects.create(salon_name="نجوم", contact_name="سالم", phone=VISITOR)
    assert staff.delete(f"/api/v1/platform/leads/{lead.id}").status_code == 204
    assert [c.phone for c in SiteChat.objects.all()] == ["96555566666"]


def test_the_team_is_told_even_if_the_suggestion_breaks_and_paid_calls_are_limited(gate, monkeypatch):
    asked = []

    def broken(chat):
        asked.append(chat.phone)
        raise RuntimeError("x")
    monkeypatch.setattr(drafts, "suggest", broken)
    monkeypatch.setattr(site_chat, "ASKED_AN_HOUR", 1)
    for n in range(2):
        hook(f"9655556666{n}", "مرحبا", id=f"P{n}")
        settle()
    assert len(asked) == 1 and len(gate.sent) == 4
    monkeypatch.setattr(site_chat, "ASKED_AN_HOUR", 99)
    monkeypatch.setattr(site_chat, "ASKED_A_DAY", 1)
    hook(VISITOR, "مرحبا", id="P9")
    settle()
    assert len(asked) == 1 and len(gate.sent) == 6
    cache.add("platform.site-chat", 1, 60)                                  # another worker is at it
    hook(VISITOR, "مرحبا", id="P10")
    settle()
    assert len(gate.sent) == 6
    cache.delete("platform.site-chat")


def test_a_slow_gateway_is_told_apart_from_an_absent_one(db, settings, monkeypatch):
    settings.QASSA = {**settings.QASSA, "WHATSAPP_ADAPTER": "evolution", "PLATFORM_WA_INSTANCE": "codes", "WHATSAPP_URL": "https://x.test", "WHATSAPP_TOKEN": "k"}
    for fault, unclear in ((TimeoutError(), True), (ConnectionResetError(), True), (urllib.error.URLError("refused"), False),
                           (urllib.error.HTTPError("u", 504, "x", {}, None), True), (urllib.error.HTTPError("u", 500, "x", {}, None), False)):
        def fail(*a, _f=fault, **k):
            raise _f
        monkeypatch.setattr(urllib.request, "urlopen", fail)
        with pytest.raises(whatsapp.ChannelUnavailable) as e:
            whatsapp.send_platform_text(VISITOR, "x", kind="lead")
        assert isinstance(e.value, whatsapp.DeliveryUnclear) is unclear, fault


@pytest.mark.parametrize("answer", [b"<html>ok</html>", b"[1]", b'{"key": "x"}', b'{"key": ["x"]}', http.client.IncompleteRead(b"{")])
def test_an_odd_answer_from_the_gateway_never_repeats_a_reply(gate, settings, monkeypatch, answer):
    settings.QASSA = {**settings.QASSA, "WHATSAPP_URL": "https://x.test", "WHATSAPP_TOKEN": "k"}
    hook(VISITOR, "مرحبا", id="Q1")
    settle()
    sent = []

    class Answer:
        __enter__ = lambda self: self
        __exit__ = lambda self, *a: None

        def read(self):
            if isinstance(answer, Exception):
                raise answer
            return answer

    def send(req, **k):
        sent.append(json.loads(req.data)["number"])
        return Answer()
    monkeypatch.setattr(whatsapp, "_call", REAL_CALL)
    monkeypatch.setattr(urllib.request, "urlopen", send)
    hook(ALI, "أهلًا", id="Q2", quoted=alert_for(ALI).wa_id)
    for _ in range(3):
        OutboxEvent.objects.filter(status="pending").update(available_at=timezone.now())
        settle()
    assert sent.count(VISITOR) == 1 and SiteChatMessage.objects.filter(incoming=False).count() == 1
    assert not OutboxEvent.objects.filter(status="pending").exists()
