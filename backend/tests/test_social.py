"""Social media marketing: off by default, one company never reaches another's key, a lost answer never publishes twice, and the
service can hold only one server worker."""
import base64
import io
import socket
import threading
import time
from types import SimpleNamespace

import pytest
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from apps.audit.models import AuditLog
from apps.core.secrets import decrypt
from apps.features.services import manage
from apps.identity.models import User
from apps.social.models import SocialAccount
from apps.social.services import client
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Membership, Role
from tests.conftest import add_member, client_for, make_company

pytestmark = pytest.mark.django_db
URL = "/api/v1/social"
LIMITS = {"accounts": 3, "posts": 60, "ai": 100}


class Service:
    def __init__(self):
        self.calls, self.answers = [], {}

    def __call__(self, key, body, timeout):
        assert cache.get(client.SLOT), "called outside the slot"
        self.calls.append((key, body))
        op = body["op"]
        if op in self.answers:
            return self.answers[op]
        ok = {"company.create": {"company_key": f"key-{body.get('ref')}"}, "company.set": {"ref": body.get("ref")}, "status": {"limits": LIMITS, "used": {"posts": 1, "ai": 2}, "platforms": ["instagram"]},
              "accounts.list": {"accounts": [{"id": "a1", "platform": "instagram", "name": "Shop", "username": "shop", "needs_reconnect": False, "extra": "x"}]},
              "posts.list": {"posts": []}, "accounts.connect": {"url": "https://connect.example/x"}, "ai.write": {"text": "نص"}, "media.upload": {"id": 7, "url": "https://m.example/7.png"},
              "posts.create": {"post": {"id": "p1", "status": "published"}}}
        return 200, {"ok": True, "data": ok.get(op, {"ok": True})}

    def ops(self):
        return [b["op"] for _, b in self.calls]


@pytest.fixture
def service(settings, monkeypatch):
    settings.QASSA = {**settings.QASSA, "SOCIAL_API_URL": "https://service.example/api", "SOCIAL_PARTNER_KEY": "partner-key"}
    s = Service()
    monkeypatch.setattr(client, "_http", s)
    return s


def owner(company, email, on=True):
    t = company[0]
    user = User.objects.get(email=email)
    if on:
        manage.grant(t, "social_marketing", source="addon", actor=user)
    return client_for(user, t)


@pytest.fixture(autouse=True)
def fresh():
    cache.clear()


@pytest.fixture
def a(company_a, service):
    c = owner(company_a, "owner@mykids.test")
    assert c.post(f"{URL}/start").status_code == 200
    service.calls.clear()
    return c


def code(r):
    return r.json()["error"]["code"]


def test_off_until_granted(company_a, service):
    c = owner(company_a, "owner@mykids.test", on=False)
    for r in (c.get(URL), c.post(f"{URL}/start"), c.post(f"{URL}/posts", {}, format="json")):
        assert (r.status_code, code(r)) == (403, "feature_disabled")
    assert not service.calls


def test_says_when_the_platform_has_not_set_it_up(company_a):
    c = owner(company_a, "owner@mykids.test")
    assert c.get(URL).json() == {"state": "unavailable"}
    assert code(c.post(f"{URL}/start")) == "social_not_configured"


def test_start_keeps_only_an_encrypted_key_and_sends_nothing_about_customers(company_a, service):
    c = owner(company_a, "owner@mykids.test")
    assert c.get(URL).json() == {"state": "new"}
    assert code(c.post(f"{URL}/write", {"idea": "x"}, format="json")) == "social_not_started"
    assert c.post(f"{URL}/start").status_code == 200
    t = company_a[0]
    key, body = service.calls[0]
    assert key == "partner-key" and set(body) == {"op", "ref", "name", "timezone", "max_accounts", "max_posts", "max_ai"} and body["ref"] == f"t{t.id}"
    acc = SocialAccount.unscoped.get(tenant=t)
    assert "key-" not in acc.key_enc and decrypt(acc.key_enc) == f"key-t{t.id}"
    r = c.get(URL)
    assert r.json()["state"] == "on" and "extra" not in r.json()["accounts"][0] and "key-" not in r.content.decode()
    assert c.post(f"{URL}/start").status_code == 200 and SocialAccount.unscoped.count() == 1      # again: the key is renewed


