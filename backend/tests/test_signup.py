"""Owners opening a company on the site: what a visitor may and may not do, the limits, and what a company cannot do before it is approved."""
import io
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient, APIRequestFactory

from apps.audit.models import AuditLog
from apps.core.dates import business_date
from apps.core.models import OutboxEvent
from apps.core.services.infra import process_outbox
from apps.core.visitor import VisitorRateThrottle, visitor_ip
from apps.features.models import TenantFeature
from apps.features.services.resolve import resolve
from apps.identity.models import User
from apps.notifications import whatsapp
from apps.platform.models import Lead, Plan, PlatformInvoice, PlatformSettings, SignUp, SignUpCode, Subscription, TenantDomain
from apps.platform.services import billing, coolify, shop_plans, signup
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Membership, Tenant
from tests.conftest import client_for, ensure_catalogue, ensure_plans, make_company

API = "/api/v1/public/signup"
PLAN = "shop-pro"          # the recommended one of its kind
PW = "Falcon-Souq-2026!"
FORM = {"full_name": "سارة أحمد", "business_name": "بيت القهوة", "phone": "55512345", "activity": "gifts", "language": "ar", "accept_terms": True}


@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(whatsapp, "send_platform_text", lambda phone, text, *, kind: out.append((phone, text, kind)))
    return out


def _open(**kw):
    ensure_plans()
    ensure_catalogue()
    shop_plans.add(show=True)
    PlatformSettings.get()
    PlatformSettings.objects.update(**{"signup_open": True, "trial_days": 30, "sales_whatsapp": "96550000001", **kw})


@pytest.fixture
def site(db, sent, monkeypatch):
    _open()
    monkeypatch.setattr(coolify, "request_sync", lambda: sent.append(("coolify", "", "")))
    monkeypatch.setattr(VisitorRateThrottle, "allow_request", lambda *a: True)     # the limits of the service itself are tested here
    return sent


def post(step, body, **kw):
    return APIClient().post(f"{API}/{step}", body, format="json", **kw)


def begin(**kw):
    r = post("start", FORM | kw)
    assert r.status_code == 201, r.content
    return r.json()


def proven(**kw):
    s = begin(**kw)
    assert post("verify", {"token": s["token"], "code": s["debug_code"]}).json() == {"proven": True, "has_account": False}
    return s["token"]


def opened(**kw):
    r = post("finish", {"token": proven(**kw), "password": PW})
    assert r.status_code == 200, r.content
    return SignUp.objects.latest("id").tenant


def err(r):
    return r.json()["error"]["code"]


def owner(t):
    return Membership.objects.get(tenant=t, role__key="owner").user


# ---------- the way through ----------
def test_a_visitor_opens_a_company_and_signs_in_with_the_phone(site):
    info = APIClient().get(API).json()
    assert info["open"] and info["trial_days"] == 30 and "gifts" in [a["code"] for a in info["activities"]]
    t = opened(email="sara@example.com", wanted_name="Coffee-House")
    sub = t.subscription
    assert (t.name, t.status, t.training, t.in_review) == ("بيت القهوة", "trial", True, True)
    assert sub.plan.code == PLAN and sub.trial_closes and (sub.current_period_end - sub.started_on).days == 30
    assert "coffee" not in t.slug and not TenantDomain.objects.filter(is_active=True).exists()
    assert ("coolify", "", "") not in site
    c = APIClient()
    r = c.post("/api/v1/auth/login", {"email": "5551 2345", "password": PW}, format="json")
    assert r.status_code == 200, r.content
    me = r.json()
    assert me["email"] == "" and me["full_name"] == "سارة أحمد"
    m = me["memberships"][0]
    assert m["role"] == "owner" and m["in_review"] is True and m["trial_ends"] == sub.current_period_end.isoformat()
    c.credentials(HTTP_X_TENANT=str(t.id))
    assert c.post("/api/v1/customers", {"full_name": "عميل", "phone": "55551111"}, format="json").status_code == 201
    lead = Lead.objects.get()
    assert lead.tenant == t and lead.email == "sara@example.com" and "coffee-house" in lead.message
    process_outbox()
    assert [p for p, _, k in site if k == "lead"] == ["96550000001"]


def test_the_typed_email_signs_nobody_in_and_touches_no_account(site, company_a):
    before = User.objects.get(email="owner@mykids.test").password
    t = opened(email="owner@mykids.test")
    victim = User.objects.get(email="owner@mykids.test")
    assert owner(t) != victim and victim.password == before and victim.memberships.count() == 1
    assert APIClient().post("/api/v1/auth/login", {"email": "owner@mykids.test", "password": PW}, format="json").status_code != 200


