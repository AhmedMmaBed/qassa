"""Loyalty Phase 2 API: merchant programs/memberships, restricted public enrollment, and the web card."""
import pytest
from rest_framework.test import APIClient

from apps.loyalty.models import LoyaltyMembership, LoyaltySettings
from apps.tenancy.context import tenant_context
from tests.conftest import client_for
from tests.test_phase3_operations import salon  # noqa: F401

pytestmark = pytest.mark.django_db


def _enable(s):
    with tenant_context(s["t"].id):
        LoyaltySettings.objects.update_or_create(defaults={"rewards_enabled": True})


def _owner(s):
    return client_for(s["owner"], s["t"])


def _make_published_program(s):
    _enable(s)
    r = _owner(s).post("/api/v1/loyalty/programs",
                       {"kind": "points", "name_ar": "نقاطي", "slug": "pts", "rules": {"points_per_kd": 10}},
                       format="json")
    assert r.status_code == 201, r.content
    pid = r.json()["id"]
    pub = _owner(s).post(f"/api/v1/loyalty/programs/{pid}/publish")
    assert pub.status_code == 200 and pub.json()["status"] == "published" and pub.json()["rule_version"] == 1
    return pid


def _code(c, slug, phone):
    r = c.post(f"/api/v1/public/loyalty/{slug}/pts/code", {"phone": phone}, format="json")
    assert r.status_code == 200, r.content
    return r.json()["debug_code"]          # test environment only


def test_flag_off_blocks_merchant_api(salon):
    s = salon
    r = _owner(s).get("/api/v1/loyalty/programs")
    assert r.status_code in (400, 422) and r.json()["error"]["code"] == "loyalty_disabled_tenant"


def test_program_create_publish_and_enroll(salon):
    s = salon
    pid = _make_published_program(s)
    # staff enrols a customer by phone (reuses/creates the customer record)
    r = _owner(s).post("/api/v1/loyalty/memberships",
                       {"program_id": pid, "phone": "55551234", "full_name": "سارة"},
                       format="json", HTTP_IDEMPOTENCY_KEY="enroll-1")
    assert r.status_code == 201, r.content
    m = r.json()
    assert m["points_balance"] == 0 and m["token"] and m["number"]
    # listing shows the membership
    lst = _owner(s).get(f"/api/v1/loyalty/memberships?program_id={pid}").json()
    assert len(lst) == 1 and lst[0]["customer"]["phone"] == "96555551234"
    # duplicate enrol returns the same membership (no second row)
    r2 = _owner(s).post("/api/v1/loyalty/memberships", {"program_id": pid, "phone": "55551234"},
                        format="json", HTTP_IDEMPOTENCY_KEY="enroll-2")
    with tenant_context(s["t"].id):
        assert LoyaltyMembership.objects.filter(program_id=pid).count() == 1


def test_public_enrollment_and_web_card(salon, settings):
    s = salon
    settings.PLATFORM_HOSTS = ["qassa.test", "testserver"]
    pid = _make_published_program(s)
    slug = s["t"].slug
    pub = APIClient()
    # restricted preview: merchant/program branding only, no customer data
    prev = pub.get(f"/api/v1/public/loyalty/{slug}/pts")
    assert prev.status_code == 200, prev.content
    assert prev.json()["merchant"] and "customer" not in prev.json()
    # self-enrollment requires accepting terms
    bad = pub.post(f"/api/v1/public/loyalty/{slug}/pts/join",
                   {"full_name": "نورة", "phone": "55559999", "accept_terms": False}, format="json")
    assert bad.status_code == 400
    ok = pub.post(f"/api/v1/public/loyalty/{slug}/pts/join",
                  {"full_name": "نورة", "phone": "55559999", "accept_terms": True, "marketing_opt_in": True,
                   "code": _code(pub, slug, "55559999")}, format="json")
    assert ok.status_code == 201, ok.content
    token = ok.json()["token"]
    # the join response never leaks prior customer data
    assert set(ok.json()) == {"token", "number", "program", "merchant"}
    # web card by opaque token shows card STATE only — no name/phone/email
    card = pub.get(f"/api/v1/public/loyalty/card/{token}").json()
    assert card["points_balance"] == 0 and card["program"] == "نقاطي"
    assert "phone" not in card and "full_name" not in card and "customer" not in card
    # unknown token / unknown program 404
    assert APIClient().get("/api/v1/public/loyalty/card/deadbeef").status_code == 404
    assert APIClient().get(f"/api/v1/public/loyalty/{slug}/nope").status_code == 404


def test_public_join_is_hidden_when_flag_off(salon):
    s = salon
    # create+publish with flag on, then turn the flag off -> public endpoints 404 (no hint)
    pid = _make_published_program(s)
    with tenant_context(s["t"].id):
        LoyaltySettings.objects.update(rewards_enabled=False)
    assert APIClient().get(f"/api/v1/public/loyalty/{s['t'].slug}/pts").status_code == 404