def test_each_company_uses_its_own_key(a, company_a, company_b, service):
    b = owner(company_b, "owner@gentle.test")
    assert b.get(URL).json() == {"state": "new"}
    b.post(f"{URL}/start")
    service.calls.clear()
    a.get(URL), b.get(URL)
    assert {k for k, _ in service.calls} == {f"key-t{company_a[0].id}", f"key-t{company_b[0].id}"}


def test_who_may_do_what(a, company_a):
    cashier = client_for(add_member(company_a[0], "cash@mykids.test", "cashier", company_a[2]["HAW"]), company_a[0])
    assert cashier.get(URL).status_code == 403
    assert cashier.post(f"{URL}/posts", {"text": "x", "account_ids": ["a1"]}, format="json", HTTP_IDEMPOTENCY_KEY="k").status_code == 403
    assert client_for(User.objects.get(email="owner@mykids.test")).get(URL).status_code == 403       # no company named


def test_connect_and_disconnect(a, company_a, service):
    assert a.post(f"{URL}/accounts", {"platform": "instagram"}, format="json").json() == {"url": "https://connect.example/x"}
    assert "/social?once=" in service.calls[-1][1]["return_url"]
    assert a.delete(f"{URL}/accounts/a1").status_code == 204 and service.calls[-1][1] == {"op": "accounts.disconnect", "account_id": "a1"}
    service.answers["accounts.connect"] = (200, {"ok": True, "data": {"url": "javascript:alert(1)"}})
    assert code(a.post(f"{URL}/accounts", {"platform": "instagram"}, format="json")) == "social_unavailable"
    service.answers["accounts.connect"] = (422, {"ok": False, "error": {"code": "accounts_limit"}})
    assert code(a.post(f"{URL}/accounts", {"platform": "instagram"}, format="json")) == "social_accounts_limit"
    assert AuditLog.objects.filter(tenant_id=company_a[0].id, action__startswith="social.").count() == 3


def test_publish_now_and_later(a, service):
    post = {"text": "عرض", "account_ids": ["a1"], "media_ids": [7]}
    assert code(a.post(f"{URL}/posts", post, format="json")) == "idempotency_key_required"
    assert a.post(f"{URL}/posts", post, format="json", HTTP_IDEMPOTENCY_KEY="k1").status_code == 201
    assert service.calls[-1][1] == {"op": "posts.create", "request_id": "k1", "text": "عرض", "account_ids": ["a1"], "media_ids": [7], "when": "now"}
    a.post(f"{URL}/posts", {**post, "at": "2027-01-01T18:00:00+03:00"}, format="json", HTTP_IDEMPOTENCY_KEY="k2")
    assert service.calls[-1][1]["time"] == "2027-01-01T15:00:00Z"
    assert a.delete(f"{URL}/posts/p1").status_code == 204


@pytest.mark.parametrize("answer", [(0, {}), (200, {}), (302, {}), (200, {"ok": True, "data": {}}), (200, {"ok": True, "data": {"post": {}}}), (500, {}), (502, {}), (409, {"ok": False, "error": {"code": "unconfirmed"}})])
def test_a_lost_answer_is_said_and_keeps_the_same_key(a, service, answer):
    service.answers["posts.create"] = answer
    r = a.post(f"{URL}/posts", {"text": "x", "account_ids": ["a1"]}, format="json", HTTP_IDEMPOTENCY_KEY="k1")
    assert (r.status_code, code(r)) == (503, "social_unconfirmed")     # 5xx: the web app sends the same key again


def test_a_refused_post_says_why(a, service):
    service.answers["posts.create"] = (422, {"ok": False, "error": {"code": "post_rejected", "message": "caption too long"}})
    r = a.post(f"{URL}/posts", {"text": "x", "account_ids": ["a1"]}, format="json", HTTP_IDEMPOTENCY_KEY="k1")
    assert (r.status_code, code(r), r.json()["error"]["details"]) == (422, "social_post_rejected", {"note": "caption too long"})