def test_what_the_form_does_not_offer_is_ignored(site):
    t = opened(plan_code="chains", trial_days=900, training=False, in_review=False, role="platform", is_platform_staff=True, tenant_id=1, features=["social_marketing"],
               subdomain="bank", slug="bank", monthly_price="0")
    u = owner(t)
    assert t.training and t.in_review and t.subscription.plan.code == PLAN and (t.subscription.current_period_end - t.subscription.started_on).days == 30
    assert not (u.is_platform_staff or u.is_staff or u.is_superuser) and t.slug.startswith("new-")
    with tenant_context(t.id):
        assert Branch.objects.count() == 1


def test_salon_owners_get_a_salon_plan(site):
    assert opened(activity="mens_salon").subscription.plan.business == "salon"


def _usable(t):
    with tenant_context(t.id):
        return resolve(t.id).usable


def test_the_first_branch_and_the_tools_left_out(site):
    offered = {a["code"]: a["tools"] for a in APIClient().get(API).json()["activities"]}
    assert {"loyalty", "offers", "installments", "variants"} <= set(offered["gifts"]) and "booking" not in offered["gifts"]
    assert "booking" in offered["mens_salon"] and not {"variants", "stores"} & set(offered["mens_salon"])
    t = opened(branch_name=" السالمية ", tools_off=["offers", "variants", "booking"])      # a shop has no booking to leave out
    with tenant_context(t.id):
        assert Branch.objects.get().name_ar == "السالمية"
    on = _usable(t)
    assert not {"coupons", "promotions", "gift_cards", "variants"} & on and {"loyalty", "retail_pos", "barcode", "accounting"} <= on
    assert not TenantFeature.objects.filter(tenant=t, feature__code="appointments").exists()
    c = client_for(owner(t), t)
    r = c.patch("/api/v1/features/settings", {"feature": "variants", "enabled": True}, format="json")      # the owner changes their mind
    assert r.status_code == 200 and "variants" in _usable(t)


def test_leaving_nothing_out_opens_the_same_company_as_before(site):
    t = opened()
    assert not TenantFeature.objects.filter(tenant=t).exists()
    with tenant_context(t.id):
        assert Branch.objects.get().name_en == "Main branch"


def test_tools_can_only_be_left_out(site):
    assert not any(f.startswith(("social", "fifo", "accounting_pol")) for codes in signup.TOOLS.values() for f in codes)
    for bad in (["social_marketing"], ["accounting"], "offers", ["offers"] * 50):
        r = post("start", FORM | {"tools_off": bad})
        assert r.status_code == 400 and err(r) == "invalid"
    assert not SignUp.objects.exists() and not site


def test_a_bad_name_says_which(site):
    for field in ("full_name", "business_name", "branch_name"):
        r = post("start", FORM | {field: "ادخل https://x.test"})
        assert err(r) == "name_invalid" and r.json()["error"]["details"]["field"] == field


@pytest.mark.parametrize("change,code", [
    ({"phone": "+20 100 123 4567"}, "signup_kuwait_only"), ({"phone": "22512345"}, "signup_kuwait_only"), ({"phone": "123"}, "phone_invalid"),
    ({"business_name": "ادخل https://x.test"}, "name_invalid"), ({"business_name": "win at bit.ly/abc"}, "name_invalid"), ({"full_name": "<b>x</b>"}, "name_invalid"),
    ({"full_name": "."}, "invalid"), ({"business_name": "x" * 121}, "invalid"), ({"activity": "nothing"}, "activity_unknown"),
    ({"accept_terms": False}, "invalid"), ({"wanted_name": "a b"}, "subdomain_invalid")])
def test_refused_forms_save_and_send_nothing(site, change, code):
    if change.get("full_name") == ".":
        code = "name_invalid"
    r = post("start", FORM | change)
    assert r.status_code in (400, 422) and err(r) == code
    assert not SignUp.objects.exists() and not site


def test_a_regulated_trade_is_not_offered(site):
    from apps.features.models import Activity
    Activity.objects.filter(code="gifts").update(regulated=True)
    assert "gifts" not in [a["code"] for a in APIClient().get(API).json()["activities"]]
    assert err(post("start", FORM)) == "activity_unknown"


def test_only_trades_with_a_plan_are_offered(site):
    codes = lambda: [a["code"] for a in APIClient().get(API).json()["activities"]]
    assert {"gifts", "mens_salon"} <= set(codes())
    Plan.objects.filter(business="shop").update(is_active=False)
    assert "gifts" not in codes() and "mens_salon" in codes()
    assert err(post("start", FORM)) == "activity_unknown"


def test_names_become_one_plain_line(site):
    begin(business_name="محل\nKUW1:\u202e  د.أحمد")
    assert SignUp.objects.get().business_name == "محل KUW1: د.أحمد"