def test_joining_needs_the_code_sent_to_that_phone(salon, settings):
    """Knowing someone's number is not enough to open their card."""
    s = salon
    settings.PLATFORM_HOSTS = ["qassa.test", "testserver"]
    pid = _make_published_program(s)
    mine = _owner(s).post("/api/v1/loyalty/memberships", {"program_id": pid, "phone": "55551234", "full_name": "سارة"},
                          format="json", HTTP_IDEMPOTENCY_KEY="k").json()
    url, pub = f"/api/v1/public/loyalty/{s['t'].slug}/pts/join", APIClient()
    body = {"full_name": "غريب", "phone": "55551234", "accept_terms": True}
    assert pub.post(url, body, format="json").status_code == 400
    assert pub.post(url, {**body, "code": "000000"}, format="json").json()["error"]["code"] == "otp_expired"      # none was sent
    code = _code(pub, s["t"].slug, "55551234")
    wrong = "111111" if code != "111111" else "222222"
    assert pub.post(url, {**body, "code": wrong}, format="json").json()["error"]["code"] == "otp_invalid"
    other = pub.post(url, {**body, "phone": "55557777", "code": code}, format="json")                              # a code for another number
    assert other.json()["error"]["code"] == "otp_expired"
    ok = pub.post(url, {**body, "code": code}, format="json")
    assert ok.status_code == 201 and ok.json()["token"] == mine["token"]                                           # the same card, not a second one
    assert pub.post(url, {**body, "code": code}, format="json").json()["error"]["code"] == "otp_expired"           # used once
    with tenant_context(s["t"].id):
        assert LoyaltyMembership.objects.get(program_id=pid).customer.full_name == "سارة"


def test_owner_switches_rewards_on_and_off(salon):
    s, path = salon, "/api/v1/loyalty/settings"
    assert _owner(s).get(path).json()["rewards_enabled"] is False
    assert client_for(s["cashier"], s["t"]).patch(path, {"rewards_enabled": True}, format="json").status_code == 403
    assert _owner(s).patch(path, {"rewards_enabled": True}, format="json").json()["rewards_enabled"] is True
    assert _owner(s).get("/api/v1/loyalty/programs").json() == []
    assert _owner(s).patch(path, {"rewards_enabled": False}, format="json").status_code == 200
    assert _owner(s).get("/api/v1/loyalty/programs").status_code == 422


def test_a_sale_never_earns_points_twice(salon):
    s, path, programs = salon, "/api/v1/loyalty/settings", "/api/v1/loyalty/programs"
    o = _owner(s)
    assert o.patch(path, {"rewards_enabled": True, "enabled": True}, format="json").status_code == 200

    def new(kind, slug, rules):
        return o.post(programs, {"kind": kind, "name_ar": slug, "slug": slug, "rules": rules}, format="json").json()["id"]
    a, b, st = new("points", "a", {"points_per_kd": 1}), new("points", "b", {"points_per_kd": 1}), new("stamp", "c", {"stamps_target": 6})
    assert o.post(f"{programs}/{st}/publish").status_code == 200                                   # stamps live beside points
    assert o.post(f"{programs}/{a}/publish").json()["error"]["code"] == "loyalty_points_twice"
    assert o.patch(path, {"enabled": False}, format="json").status_code == 200
    assert o.post(f"{programs}/{a}/publish").status_code == 200
    r = o.patch(path, {"enabled": True}, format="json")
    assert r.status_code == 409 and o.get(path).json()["enabled"] is False
    assert o.post(f"{programs}/{b}/publish").json()["error"]["code"] == "loyalty_one_points_program"
    assert o.patch(f"{programs}/{a}", {"is_active": False}, format="json").status_code == 200
    assert o.post(f"{programs}/{b}/publish").status_code == 200
    assert o.patch(f"{programs}/{a}", {"is_active": True}, format="json").status_code == 409
    assert [p["is_active"] for p in o.get(programs).json() if p["id"] == a] == [False]


def test_program_rules_link_and_member_search(salon):
    s, o = salon, _owner(salon)
    pid = _make_published_program(s)
    for rules in ({"stamps_target": 0}, {"points_per_kd": "9"}, {"points_per_kd": True}, {"reward": "x" * 121}, []):
        assert o.patch(f"/api/v1/loyalty/programs/{pid}", {"rules": rules}, format="json").status_code == 400
    assert o.patch(f"/api/v1/loyalty/programs/{pid}", {"kind": "stamp"}, format="json").status_code == 400
    for i, (ph, name) in enumerate((("55551234", "سارة"), ("55555678", "نورة"))):
        o.post("/api/v1/loyalty/memberships", {"program_id": pid, "phone": ph, "full_name": name}, format="json", HTTP_IDEMPOTENCY_KEY=f"m{i}")
    p = o.get("/api/v1/loyalty/programs").json()[0]
    assert p["members"] == 2 and p["join_path"] == f"/loyalty/join/{s['t'].slug}/pts"
    find = lambda q: [m["customer"]["name"] for m in o.get("/api/v1/loyalty/memberships", {"program_id": pid, "q": q}).json()]  # noqa: E731
    assert find("سارة") == ["سارة"] and find("5678") == ["نورة"] and find("") == ["نورة", "سارة"]
    assert o.get("/api/v1/loyalty/memberships").status_code == 400
