"""Staff PIN sign-in at a registered till tablet."""
from rest_framework.test import APIClient

from tests.conftest import add_member, client_for


def _setup(company):
    t, _, branches = company
    mgr = add_member(t, "mgr@pin.test", "branch_manager", branches["HAW"])
    cash = add_member(t, "cash@pin.test", "cashier", branches["HAW"])
    other = add_member(t, "other@pin.test", "cashier", branches["SAL"])
    r = client_for(mgr, t).post("/api/v1/pos/devices", {"branch_id": branches["HAW"].id, "name": "tablet"}, format="json")
    assert r.status_code == 201, r.content
    return t, branches, mgr, cash, other, f'{r.json()["id"]}.{r.json()["secret"]}'


def test_pin_flow(company_a):
    t, branches, mgr, cash, other, token = _setup(company_a)
    for u in (cash, other):
        assert client_for(u, t).post("/api/v1/auth/pin", {"pin": "1234", "current": "Staff-Pass-2026!"}, format="json").status_code == 200
    dev = APIClient()
    dev.credentials(HTTP_X_DEVICE=token)
    staff = dev.get("/api/v1/pos/devices/staff").json()["staff"]
    ids = {s["name"] for s in staff}
    assert "cash" in ids and "other" not in ids  # other branch is not listed
    mid = next(s["id"] for s in staff if s["name"] == "cash")
    assert dev.post("/api/v1/auth/pin/login", {"membership_id": mid, "pin": "9999"}, format="json").status_code == 401
    r = dev.post("/api/v1/auth/pin/login", {"membership_id": mid, "pin": "1234"}, format="json")
    assert r.status_code == 200 and r.json()["email"] == "cash@pin.test"
    assert dev.get("/api/v1/auth/me").status_code == 200


def test_pin_needs_device_and_locks(company_a):
    t, branches, mgr, cash, other, token = _setup(company_a)
    client_for(cash, t).post("/api/v1/auth/pin", {"pin": "1234", "current": "Staff-Pass-2026!"}, format="json")
    assert APIClient().get("/api/v1/pos/devices/staff").status_code == 401
    bad = APIClient()
    bad.credentials(HTTP_X_DEVICE="1.nope")
    assert bad.post("/api/v1/auth/pin/login", {"membership_id": 1, "pin": "1234"}, format="json").status_code == 401
    dev = APIClient()
    dev.credentials(HTTP_X_DEVICE=token)
    mid = dev.get("/api/v1/pos/devices/staff").json()["staff"][0]["id"]
    for _ in range(5):
        dev.post("/api/v1/auth/pin/login", {"membership_id": mid, "pin": "0000"}, format="json")
    r = dev.post("/api/v1/auth/pin/login", {"membership_id": mid, "pin": "1234"}, format="json")
    assert r.status_code == 429


def test_mfa_users_cannot_set_pin(company_a):
    m = add_member(company_a[0], "mfa@pin.test", "cashier", company_a[2]["HAW"], mfa=True)
    assert client_for(m, company_a[0]).post("/api/v1/auth/pin", {"pin": "1234", "current": "Staff-Pass-2026!"}, format="json").status_code == 400


def test_change_own_password(company_a):
    t = company_a[0]
    u = add_member(t, "pw@pin.test", "cashier", company_a[2]["HAW"])
    c = client_for(u)
    assert c.post("/api/v1/auth/password/change", {"current": "wrong", "new": "Another-Pass-2026!"}, format="json").status_code == 400
    assert c.post("/api/v1/auth/password/change", {"current": "Staff-Pass-2026!", "new": "123"}, format="json").json()["error"]["code"] == "password_weak"
    assert c.post("/api/v1/auth/password/change", {"current": "Staff-Pass-2026!", "new": "Another-Pass-2026!"}, format="json").status_code == 204
    assert c.get("/api/v1/auth/me").status_code == 200   # still signed in
    u.refresh_from_db()
    assert u.check_password("Another-Pass-2026!")


def test_choosing_a_pin_needs_the_password(company_a):
    """An open session is not enough: the password with it, or typed in the last ten minutes."""
    import time
    from django.contrib.auth.hashers import check_password
    from django.core.cache import cache
    from apps.tenancy.models import Membership
    t, branches, mgr, cash, other, token = _setup(company_a)
    url, pw = "/api/v1/auth/pin", "Staff-Pass-2026!"
    c = client_for(cash, t)
    assert c.post(url, {"pin": "1234", "current": pw}, format="json").status_code == 200
    Membership.objects.filter(user=cash, tenant=t).update(pin_failures=3)

    def refused(client, why, **body):
        r = client.post(url, {"pin": "7777", **body}, format="json")
        assert r.status_code == 400 and r.json()["error"]["code"] == why, r.content
        m = Membership.objects.get(user=cash, tenant=t)
        assert check_password("1234", m.pin_hash) and m.pin_failures == 3      # a refusal changes nothing

    refused(c, "password_needed")
    refused(c, "invalid_credentials", current="wrong")
    # a session opened with a PIN, even one that began with the password
    dev = APIClient()
    assert dev.post("/api/v1/auth/login", {"email": cash.email, "password": pw}, format="json").status_code == 200
    dev.credentials(HTTP_X_DEVICE=token, HTTP_X_TENANT=str(t.id))
    mid = Membership.objects.get(user=cash, tenant=t).id
    assert dev.post("/api/v1/auth/pin/login", {"membership_id": mid, "pin": "1234"}, format="json").status_code == 200
    Membership.objects.filter(id=mid).update(pin_failures=3)
    refused(dev, "password_needed")
    # an old sign-in
    web = APIClient()
    assert web.post("/api/v1/auth/login", {"email": cash.email, "password": pw}, format="json").status_code == 200
    web.credentials(HTTP_X_TENANT=str(t.id))
    s = web.session
    s["password_at"] = int(time.time()) - 601
    s.save()
    refused(web, "password_needed")
    # just signed in, as on the tablet
    tab = APIClient()
    assert tab.post("/api/v1/auth/login", {"email": cash.email, "password": pw}, format="json").status_code == 200
    tab.credentials(HTTP_X_TENANT=str(t.id))
    assert tab.post(url, {"pin": "7777"}, format="json").status_code == 200
    # guessing the password here is slowed down like the sign-in
    cache.clear()
    assert 429 in [c.post(url, {"pin": "7777", "current": f"no{i}"}, format="json").status_code for i in range(12)]