def test_programs_that_fill_the_hidden_field_get_the_same_shape_and_nothing_happens(site):
    real = begin()
    r = post("start", FORM | {"phone": "55512346", "website": "x"})
    assert r.status_code == 201 and set(r.json()) == set(real) - {"debug_code"} and SignUp.objects.count() == 1


# ---------- closed, full, on the wrong address ----------
def test_nothing_works_while_the_switch_is_off(site):
    token = proven()
    s = begin(phone="55512399")
    PlatformSettings.objects.update(signup_open=False)
    assert APIClient().get(API).json() == {"open": False, "trial_days": 30, "check": "", "activities": []}
    assert err(post("start", FORM | {"phone": "55512377"})) == err(post("resend", {"token": s["token"]})) == err(post("finish", {"token": token, "password": PW})) == "signup_closed"
    assert not Tenant.objects.exists()


def test_the_switch_is_off_until_somebody_opens_it(db):
    assert PlatformSettings.get().signup_open is False
    assert APIClient().get(API).json()["open"] is False


def test_only_a_number_of_companies_a_day(site):
    PlatformSettings.objects.update(signup_daily_limit=1)
    late = proven(phone="55512399")
    opened()
    assert err(post("finish", {"token": late, "password": PW})) == "signup_full"
    r = post("start", FORM | {"phone": "55512388"})
    assert r.status_code == 429 and err(r) == "signup_full" and Tenant.objects.count() == 1


def test_not_served_on_a_companys_own_address(site, company_a, settings):
    settings.PLATFORM_HOSTS = ["admin.test"]
    host = TenantDomain.objects.get(tenant=company_a[0]).host
    assert APIClient().get(API, HTTP_HOST=host).status_code == 404
    assert post("start", FORM, HTTP_HOST=host).status_code == 404
    assert APIClient().get(API, HTTP_HOST="admin.test").status_code == 200


# ---------- known and new people ----------
def test_a_known_phone_gets_the_same_answer_until_it_is_proven(site, company_a):
    User.objects.filter(email="owner@mykids.test").update(phone="96555512345")
    known, new = post("start", FORM), post("start", FORM | {"phone": "55599999"})
    assert known.status_code == new.status_code == 201 and set(known.json()) == set(new.json())
    k = known.json()
    wrong = "000000" if k["debug_code"] != "000000" else "111111"
    bad = post("verify", {"token": k["token"], "code": wrong}).json()
    assert bad["error"]["code"] == "otp_invalid" and bad["error"]["details"] == {"left": 4}
    assert err(post("finish", {"token": k["token"], "password": PW})) == "signup_code_first"        # says nothing about the account
    assert post("verify", {"token": k["token"], "code": k["debug_code"]}).json()["has_account"] is True
    assert err(post("finish", {"token": k["token"], "password": PW})) == "signup_has_account"
    assert Tenant.objects.count() == 1


def test_the_start_asks_the_database_the_same_for_a_known_and_a_new_phone(site, company_a):
    from django.test.utils import CaptureQueriesContext
    User.objects.filter(email="owner@mykids.test").update(phone="96555512345")
    begin(phone="55511111")
    with CaptureQueriesContext(connection) as known:
        begin()
    with CaptureQueriesContext(connection) as new:
        begin(phone="55599999")
    assert len(known) == len(new) and "identity_user" not in " ".join(q["sql"] for q in known)


# ---------- the code ----------
def test_wrong_codes_run_out_and_the_right_one_is_refused_after_that(site):
    s = begin()
    wrong = "000000" if s["debug_code"] != "000000" else "111111"
    assert [err(post("verify", {"token": s["token"], "code": wrong})) for _ in range(6)] == ["otp_invalid"] * 5 + ["otp_throttled"]
    assert err(post("verify", {"token": s["token"], "code": s["debug_code"]})) == "otp_throttled"


def test_expired_old_and_other_peoples_codes_are_refused(site):
    a, b = begin(), begin(phone="55599999")
    if a["debug_code"] != b["debug_code"]:
        assert err(post("verify", {"token": a["token"], "code": b["debug_code"]})) == "otp_invalid"
    r = post("verify", {"token": "x" * 43, "code": a["debug_code"]})
    assert r.status_code == 404 and err(r) == "signup_unknown"
    SignUpCode.objects.update(created_at=timezone.now() - timedelta(seconds=61))
    again = post("resend", {"token": a["token"]}).json()
    if again["debug_code"] != a["debug_code"]:
        assert err(post("verify", {"token": a["token"], "code": a["debug_code"]})) == "otp_invalid"    # only the last one sent counts
    SignUpCode.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    assert err(post("verify", {"token": a["token"], "code": again["debug_code"]})) == "otp_expired"


