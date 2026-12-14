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
        assert client_for(u, t).post("/api/v1/auth/pin", {"pin": "1234"}, format="json").status_code == 200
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
    client_for(cash, t).post("/api/v1/auth/pin", {"pin": "1234"}, format="json")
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
    assert client_for(m, company_a[0]).post("/api/v1/auth/pin", {"pin": "1234"}, format="json").status_code == 400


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
