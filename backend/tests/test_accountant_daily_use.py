"""What the accountant hit while using the screens for a month: a lost answer must not pay or adjust twice,
and whoever approves a drawer difference can see the drawer."""
from decimal import Decimal

import pytest

from apps.staff.models import StaffMember
from apps.tenancy.context import tenant_context
from tests.conftest import add_member, client_for
from tests.test_phase3_operations import balance, checkout, open_drawer, salon  # noqa: F401
from tests.test_phase4 import make_product, owner, receive

pytestmark = pytest.mark.django_db
D = Decimal


def test_retrying_a_commission_or_tip_payout_pays_once(salon):  # noqa: F811
    s = salon
    open_drawer(s)
    st = s["staff"][0]
    with tenant_context(s["t"].id):
        StaffMember.objects.filter(id=st.id).update(commission_percent="10.00")
    r = checkout(s, s["cashier"], [{"service_id": s["wash"].id, "staff_id": st.id}], [{"method": "cash", "amount": "18.000"}],
                 tip="3.000", tip_staff_id=st.id)
    assert r.status_code == 201, r.content
    o, haw = owner(s), s["b"]["HAW"].id
    owed = -balance(s, "COMMISSIONS_PAYABLE")
    com = {"amount": "0.500", "reference": "SAL-1", "branch_id": haw}
    tip = {"amount": "1.000", "method": "cash", "branch_id": haw}
    for path, body, key in ((f"/api/v1/staff/{st.id}/payout", com, "com"), (f"/api/v1/staff/{st.id}/tips/payout", tip, "tip")):
        first = o.post(path, body, format="json", HTTP_IDEMPOTENCY_KEY=key)
        again = o.post(path, body, format="json", HTTP_IDEMPOTENCY_KEY=key)
        assert first.status_code == again.status_code == 201, first.content
        assert again.json() == first.json() and again["Idempotent-Replay"] == "true"
        changed = o.post(path, body | {"amount": "0.250"}, format="json", HTTP_IDEMPOTENCY_KEY=key)
        assert changed.json()["error"]["code"] == "idempotency_key_mismatch"
        assert o.post(path, body, format="json").json()["error"]["code"] == "idempotency_key_required"
    assert balance(s, "COMMISSIONS_PAYABLE") == D("0.500") - owed
    assert balance(s, "TIPS_PAYABLE") == D("-2.000")


def test_retrying_a_stock_adjustment_moves_stock_once(salon):  # noqa: F811
    s = salon
    p = make_product(s)
    receive(s, p["id"], "5", "2.000", "g1")
    body = {"branch_id": s["b"]["HAW"].id, "product_id": p["id"], "qty_delta": "-1", "reason": "تالف"}
    for _ in range(2):
        r = owner(s).post("/api/v1/inventory/adjust", body, format="json", HTTP_IDEMPOTENCY_KEY="a1")
        assert r.status_code == 201 and r.json()["qty"] == "4.000"
    assert balance(s, "INVENTORY_RETAIL") == D("8.000")


def test_finance_manager_sees_and_approves_a_drawer_difference(salon):  # noqa: F811
    s = salon
    ses = open_drawer(s)
    sid = ses["id"] if isinstance(ses, dict) else ses.json()["id"]
    haw = s["b"]["HAW"].id
    r = client_for(s["cashier"], s["t"]).post(f"/api/v1/pos/sessions/{sid}/close", {"counted_cash": "0.000", "notes": "عجز"}, format="json")
    assert r.status_code == 200 and r.json()["variance_status"] == "pending", r.content
    fm = client_for(add_member(s["t"], "fm.drawer@test.dev", "finance_manager"), s["t"])
    assert [x["id"] for x in fm.get(f"/api/v1/pos/sessions?branch_id={haw}").json()] == [sid]
    assert fm.get(f"/api/v1/pos/sessions/{sid}/report").status_code == 200
    assert fm.post("/api/v1/pos/sessions", {"branch_id": haw, "opening_float": "1.000"}, format="json").status_code == 403
    r = fm.post(f"/api/v1/pos/sessions/{sid}/approve")
    assert r.status_code == 200 and r.json()["variance_status"] == "approved"
    acc = client_for(add_member(s["t"], "acc.drawer@test.dev", "accountant"), s["t"])
    assert acc.get(f"/api/v1/pos/sessions?branch_id={haw}").status_code == 200   # reads it, does not approve it
    assert acc.post(f"/api/v1/pos/sessions/{sid}/approve").status_code == 403
    # a finance manager of another branch sees nothing here
    other = client_for(add_member(s["t"], "fm.other@test.dev", "finance_manager", branch=s["b"]["SAL"]), s["t"])
    assert other.get(f"/api/v1/pos/sessions?branch_id={haw}").status_code in (403, 404, 422)
    assert other.get(f"/api/v1/pos/sessions/{sid}/report").status_code in (403, 404, 422)