def test_the_code_and_the_secret_are_kept_as_hashes(site):
    s = begin()
    row = SignUp.objects.get()
    assert s["token"] not in row.secret_hash and s["debug_code"] not in row.codes.get().code_hash


def test_nothing_opens_without_a_fresh_proof(site):
    s = begin()
    assert err(post("finish", {"token": s["token"], "password": PW})) == "signup_code_first"
    post("verify", {"token": s["token"], "code": s["debug_code"]})
    SignUp.objects.update(phone_proven_at=timezone.now() - timedelta(minutes=31))
    assert err(post("finish", {"token": s["token"], "password": PW})) == "signup_code_first"
    SignUp.objects.update(created_at=timezone.now() - timedelta(hours=25))
    assert err(post("verify", {"token": s["token"], "code": s["debug_code"]})) == "signup_unknown"
    assert not Tenant.objects.exists()


def test_a_weak_password_can_be_corrected(site):
    token = proven()
    assert err(post("finish", {"token": token, "password": "12345678901"})) == "password_weak" and not Tenant.objects.exists()
    assert post("finish", {"token": token, "password": PW}).status_code == 200


# ---------- how much is sent ----------
def test_one_sign_up_gets_three_codes_a_minute_apart(site):
    s = begin()
    r = post("resend", {"token": s["token"]})
    assert r.status_code == 429 and err(r) == "signup_wait" and 0 < r.json()["error"]["details"]["seconds"] <= 60
    for _ in range(2):
        SignUpCode.objects.update(created_at=timezone.now() - timedelta(seconds=61))
        assert post("resend", {"token": s["token"]}).status_code == 200
    SignUpCode.objects.update(created_at=timezone.now() - timedelta(hours=2))
    assert err(post("resend", {"token": s["token"]})) == "signup_busy" and len(site) == 3


def test_one_phone_and_everybody_together_have_a_ceiling(site, monkeypatch):
    for _ in range(3):
        begin()
    r = post("start", FORM)
    assert r.status_code == 429 and err(r) == "signup_busy" and SignUp.objects.count() == 3      # the refused one is not kept
    monkeypatch.setattr(signup, "ALL_LIMITS", ((timedelta(hours=1), 4),))
    begin(phone="55590001")
    assert err(post("start", FORM | {"phone": "55590002"})) == "signup_busy" and len(site) == 4


def test_a_message_that_failed_counts_too(site, monkeypatch):
    def down(*a, **k):
        raise whatsapp.ChannelUnavailable()
    monkeypatch.setattr(whatsapp, "send_platform_text", down)
    assert [err(post("start", FORM)) for _ in range(4)] == ["whatsapp_unavailable"] * 3 + ["signup_busy"]


# ---------- where they come from ----------
@pytest.fixture
def two_proxies(settings):
    from rest_framework.settings import api_settings
    settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "NUM_PROXIES": 2}
    api_settings.reload()
    yield
    settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "NUM_PROXIES": None}
    api_settings.reload()


def _from(edge, claimed=None, prefix=""):
    head = {"HTTP_X_FORWARDED_FOR": f"{prefix}{edge}, 10.0.0.5", "REMOTE_ADDR": "10.0.0.9"} | ({"HTTP_CF_CONNECTING_IP": claimed} if claimed else {})
    return APIRequestFactory().get("/", **head)


def test_visitors_behind_cloudflare_are_told_apart_and_a_forged_header_is_not_believed(two_proxies):
    assert visitor_ip(_from("104.16.1.1", "203.0.113.7")) == "203.0.113.7"                      # through Cloudflare
    assert visitor_ip(_from("198.51.100.4", "203.0.113.7")) == "198.51.100.4"                   # straight to the server, claiming to be someone
    assert visitor_ip(_from("198.51.100.4", "203.0.113.7", prefix="104.16.1.1, ")) == "198.51.100.4"
    assert visitor_ip(_from("104.16.1.1", "nonsense")) == "104.16.1.1"
    ident = VisitorRateThrottle().get_ident
    assert ident(_from("2606:4700::1", "2001:db8:1:2::1")) == ident(_from("2606:4700::1", "2001:db8:1:2:ffff::9")) != ident(_from("2606:4700::1", "2001:db8:1:3::1"))


def test_one_address_starts_a_few_an_hour(db, sent, two_proxies):
    _open()
    go = lambda i, ip: post("start", FORM | {"phone": f"555000{i:02d}"}, HTTP_X_FORWARDED_FOR="104.16.1.1, 10.0.0.5", HTTP_CF_CONNECTING_IP=ip).status_code
    assert [go(i, "203.0.113.7") for i in range(6)] == [201] * 5 + [429]
    assert go(7, "203.0.113.8") == 201


