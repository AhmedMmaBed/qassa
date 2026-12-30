"""The platform's own WhatsApp numbers: codes and notices leave from each in turn, and a lost number never stops them."""
from types import SimpleNamespace

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.identity.models import User
from apps.notifications import numbers, whatsapp
from apps.notifications.models import PlatformNumber
from apps.platform.models import PlatformSettings

from .conftest import client_for

URL = "/api/v1/platform/whatsapp/numbers"


@pytest.fixture
def gate(db, settings, monkeypatch):
    settings.QASSA = {**settings.QASSA, "WHATSAPP_ADAPTER": "evolution", "PLATFORM_WA_INSTANCE": "first"}
    cache.clear()
    g = SimpleNamespace(sent=[], fault={}, state={}, deleted=[], down=False)

    def call(method, path, body=None):
        name = path.rsplit("/", 1)[-1]
        if g.down:
            raise whatsapp.GatewayDown(message="down")
        if path.startswith("/message/sendText"):
            g.sent.append(name)
            if name in g.fault:
                raise g.fault[name](message="x")
            return {"key": {"id": "1"}}
        if path.startswith("/instance/connectionState"):
            return {"instance": {"state": g.state.get(name, "open")}}
        if path.startswith("/instance/fetchInstances"):
            return [{"ownerJid": "96555500009@s.whatsapp.net"}]
        if path.startswith("/instance/connect"):
            return {"base64": "data:image/png;base64,AA"}
        if method == "DELETE":
            g.deleted.append(path)
        return {}
    monkeypatch.setattr(whatsapp, "_call", call)
    numbers.every()        # the server's number is the first of them
    return g


def number(name, **kw):
    return PlatformNumber.objects.create(label=name, instance_name=name, **{"state": "open", **kw})


def send():
    return whatsapp.send_platform_text("96599912345", "code", kind="staff_mfa")


@pytest.fixture
def staff(db):
    return client_for(User.objects.create_user("ops@qassa.test", "Ops-Pass-2026!!", is_platform_staff=True))


def test_the_servers_number_works_alone_as_before(gate, settings):
    assert whatsapp.platform_available() and send() == "evolution" and gate.sent == ["first"]
    settings.QASSA = {**settings.QASSA, "PLATFORM_WA_INSTANCE": ""}
    PlatformNumber.objects.all().delete()
    assert not whatsapp.platform_available()
    with pytest.raises(whatsapp.ChannelUnavailable):
        send()


def test_each_number_takes_its_turn(gate):
    number("b"), number("c")
    number("paused", is_active=False), number("chat", purpose="chat"), number("fresh", state="new")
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


def test_who_may_manage_them(gate, company_a):
    n = number("b")
    owner = client_for(User.objects.get(memberships__tenant=company_a[0], memberships__role__key="owner"))
    for c, codes in ((APIClient(), (401, 403)), (owner, (403,))):
        for r in (c.get(URL), c.post(URL, {"label": "x", "purpose": "codes"}, format="json"), c.get(f"{URL}/{n.id}"),
                  c.patch(f"{URL}/{n.id}", {"is_active": False}, format="json"), c.delete(f"{URL}/{n.id}"), c.post(f"{URL}/{n.id}/link")):
            assert r.status_code in codes
    n.refresh_from_db()
    assert n.is_active and PlatformNumber.objects.filter(label="x").count() == 0


def test_adding_and_linking_a_number(gate, staff):
    r = staff.post(URL, {"label": "رقم ٢", "purpose": "codes", "per_day": 50, "instance_name": "first", "state": "open"}, format="json")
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
    assert staff.post(URL, {"label": "x", "purpose": "marketing"}, format="json").status_code == 400
    assert staff.post(URL, {"label": "x", "purpose": "codes", "per_day": 0}, format="json").status_code == 400
    assert AuditLog.objects.filter(action="platform.wa_number_added").exists()


def test_the_last_connected_number_for_codes_stays(gate, staff):
    first = numbers.every()[0]
    b = number("b", state="close")
    code = lambda r: r.json()["error"]["code"]  # noqa: E731
    assert code(staff.patch(f"{URL}/{first.id}", {"is_active": False}, format="json")) == "wa_number_last"
    PlatformNumber.objects.filter(pk=b.pk).update(state="open")
    assert staff.patch(f"{URL}/{first.id}", {"is_active": False}, format="json").status_code == 200
    assert code(staff.delete(f"{URL}/{b.id}")) == "wa_number_last"
    assert code(staff.delete(f"{URL}/{first.id}")) == "wa_number_first"
    assert staff.patch(f"{URL}/{first.id}", {"is_active": True, "label": "أ"}, format="json").json()["label"] == "أ"
    assert staff.delete(f"{URL}/{b.id}").status_code == 204
    assert gate.deleted == ["/instance/logout/b", "/instance/delete/b"] and not PlatformNumber.objects.filter(pk=b.pk).exists()


def test_the_visitors_number_is_one_and_stays_while_in_use(gate, staff):
    r = staff.post(URL, {"label": "الموقع", "purpose": "chat"}, format="json")
    n = r.json()["id"]
    code = lambda r: r.json()["error"]["code"]  # noqa: E731
    assert code(staff.post(URL, {"label": "ثاني", "purpose": "chat"}, format="json")) == "wa_number_one_chat"
    assert code(staff.patch(f"{URL}/{n}", {"is_active": False}, format="json")) == "wa_number_chat_switch"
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