@pytest.mark.parametrize("answer", [(0, {}), (401, {"error": {"code": "unauthorized"}}), (500, []), (200, {"ok": True, "data": None}), (403, {"error": "x"})])
def test_service_down(a, service, answer):
    service.answers["status"] = answer
    assert (a.get(URL).status_code, code(a.get(URL))) == (424, "social_unavailable")
    assert cache.get(client.SLOT) is None          # given back after a failure


def test_only_one_call_at_a_time(a, service):
    cache.add(client.SLOT, "someone", 55)
    r = a.get(URL)
    assert (r.status_code, code(r)) == (424, "social_busy") and not service.calls
    assert cache.get(client.SLOT) == "someone"


def picture(mode="RGB", color="red", **save):
    out = io.BytesIO()
    Image.new(mode, (3000, 1000), color).save(out, **save)
    return out.getvalue()


def test_pictures(a, service, monkeypatch):
    up = lambda b: a.post(f"{URL}/media", {"file": SimpleUploadedFile("a.png", b, "image/png")}, format="multipart")   # noqa: E731
    exif = Image.Exif()
    exif[0x010F] = "SecretPhone"                       # the phone's maker; the place travels in the same block
    original = picture(format="JPEG", exif=exif)
    assert b"SecretPhone" in original
    assert up(original).json() == {"id": 7, "url": "https://m.example/7.png"}
    sent = base64.b64decode(service.calls[-1][1]["data"])
    assert b"SecretPhone" not in sent and Image.open(io.BytesIO(sent)).size == (2048, 683)
    up(picture("RGBA", (0, 0, 0, 0), format="PNG"))
    assert Image.open(io.BytesIO(base64.b64decode(service.calls[-1][1]["data"]))).getpixel((5, 5)) == (255, 255, 255)
    n = len(service.calls)
    assert code(up(b"not a picture")) == "image_invalid" and len(service.calls) == n
    monkeypatch.setattr("apps.social.api.views.IMAGE_BYTES", 2)
    assert code(up(b"big")) == "social_bad_image"
    assert code(a.post(f"{URL}/media", {"x": io.BytesIO(b"1")}, format="multipart")) == "social_bad_image"


def test_write(a, service):
    assert a.post(f"{URL}/write", {"idea": "خصم"}, format="json").json() == {"text": "نص"}
    assert service.calls[-1][1] == {"op": "ai.write", "business": "My Kids", "idea": "خصم", "language": "ar", "tone": "friendly"}


def test_training_never_publishes(db, service):
    c = owner(make_company("New Shop", "owner@new.test", training=True), "owner@new.test")
    assert c.post(f"{URL}/start").status_code == 200
    service.calls.clear()
    for r in (c.post(f"{URL}/posts", {"text": "x", "account_ids": ["a1"]}, format="json", HTTP_IDEMPOTENCY_KEY="k1"), c.post(f"{URL}/accounts", {"platform": "instagram"}, format="json"),
              c.delete(f"{URL}/accounts/a1"), c.delete(f"{URL}/posts/p1"),
              c.post(f"{URL}/media", {"file": SimpleUploadedFile("a.png", picture(format="PNG"), "image/png")}, format="multipart")):
        assert code(r) == "training_no_social"
    assert not service.calls and c.get(URL).status_code == 200


def test_one_company_cannot_keep_the_service_from_the_others(a, company_b, service):
    write = lambda c: c.post(f"{URL}/write", {"idea": "x"}, format="json").status_code   # noqa: E731
    assert [write(a) for _ in range(6)].count(429) >= 2
    b = owner(company_b, "owner@gentle.test")
    assert b.post(f"{URL}/start").status_code == 200 and write(b) == 200