# ---------- twice, and at once ----------
def test_finishing_again_changes_nothing(site):
    token = proven()
    for pw in (PW, "Another-Pass-2026!"):
        assert post("finish", {"token": token, "password": pw}).json() == {"ok": True}
    assert Tenant.objects.count() == 1 and Lead.objects.count() == 1 and User.objects.get().check_password(PW)


def _together(calls):
    def run(fn):
        try:
            return fn()
        finally:
            connection.close()
    with ThreadPoolExecutor(len(calls)) as pool:
        return [f.result() for f in [pool.submit(run, fn) for fn in calls]]


@pytest.mark.django_db(transaction=True)
def test_two_clicks_at_once_open_one_company(site):
    token = proven()
    rs = _together([lambda: post("finish", {"token": token, "password": PW})] * 4)
    assert [r.status_code for r in rs] == [200] * 4 and Tenant.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_two_sign_ups_of_one_phone_and_the_last_place_of_the_day(site):
    a, b = proven(), proven()
    rs = _together([lambda t=t: post("finish", {"token": t, "password": PW}) for t in (a, b)])
    assert sorted(r.status_code for r in rs) == [200, 422] and Tenant.objects.count() == 1
    PlatformSettings.objects.update(signup_daily_limit=2)
    tokens = [proven(phone=f"5559000{i}") for i in range(3)]
    rs = _together([lambda t=t: post("finish", {"token": t, "password": PW}) for t in tokens])
    assert sorted(r.status_code for r in rs) == [200, 429, 429] and Tenant.objects.count() == 2


@pytest.mark.django_db(transaction=True)
def test_guesses_sent_together_are_all_counted(site):
    s = begin()
    wrong = "000000" if s["debug_code"] != "000000" else "111111"
    rs = _together([lambda: post("verify", {"token": s["token"], "code": wrong})] * 8)
    assert sorted(err(r) for r in rs) == ["otp_invalid"] * 5 + ["otp_throttled"] * 3 and SignUpCode.objects.get().attempts == 5


# ---------- the check for programs ----------
KEYS = {"TURNSTILE_SITE_KEY": "site-key", "TURNSTILE_SECRET_KEY": "secret-key"}
GOOD = {"success": True, "action": "signup", "hostname": "testserver"}


def test_without_its_keys_sign_up_stays_closed_where_strangers_can_reach_it(site, staff, settings):
    settings.QASSA = {**settings.QASSA, "TURNSTILE_REQUIRED": True}
    for keys in ({}, {"TURNSTILE_SITE_KEY": "site-key"}, {"TURNSTILE_SECRET_KEY": "secret-key"}):
        settings.QASSA = {**settings.QASSA, "TURNSTILE_SITE_KEY": "", "TURNSTILE_SECRET_KEY": "", **keys}
        assert APIClient().get(API).json()["open"] is False
        assert err(post("start", FORM | {"check": "x"})) == "signup_closed"
        assert staff.get("/api/v1/platform/settings").json()["signup_check_ready"] is False
    assert not SignUp.objects.exists() and not site


def test_only_a_visitor_who_passes_the_check_gets_a_code(site, settings, monkeypatch):
    from apps.core import turnstile
    settings.QASSA = {**settings.QASSA, **KEYS, "TURNSTILE_REQUIRED": True}
    seen = []

    def answers(a):
        def ask(token):
            seen.append(token)
            if isinstance(a, Exception):
                raise a
            return a
        monkeypatch.setattr(turnstile, "_ask", ask)
    info = APIClient().get(API)
    assert info.json()["check"] == "site-key" and "secret-key" not in info.content.decode()
    answers(GOOD)
    assert err(post("start", FORM)) == "bot_check_failed" and not seen          # nothing to ask about
    for bad in ({**GOOD, "success": False}, {**GOOD, "success": "yes"}, {**GOOD, "action": "login"}, {**GOOD, "hostname": "evil.example"}, {"success": True},
                [], TimeoutError(), ValueError()):
        answers(bad)
        assert err(post("start", FORM | {"check": "tok"})) == "bot_check_failed", bad
    assert not SignUp.objects.exists() and not SignUpCode.objects.exists() and not site
    answers(GOOD)
    assert post("start", FORM | {"check": "tok"}).status_code == 201 and seen[-1] == "tok" and len(site) == 1


