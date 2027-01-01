"""The platform's own WhatsApp numbers: codes and notices leave from each in turn, and a lost number never stops them."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.core.services.infra import process_outbox
from apps.identity.models import User
from apps.notifications import numbers, whatsapp
from apps.notifications.models import PlatformNumber
from apps.platform.models import PlatformSettings

from .conftest import client_for

URL, PW = "/api/v1/platform/whatsapp/numbers", "Ops-Pass-2026!!"


@pytest.fixture
def gate(db, settings, monkeypatch):
    settings.QASSA = {**settings.QASSA, "WHATSAPP_ADAPTER": "evolution", "PLATFORM_WA_INSTANCE": "first"}
    cache.clear()
    g = SimpleNamespace(sent=[], fault={}, state={}, deleted=[], down=False, phone={}, texts=[], stuck=False)

    def call(method, path, body=None):
        name = path.rsplit("/", 1)[-1]
        if g.down:
            raise whatsapp.GatewayDown(message="down")
        if path.startswith("/message/sendText"):
            g.sent.append(name)
            g.texts.append((name, body["number"], body["text"]))
            if name in g.fault:
                raise g.fault[name](message="x")
            return {"key": {"id": "1"}}
        if path.startswith("/instance/connectionState"):
            return {"instance": {"state": g.state.get(name, "open")}}
        if path.startswith("/instance/fetchInstances"):
            name = path.split("=")[-1]
            return [{"ownerJid": g.phone[name] and g.phone[name] + ":7@s.whatsapp.net"}] if name in g.phone else [{"ownerJid": "96555500009:7@s.whatsapp.net"}]
        if path.startswith("/instance/connect"):
            return {"base64": "data:image/png;base64,AA"}
        if method == "DELETE":
            g.deleted.append(path)
            if "/logout/" in path and not g.stuck:
                g.state[name] = "close"
        return {}
    monkeypatch.setattr(whatsapp, "_call", call)
    numbers.every()        # the server's number is the first of them
    return g


def number(name, **kw):
    return PlatformNumber.objects.create(label=name, instance_name=name, **{"state": "open", "phone": "96555500009", "approved_phone": "96555500009", **kw})


def send():
    return whatsapp.send_platform_text("96599912345", "code", kind="staff_mfa")


@pytest.fixture
def staff(db):
    """The main account. Every change carries its password."""
    cache.clear()
    c = client_for(User.objects.create_user("main@qassa.test", PW, is_platform_staff=True, is_superuser=True))
    for m in ("post", "patch", "delete"):
        def call(url, data=None, _do=getattr(c, m), **kw):
            return _do(url, {"password": PW, **(data or {})}, format="json")
        setattr(c, m, call)
    return c


def test_the_servers_number_works_alone_as_before(gate, settings):
    assert whatsapp.platform_available() and send() == "evolution" and gate.sent == ["first"]
    settings.QASSA = {**settings.QASSA, "PLATFORM_WA_INSTANCE": ""}
    PlatformNumber.objects.all().delete()
    assert not whatsapp.platform_available()
    with pytest.raises(whatsapp.ChannelUnavailable):
        send()


def test_each_number_takes_its_turn(gate):
    number("b"), number("c")
    number("paused", is_active=False), number("chat", purpose="chat"), number("fresh", state="new", phone="", approved_phone="")
    number("scanning", state="connecting", phone="", approved_phone=""), number("other", phone="96555511111")
    for _ in range(6):
        send()
    assert sorted(gate.sent[:3]) == ["b", "c", "first"] and gate.sent[:3] == gate.sent[3:]


def test_a_number_rests_after_its_share_but_codes_never_stop(gate):
    b = number("b", per_day=1)
    for _ in range(5):
        send()
    assert gate.sent.count("b") == 1 and numbers.sent_today(b) == 1
    PlatformNumber.objects.update(per_day=1)
    send(), send()
    assert len(gate.sent) == 7


def test_a_lost_number_is_passed_over_and_used_again_when_back(gate):
    number("b")
    gate.fault["first"], gate.state["first"] = whatsapp.GatewayError, "close"
    assert send() == "evolution" and gate.sent == ["first", "b"]
    send()
    assert gate.sent == ["first", "b", "b"]                                 # not tried again while it is off
    gate.fault.clear(), gate.state.clear()
    assert numbers.check_all() == 0
    send()
    assert gate.sent[-1] == "first"


def test_a_message_that_may_have_arrived_is_not_sent_from_another_number(gate):
    number("b")
    gate.fault["first"] = whatsapp.GatewayUnclear
    with pytest.raises(whatsapp.DeliveryUnclear):
        send()
    assert gate.sent == ["first"]


def test_no_gateway_no_second_try_and_a_dead_pool_says_so(gate):
    number("b")
    gate.down = True
    with pytest.raises(whatsapp.ChannelUnavailable):
        send()
    gate.down = False
    for n in "cde":
        number(n)
    gate.fault = {n: whatsapp.GatewayError for n in ("first", "b", "c", "d", "e")}
    with pytest.raises(whatsapp.ChannelUnavailable):
        send()
    assert len(gate.sent) == 3                                              # a wrong phone number is not tried from all of them


def test_who_may_change_them(gate, staff, company_a):
    """The phone behind a number shows every sign-in code it sends: ordinary staff, or a session without the password, must not link one."""
    n = number("b")
    owner = client_for(User.objects.get(memberships__tenant=company_a[0], memberships__role__key="owner"))
    ops = client_for(User.objects.create_user("ops@qassa.test", PW, is_platform_staff=True))
    main = client_for(User.objects.get(email="main@qassa.test"))
    plain = {"password": PW}

    def tries(c, body):
        return [c.post(URL, {"label": "x", "purpose": "codes", **body}, format="json"), c.patch(f"{URL}/{n.id}", {"is_active": False, **body}, format="json"),
                c.delete(f"{URL}/{n.id}", body, format="json"), c.post(f"{URL}/{n.id}/link", body, format="json")]
    assert ops.get(URL).status_code == 200 and owner.get(URL).status_code == 403 and APIClient().get(URL).status_code in (401, 403)
    assert all(r.status_code in (401, 403) for r in tries(APIClient(), plain))
    for c in (owner, ops):
        cache.clear()
        assert [r.status_code for r in tries(c, plain)] == [403] * 4
    cache.clear()
    assert all(r.json()["error"]["code"] == "invalid_credentials" for r in tries(main, {"password": "wrong"}))
    assert [r.status_code for r in tries(main, {})] == [400] * 4
    assert 429 in [r.status_code for r in tries(main, {"password": "wrong"}) + tries(main, {"password": "wrong"})]
    n.refresh_from_db()
    assert n.is_active and not gate.deleted and not PlatformNumber.objects.filter(label="x").exists()


def test_a_number_that_was_never_scanned_is_no_number(gate, settings, staff):
    settings.QASSA = {**settings.QASSA, "PLATFORM_WA_INSTANCE": ""}
    PlatformNumber.objects.all().delete()
    n = staff.post(URL, {"label": "x", "purpose": "codes"}).json()["id"]
    gate.state[PlatformNumber.objects.get().instance_name] = "connecting"
    assert staff.post(f"{URL}/{n}/link").json()["state"] == "connecting" and not whatsapp.platform_available()


def test_another_phone_behind_a_number_is_not_used_until_linked_again(gate, staff):
    PlatformSettings.get()
    PlatformSettings.objects.update(sales_whatsapp="96555500001")
    b = number("b")
    gate.phone["b"] = "96599999999"
    numbers.check_all(), numbers.check_all()
    process_outbox()
    told = [(name, to) for name, to, text in gate.texts if "تنبيه أمان" in text and "+96599999999" in text]
    assert told == [("first", "96555500001")]                               # once, and from the number that was already working
    gate.sent.clear()
    send(), send()
    assert gate.sent == ["first", "first"]
    assert next(x for x in staff.get(URL).json() if x["id"] == b.id)["wrong_phone"]
    gate.stuck = True                                                       # asking for the QR must not approve the phone that is on it
    assert staff.post(f"{URL}/{b.id}/link").status_code == 503
    numbers.check_all(), send()
    assert "b" not in gate.sent
    gate.stuck = False
    assert staff.post(f"{URL}/{b.id}/link").json()["qr"] and "/instance/logout/b" in gate.deleted
    gate.state.clear()
    gate.phone["b"] = "96555500009"
    assert not staff.get(f"{URL}/{b.id}").json()["wrong_phone"]
    gate.sent.clear()
    send(), send()
    assert "b" in gate.sent
    assert staff.post(f"{URL}/{b.id}/link").json()["error"]["code"] == "wa_number_open"      # working: not cut off by mistake


def test_the_team_hears_of_a_newly_linked_number(gate, staff):
    PlatformSettings.get()
    PlatformSettings.objects.update(sales_whatsapp="96555500001")
    n = staff.post(URL, {"label": "رقم ٢", "purpose": "codes"}).json()["id"]
    staff.post(f"{URL}/{n}/link")
    gate.phone[PlatformNumber.objects.get(pk=n).instance_name] = "96555522222"
    staff.get(f"{URL}/{n}")
    process_outbox()
    assert [(name, to) for name, to, text in gate.texts if "+96555522222" in text] == [("first", "96555500001")]


def test_adding_and_linking_a_number(gate, staff):
    r = staff.post(URL, {"label": "رقم ٢", "purpose": "codes", "per_day": 50, "instance_name": "first", "state": "open"})
    assert r.status_code == 201 and r.json()["state"] == "new"
    n = PlatformNumber.objects.get(label="رقم ٢")
    assert n.instance_name.startswith("kuw1-")                              # the client does not choose it
    send(), send()
    assert gate.sent == ["first", "first"]                                  # not used before it is linked
    gate.state[n.instance_name] = "connecting"
    r = staff.post(f"{URL}/{n.id}/link")
    assert r.json()["qr"].startswith("data:image/png") and r.json()["state"] == "connecting"
    gate.state.clear()
    r = staff.get(f"{URL}/{n.id}").json()
    assert r["state"] == "open" and r["phone"] == "96555500009" and "instance_name" not in r
    send()
    assert gate.sent[-1] == n.instance_name
    assert [x["first"] for x in staff.get(URL).json()] == [False, True] or [x["first"] for x in staff.get(URL).json()] == [True, False]
    assert staff.post(URL, {"label": "x", "purpose": "marketing"}).status_code == 400
    assert staff.post(URL, {"label": "x", "purpose": "codes", "per_day": 0}).status_code == 400
    assert AuditLog.objects.filter(action="platform.wa_number_added").exists()


def test_the_last_connected_number_for_codes_stays(gate, staff):
    first = numbers.every()[0]
    b = number("b", state="close")
    code = lambda r: r.json()["error"]["code"]  # noqa: E731
    assert code(staff.patch(f"{URL}/{first.id}", {"is_active": False})) == "wa_number_last"
    PlatformNumber.objects.filter(pk=b.pk).update(state="open")
    assert staff.patch(f"{URL}/{first.id}", {"is_active": False}).status_code == 200
    assert code(staff.delete(f"{URL}/{b.id}")) == "wa_number_last"
    assert code(staff.delete(f"{URL}/{first.id}")) == "wa_number_first"
    assert staff.patch(f"{URL}/{first.id}", {"is_active": True, "label": "أ"}).json()["label"] == "أ"
    assert staff.delete(f"{URL}/{b.id}").status_code == 204
    assert gate.deleted == ["/instance/logout/b", "/instance/delete/b"] and not PlatformNumber.objects.filter(pk=b.pk).exists()


def test_the_visitors_number_is_one_and_stays_while_in_use(gate, staff):
    r = staff.post(URL, {"label": "الموقع", "purpose": "chat"})
    n = r.json()["id"]
    code = lambda r: r.json()["error"]["code"]  # noqa: E731
    assert code(staff.post(URL, {"label": "ثاني", "purpose": "chat"})) == "wa_number_one_chat"
    assert code(staff.patch(f"{URL}/{n}", {"is_active": False})) == "wa_number_chat_switch"
    PlatformSettings.get()
    PlatformSettings.objects.update(chat_on=True)
    assert code(staff.delete(f"{URL}/{n}")) == "wa_number_chat_on"
    PlatformSettings.objects.update(chat_on=False)
    assert staff.delete(f"{URL}/{n}").status_code == 204 and not gate.deleted      # it was never linked


def test_a_number_the_gateway_would_not_let_go_stays_on_the_list(gate, staff, monkeypatch):
    number("b")
    c = number("c")
    before = whatsapp._call

    def call(method, path, body=None):
        if method == "DELETE":
            raise whatsapp.GatewayError(message="x", details={"status": 500})
        return before(method, path, body)
    monkeypatch.setattr(whatsapp, "_call", call)
    assert staff.delete(f"{URL}/{c.id}").status_code >= 400 and PlatformNumber.objects.filter(pk=c.pk).exists()


def test_the_only_number_tells_of_its_own_new_phone(gate, staff):
    """The first day: there is just the server's number. It stays in use, so the team must hear of it."""
    PlatformSettings.get()
    PlatformSettings.objects.update(sales_whatsapp="96555500001")
    numbers.check_all()
    process_outbox()
    assert not gate.texts                                                   # the phone it always had: nothing to tell
    gate.phone["first"] = "96599999999"
    numbers.check_all()
    process_outbox()
    assert [(name, to) for name, to, text in gate.texts if "+96599999999" in text] == [("first", "96555500001")]
    assert staff.get(URL).json()[0]["wrong_phone"] and send() == "evolution"


def test_a_code_scanned_too_late_approves_nobody(gate, staff):
    b = number("b")
    gate.phone["b"] = "96599999999"
    gate.state["b"] = "close"
    for name in ("b", "first"):
        n = PlatformNumber.objects.get(instance_name=name)
        gate.state[name] = "close"
        assert staff.post(f"{URL}/{n.id}/link").status_code == 200
    PlatformNumber.objects.update(link_until=timezone.now() - timedelta(seconds=1))
    gate.state.clear()
    gate.phone["first"] = "96588888888"
    numbers.check_all()
    assert all(x["wrong_phone"] for x in staff.get(URL).json())
    b.refresh_from_db()
    assert not numbers.usable(b)


def test_a_number_connected_to_an_unknown_phone_waits(gate):
    b = number("b")
    gate.phone["b"] = ""
    numbers.check_all()
    b.refresh_from_db()
    assert not numbers.usable(b) and b.approved_phone                       # used again as soon as the gateway names the approved phone
    gate.phone.clear()
    numbers.check_all()
    b.refresh_from_db()
    assert numbers.usable(b)