# ---------- the real connection, against a small server ----------
@pytest.fixture
def server(settings):
    """Answers every connection with `answer`, a list of pieces sent `pause` seconds apart, and keeps what it received."""
    srv = socket.create_server(("127.0.0.1", 0))
    s = SimpleNamespace(got=[], answer=[], pause=0, url=f"http://127.0.0.1:{srv.getsockname()[1]}/index.php?p=api")

    def one(c):
        with c:
            s.got.append(c.recv(65536))
            try:
                for piece in s.answer:
                    c.sendall(piece)
                    time.sleep(s.pause)
            except OSError:
                pass

    def serve():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            threading.Thread(target=one, args=(c,), daemon=True).start()
    threading.Thread(target=serve, daemon=True).start()
    settings.QASSA = {**settings.QASSA, "SOCIAL_API_URL": s.url, "SOCIAL_PARTNER_KEY": "partner-key"}
    yield s
    srv.close()


def test_connection(server):
    server.answer = [b'HTTP/1.1 200 OK\r\nContent-Length: 11\r\n\r\n{"ok":true}']
    assert client._http("k1", {"op": "x"}, 5) == (200, {"ok": True})
    assert server.got[0].startswith(b"POST /index.php?p=api HTTP/1.1") and b"Authorization: Bearer k1" in server.got[0]


def test_a_redirect_is_never_followed(server):
    server.answer = [f"HTTP/1.1 302 Found\r\nLocation: {server.url}&second=1\r\nContent-Length: 0\r\n\r\n".encode()]
    assert client._http("k1", {"op": "x"}, 5) == (302, {})
    assert len(server.got) == 1
    with pytest.raises(client.Unconfirmed):
        client._call("k1", "posts.create", 5)