def test_the_check_sends_cloudflare_the_token_and_nothing_about_the_visitor(settings, monkeypatch):
    from urllib.parse import parse_qs

    from apps.core import turnstile
    settings.QASSA = {**settings.QASSA, **KEYS}
    asked = []

    def urlopen(req, timeout):
        asked.append((req.full_url, parse_qs(req.data.decode())))
        return io.BytesIO(b'{"success": true, "action": "signup", "hostname": "testserver"}')
    monkeypatch.setattr(turnstile.urllib.request, "urlopen", urlopen)
    assert turnstile.passed("tok", "signup") and not turnstile.passed("tok", "other") and not turnstile.passed("x" * 3000, "signup")
    assert asked[0] == ("https://challenges.cloudflare.com/turnstile/v0/siteverify", {"secret": ["secret-key"], "response": ["tok"]}) and len(asked) == 2


# ---------- before our team has looked ----------
def test_a_company_in_review_reaches_nobody(site):
    t = opened()
    c = client_for(owner(t), t)
    site.clear()
    for method, path, body in [("post", "training/go-live", {"password": PW}), ("post", "users", {"email": "x@example.com", "full_name": "X", "role": "cashier"}),
                               ("post", "users/1/resend", {}), ("post", "users/1/invite-link", {}), ("post", "whatsapp/connect", {}), ("patch", "payments/account", {}),
                               ("post", "payments/kyc/submit", {}), ("post", "social/start", {}), ("post", "pos/invoices/1/pay-link", {})]:
        r = getattr(c, method)(f"/api/v1/{path}", body, format="json")
        assert r.status_code in (403, 404) and (r.status_code == 404 or err(r) in ("in_review", "feature_disabled")), (path, r.content)
        if path != "pos/invoices/1/pay-link":
            assert r.status_code == 403 and err(r) == "in_review", (path, r.content)
    t.refresh_from_db()
    assert t.training and not site and not User.objects.filter(email="x@example.com").exists()


def test_a_company_in_review_is_not_shown_to_the_public(site):
    t = opened()
    url = f"/api/v1/public/salons/{t.slug}"
    assert APIClient().get(url).status_code == 404
    Tenant.objects.update(in_review=False)
    assert APIClient().get(url).status_code == 200


def test_pictures_are_only_for_its_own_people_until_approval(site, company_a, settings, tmp_path):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from PIL import Image

    from apps.catalog.models import Service, ServiceCategory
    from apps.catalog.services import images
    from apps.inventory.models import Product
    from apps.inventory.services import products
    settings.MEDIA_ROOT = str(tmp_path)
    b = io.BytesIO()
    Image.new("RGB", (40, 40), "red").save(b, "JPEG")
    t = opened()
    me = owner(t)
    with tenant_context(t.id):
        s = Service.objects.create(category=ServiceCategory.objects.create(name_ar="ص"), name_ar="خ", duration_minutes=30)
        p = Product.objects.create(sku="P1", name_ar="م", sale_price=1)
        images.store(s, SimpleUploadedFile("a.jpg", b.getvalue(), content_type="image/jpeg"))
        products.store_image(p, SimpleUploadedFile("a.jpg", b.getvalue(), content_type="image/jpeg"))
    other = client_for(User.objects.get(email="owner@mykids.test"), company_a[0])
    for url in (f"/api/v1/public/services/{s.pk}/image", f"/api/v1/public/product-images/{p.image_key}"):
        r = client_for(me, t).get(url)
        assert r.status_code == 200 and r["Cache-Control"] == "private, no-store", url
        assert APIClient().get(url).status_code == other.get(url).status_code == 404, url
        Membership.objects.filter(tenant=t).update(is_active=False)
        assert client_for(me, t).get(url).status_code == 404
        Membership.objects.filter(tenant=t).update(is_active=True)
        Tenant.objects.filter(id=t.id).update(in_review=False)
        r = APIClient().get(url)
        assert r.status_code == 200 and "public" in r["Cache-Control"], url
        Tenant.objects.filter(id=t.id).update(in_review=True)


def test_little_room_for_files_before_approval(site, monkeypatch):
    from apps.imports.services import jobs
    from apps.inventory.models import Product
    from apps.tenancy.services import review
    from apps.tenancy.services.review import InReview, check_pictures
    t = opened()
    monkeypatch.setattr(jobs, "IMPORT_ROWS", 1)
    f = io.BytesIO("name,phone\nA,55550001\nB,55550002\n".encode())
    f.name = "c.csv"
    r = client_for(owner(t), t).post("/api/v1/imports", {"kind": "customers", "file": f}, format="multipart")
    assert r.status_code == 403 and err(r) == "in_review_limit", r.content
    monkeypatch.setattr(review, "PICTURES", 0)
    with tenant_context(t.id), pytest.raises(InReview):
        check_pictures(Product(tenant_id=t.id))
    Tenant.objects.update(in_review=False)
    with tenant_context(t.id):
        check_pictures(Product(tenant_id=t.id))


