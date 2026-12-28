"""Social media marketing: off by default, one company never reaches another's key, a lost answer never publishes twice, and the
service can hold only one server worker."""
import base64
import io

import pytest
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.audit.models import AuditLog
from apps.core.secrets import decrypt
from apps.features.services import manage
from apps.identity.models import User
from apps.social.models import SocialAccount
from apps.social.services import client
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
        ok = {"company.create": {"company_key": f"key-{body.get('ref')}"}, "status": {"limits": LIMITS, "used": {"posts": 1, "ai": 2}, "platforms": ["instagram"]},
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
    assert service.calls[-1][1]["return_url"].endswith("/social")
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


@pytest.mark.parametrize("answer", [(0, {}), (200, {}), (500, {}), (502, {}), (409, {"ok": False, "error": {"code": "unconfirmed"}})])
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


def test_pictures(a, service, monkeypatch):
    up = lambda b: a.post(f"{URL}/media", {"file": SimpleUploadedFile("a.png", b, "image/png")}, format="multipart")   # noqa: E731
    assert up(b"png").json() == {"id": 7, "url": "https://m.example/7.png"}
    assert base64.b64decode(service.calls[-1][1]["data"]) == b"png"
    monkeypatch.setattr("apps.social.api.views.IMAGE_BYTES", 2)
    assert code(up(b"png")) == "social_bad_image"
    assert code(a.post(f"{URL}/media", {"x": io.BytesIO(b"1")}, format="multipart")) == "social_bad_image"


def test_write(a, service):
    assert a.post(f"{URL}/write", {"idea": "خصم"}, format="json").json() == {"text": "نص"}
    assert service.calls[-1][1] == {"op": "ai.write", "business": "My Kids", "idea": "خصم", "language": "ar", "tone": "friendly"}


def test_training_never_publishes(db, service):
    c = owner(make_company("New Shop", "owner@new.test", training=True), "owner@new.test")
    assert c.post(f"{URL}/start").status_code == 200
    service.calls.clear()
    r = c.post(f"{URL}/posts", {"text": "x", "account_ids": ["a1"]}, format="json", HTTP_IDEMPOTENCY_KEY="k1")
    assert code(r) == "training_no_social" == code(c.post(f"{URL}/accounts", {"platform": "instagram"}, format="json"))
    assert not service.calls and c.get(URL).status_code == 200