@pytest.mark.parametrize("head", [b"", b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n"])
def test_a_slow_answer_ends_in_time(server, head):
    server.answer, server.pause = [head or b"H", *[b"x"] * 50], 0.1       # a byte now and then would keep an ordinary time limit waiting
    began = time.monotonic()
    assert client._http("k1", {"op": "x"}, 1) == (0, {})
    assert time.monotonic() - began < 2


def test_a_huge_answer_is_refused(server, monkeypatch):
    monkeypatch.setattr(client, "ANSWER_BYTES", 10)
    server.answer = [b"HTTP/1.1 200 OK\r\nContent-Length: 11\r\n\r\n" + b'{"ok":true}']
    assert client._http("k1", {"op": "x"}, 5) == (0, {})


@pytest.mark.parametrize("url,env,ready", [("https://x.example/a", "production", True), ("http://x.example/a", "production", False), ("http://x.example/a", "staging", False), ("ftp://x.example", "test", False), ("", "test", False)])
def test_the_key_only_travels_over_https(settings, url, env, ready):
    settings.ENVIRONMENT = env
    settings.QASSA = {**settings.QASSA, "SOCIAL_API_URL": url, "SOCIAL_PARTNER_KEY": "k"}
    assert client.configured() is ready


# ---------- a new account is confirmed by the browser that approved it ----------
def asks(c, service, platform="instagram"):
    """Asks to connect and gives the one-time value that only comes back with the browser."""
    r = c.post(f"{URL}/accounts", {"platform": platform}, format="json")
    once = service.calls[-1][1]["return_url"].split("once=")[1]
    assert once not in r.content.decode() and len(once) == 32
    return once


def confirm(c, once, account="a2"):
    return c.post(f"{URL}/accounts/confirm", {"account_id": account, "once": once}, format="json")


@pytest.fixture
def ready(service):
    service.answers["accounts.confirm"] = (200, {"ok": True, "data": {"account": {"id": "a2", "platform": "instagram", "name": "S", "username": "s", "needs_reconnect": False}}})


def test_a_new_account_is_confirmed_in_the_session_that_asked(a, company_a, service, ready):
    assert code(confirm(a, "x")) == "social_connect_again" and not service.calls         # nobody asked here
    once = asks(a, service)
    n = len(service.calls)
    other = client_for(User.objects.get(email="owner@mykids.test"), company_a[0])          # same person, another session
    cashier = client_for(add_member(company_a[0], "cash@mykids.test", "cashier", company_a[2]["HAW"]), company_a[0])
    assert code(confirm(other, once)) == "social_connect_again" and confirm(cashier, once).status_code == 403
    assert code(confirm(a, "wrong")) == code(confirm(a, "غلط")) == "social_connect_again"
    assert confirm(a, once, "a/../b").status_code == 400 and len(service.calls) == n
    assert confirm(a, once).json()["id"] == "a2" and service.calls[-1][1] == {"op": "accounts.confirm", "account_id": "a2", "platform": "instagram"}
    assert code(confirm(a, once)) == "social_connect_again"                                # once


def test_only_the_last_link_counts_and_only_for_a_while(a, service, ready, monkeypatch):
    first, second = asks(a, service), asks(a, service, "facebook")
    assert code(confirm(a, first)) == "social_connect_again"
    now = time.time()
    monkeypatch.setattr("apps.social.api.views.time.time", lambda: now + 3 * 3600 + 5)
    assert code(confirm(a, second)) == "social_connect_again"


def test_an_unknown_account_or_a_failure_can_be_tried_again(a, service, ready):
    once, good = asks(a, service), service.answers["accounts.confirm"]
    service.answers["accounts.confirm"] = (404, {"ok": False, "error": {"code": "account_unknown"}})
    assert code(confirm(a, once, "someone-elses")) == "social_account_unknown"
    service.answers["accounts.confirm"] = (0, {})
    assert code(confirm(a, once)) == "social_unavailable"
    service.answers["accounts.confirm"] = good
    assert confirm(a, once).status_code == 200


def test_the_asking_company_must_be_the_confirming_one(a, company_b, service, ready):
    user = User.objects.get(email="owner@mykids.test")
    with tenant_context(company_b[0].id):
        Membership.objects.create(user=user, tenant=company_b[0], role=Role.objects.get(key="owner"), all_branches=True)
    manage.grant(company_b[0], "social_marketing", source="addon", actor=user)
    once = asks(a, service)
    a.credentials(HTTP_X_TENANT=str(company_b[0].id))
    assert code(confirm(a, once)) == "social_connect_again"


def test_starting_again_does_not_undo_a_stop(a, company_a, service):
    service.answers["company.create"] = (200, {"ok": True, "data": {"company_key": "k2", "active": False}})
    assert a.post(f"{URL}/start").status_code == 200
    assert code(a.get(URL)) == "social_stopped"
    assert client.sync_access()["resumed"] == 1 and a.get(URL).status_code == 200


# ---------- subscription stopped ----------
def test_stopping_cancels_and_coming_back_resumes(a, company_a, service):
    t = company_a[0]
    assert client.sync_access() == {"stopped": 0, "resumed": 0} and not service.calls
    service.answers["company.set"] = (200, {"ok": True, "data": {"ref": f"t{t.id}", "cancelled_posts": 2}})
    t.status = "past_due"
    t.save(update_fields=["status"])
    assert client.sync_access()["stopped"] == 0                                        # the grace period keeps everything
    t.status = "read_only"
    t.save(update_fields=["status"])
    assert client.sync_access()["stopped"] == 1 and client.sync_access()["stopped"] == 0
    assert service.calls == [("partner-key", {"op": "company.set", "ref": f"t{t.id}", "active": False})]
    assert code(a.get(URL)) == "social_stopped" and len(service.calls) == 1
    assert AuditLog.objects.get(tenant_id=t.id, action="social.stopped").data["cancelled_posts"] == 2
    t.status = "active"
    t.save(update_fields=["status"])
    assert client.sync_access()["resumed"] == 1 and service.calls[-1][1]["active"] is True and a.get(URL).status_code == 200


def test_stopping_is_tried_again_and_one_failure_does_not_hold_the_others(a, company_a, company_b, service):
    b = owner(company_b, "owner@gentle.test")
    b.post(f"{URL}/start")
    for t in (company_a[0], company_b[0]):
        manage.end_grant(t, "social_marketing", actor=User.objects.get(email="owner@mykids.test"), reason="ended")
    service.calls.clear()
    service.answers["company.set"] = (502, {"ok": False, "error": {"code": "provider_error"}})
    assert client.sync_access()["stopped"] == 0 and len(service.calls) == 2
    service.answers["company.set"] = (200, {"ok": True, "data": {"ref": "x"}})
    assert client.sync_access()["stopped"] == 2