def test_the_new_owner_reaches_no_other_company(site, company_a):
    a, _, branches = company_a
    t = opened()
    u = owner(t)
    boss = client_for(User.objects.get(email="owner@mykids.test"), a)
    made = boss.post("/api/v1/customers", {"full_name": "سر", "phone": "55557777"}, format="json").json()
    assert boss.get(f"/api/v1/customers/{made['id']}").status_code == 200
    assert client_for(u, a).get("/api/v1/customers").status_code == 403
    assert client_for(u, t).get(f"/api/v1/customers/{made['id']}").status_code == 404
    for path in ("platform/tenants", "platform/leads", "platform/settings"):
        assert client_for(u, t).get(f"/api/v1/{path}").status_code == 403


# ---------- our team ----------
@pytest.fixture
def staff(db):
    return client_for(User.objects.create_superuser("staff@kuw1.test", "Staff-Pass-2026!"))


def test_approval_gives_the_address_and_opens_the_rest(site, staff, company_a):
    t = opened(wanted_name="coffee-house")
    url = f"/api/v1/platform/tenants/{t.id}/approve"
    assert APIClient().post(url).status_code in (401, 403) and client_for(owner(t), t).post(url).status_code == 403
    assert err(staff.post(url, {"address": company_a[0].slug}, format="json")) == "domain_taken"
    assert err(staff.post(url, {"address": "bank"}, format="json")) == "domain_reserved"
    t.refresh_from_db()
    assert t.in_review
    row = staff.get("/api/v1/platform/leads").json()[0]["company"]
    assert row["wanted_name"] == "coffee-house" and row["in_review"] and row["status"] == "trial" and row["data_due"] is False
    r = staff.post(url, {"address": "coffee-house"}, format="json")
    assert r.status_code == 200 and r.json() == {"id": t.id, "slug": "coffee-house", "in_review": False}
    d = TenantDomain.objects.get(tenant=t)
    assert d.is_active and d.host.startswith("coffee-house.") and ("coolify", "", "") in site
    assert err(staff.post(url, {}, format="json")) == "not_in_review"
    process_outbox()
    assert [p for p, text, k in site if k == "signup" and "coffee-house" in text] == ["96555512345"]
    c = client_for(owner(t), t)
    assert c.post("/api/v1/users", {"email": "x@example.com", "full_name": "X", "role": "cashier", "all_branches": True}, format="json").status_code == 201
    assert SignUp.objects.filter(tenant=t).exists() and Lead.objects.filter(tenant=t).exists()


def test_only_our_team_ends_its_training(site, staff, company_a):
    t = opened()
    url, own = f"/api/v1/platform/tenants/{t.id}/go-live", "/api/v1/training/go-live"
    c, mine = client_for(owner(t), t), {"password": "Staff-Pass-2026!"}
    assert err(staff.post(url, mine, format="json")) == "in_review"
    staff.post(f"/api/v1/platform/tenants/{t.id}/approve", {}, format="json")
    assert err(c.post(own, {"password": PW}, format="json")) == "live_by_team"
    assert APIClient().post(url, mine).status_code in (401, 403) and c.post(url, {"password": PW}, format="json").status_code == 403
    assert err(staff.post(url, {"password": "wrong"}, format="json")) == "invalid_credentials"
    Tenant.objects.filter(id=t.id).update(status="suspended")
    assert err(staff.post(url, mine, format="json")) == "tenant_suspended"
    Tenant.objects.filter(id=t.id).update(status="active")
    t.refresh_from_db()
    assert t.training
    made = c.post("/api/v1/customers", {"full_name": "Practice", "phone": "55557777"}, format="json").json()
    assert c.get(f"/api/v1/customers/{made['id']}").status_code == 200
    process_outbox()
    site.clear()
    r = staff.post(url, mine, format="json")
    assert r.status_code == 200 and r.json() == {"id": t.id, "training": False}, r.content
    assert c.get(f"/api/v1/customers/{made['id']}").status_code == 404
    assert c.get("/api/v1/auth/me").json()["memberships"][0]["self_opened"] is True
    process_outbox()
    assert [p for p, text, k in site if k == "signup"] == ["96555512345"]
    assert err(staff.post(url, mine, format="json")) == "already_live"
    # one our team opened: its owner's own step, as before (test_training.py)
    assert err(staff.post(f"/api/v1/platform/tenants/{company_a[0].id}/go-live", mine, format="json")) == "owner_only"


def test_the_new_address_command_leaves_companies_in_review_alone(site):
    from django.core.management import call_command
    t = opened()
    TenantDomain.objects.all().delete()
    call_command("add_subdomains")
    assert not TenantDomain.objects.filter(tenant=t).exists()


