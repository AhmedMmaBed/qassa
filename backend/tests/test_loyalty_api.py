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
                  {"full_name": "نورة", "phone": "55559999", "accept_terms": True, "marketing_opt_in": True}, format="json")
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