def test_staff_open_and_close_it_from_the_settings(staff):
    url = "/api/v1/platform/settings"
    assert staff.get(url).json()["signup_open"] is False
    assert staff.patch(url, {"signup_open": True, "signup_daily_limit": 5}, format="json").json()["signup_daily_limit"] == 5
    assert staff.patch(url, {"signup_daily_limit": 5000}, format="json").status_code == 400


# ---------- the end of the trial ----------
def test_after_the_trial_the_owner_reads_and_adds_nothing(site, staff):
    t = opened()
    end = t.subscription.current_period_end
    assert billing.issue_due(end + timedelta(days=1)) == [] and billing.close_trials(end) == 0
    assert billing.close_trials(end + timedelta(days=1)) == 1 == AuditLog.objects.filter(action="platform.trial_ended").count()
    assert billing.close_trials(end + timedelta(days=1)) == 0
    c = client_for(owner(t), t)
    assert c.get("/api/v1/customers").status_code == 200
    assert c.post("/api/v1/customers", {"full_name": "عميل", "phone": "55551111"}, format="json").status_code == 403
    assert not PlatformInvoice.objects.exists()
    # subscribed forty days later: nothing is billed for the time it was closed
    Subscription.objects.update(current_period_end=business_date() - timedelta(days=40))
    r = staff.patch(f"/api/v1/platform/tenants/{t.id}", {"status": "active", "reason": "subscribed"}, format="json")
    assert r.status_code == 200 and c.post("/api/v1/customers", {"full_name": "عميل", "phone": "55551111"}, format="json").status_code == 201
    inv, = billing.issue_due()
    assert inv.period_start == business_date() + timedelta(days=1) and billing.close_trials() == 0


def test_a_company_that_subscribes_early_keeps_its_free_days(site, staff):
    t = opened()
    end = t.subscription.current_period_end
    staff.patch(f"/api/v1/platform/tenants/{t.id}", {"status": "active", "reason": "subscribed"}, format="json")
    sub = Subscription.objects.get(tenant=t)
    assert sub.current_period_end == end and not sub.trial_closes and billing.close_trials(end + timedelta(days=9)) == 0


def test_companies_we_opened_ourselves_are_never_closed(company_a):
    t = company_a[0]
    end = t.subscription.current_period_end
    assert t.subscription.trial_closes is False and t.in_review is False
    assert billing.close_trials(end + timedelta(days=99)) == 0 and billing.remind_trials(end - timedelta(days=1)) == 0
    assert len(billing.issue_due(end)) == 1


def test_two_reminders_each_once(site):
    t = opened()
    site.clear()
    end = t.subscription.current_period_end
    for days in (9, 8, 7, 6, 5, 2, 1, 1, 0):
        billing.remind_trials(end - timedelta(days=days))
    assert OutboxEvent.objects.filter(topic="platform.trial_reminder").count() == 2
    process_outbox()
    mine = [(p, text) for p, text, k in site if k == "trial"]
    assert len(mine) == 2 and mine[0][0] == "96555512345" and f"{end:%d/%m/%Y}" in mine[0][1] and "wa.me/96550000001" in mine[0][1]


def test_a_reminder_is_dropped_when_they_subscribed_meanwhile(site):
    t = opened()
    site.clear()
    billing.remind_trials(t.subscription.current_period_end - timedelta(days=1))
    Tenant.objects.update(status="active")
    process_outbox()
    assert not [1 for *_, k in site if k == "trial"]


def test_old_unfinished_sign_ups_are_deleted(site):
    t = opened()
    begin(phone="55599999")
    SignUp.objects.update(created_at=timezone.now() - timedelta(days=8), ip="203.0.113.7")
    SignUpCode.objects.update(created_at=timezone.now() - timedelta(days=8))
    signup.forget_old()
    left = SignUp.objects.get()
    assert left.tenant == t and left.ip is None and not SignUpCode.objects.exists()


# ---------- getting back in ----------
def test_the_password_is_recovered_by_phone_and_only_a_few_times(site, settings):
    t = opened()
    site.clear()
    settings.QASSA = {**settings.QASSA, "EMAIL_CONFIGURED": True}       # an address nobody has gets no mail
    ask = lambda who: APIClient().post("/api/v1/auth/password/forgot", {"email": who}, format="json")
    answers = [ask("55512345") for _ in range(5)] + [ask("55500000"), ask("no@example.com")]
    assert {(r.status_code, r.content) for r in answers} == {(200, b'{"ok":true}')}
    assert [p for p, *_ in site] == ["96555512345"] * 3
    assert client_for(owner(t), t).get("/api/v1/users").json()[0]["email"] == ""
