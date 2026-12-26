"""An accountant reads the drawer and the supplier debts without changing them; a member of one branch sees that branch's
commissions, tips and debts only."""
import pytest

from apps.pos.models import PaymentMethod
from apps.staff.models import StaffBranch, StaffMember
from apps.tenancy.context import tenant_context
from tests.conftest import add_member, client_for
from tests.test_payables import _purchase
from tests.test_phase3_operations import open_drawer, salon  # noqa: F401

pytestmark = pytest.mark.django_db


def member(s, name, role, branch=None):
    return client_for(add_member(s["t"], f"{name}@access.test", role, branch=branch), s["t"])


def test_accountant_reads_the_drawer_and_cannot_touch_it(salon):  # noqa: F811
    s = salon
    haw = s["b"]["HAW"].id
    ses = open_drawer(s)
    sid = ses["id"] if isinstance(ses, dict) else ses.json()["id"]
    with tenant_context(s["t"].id):
        PaymentMethod.objects.create(name_ar="تابي")
    acc = member(s, "acc", "accountant", s["b"]["HAW"])
    assert [x["id"] for x in acc.get(f"/api/v1/pos/sessions?branch_id={haw}").json()] == [sid]
    assert acc.get(f"/api/v1/pos/sessions/{sid}/report").status_code == 200
    assert acc.get("/api/v1/pos/payment-methods").json()[0]["name_ar"] == "تابي"
    assert acc.post("/api/v1/pos/payment-methods", {"name_ar": "x"}, format="json").status_code == 403
    assert acc.post("/api/v1/pos/sessions", {"branch_id": haw, "opening_float": "1.000"}, format="json").status_code == 403
    assert acc.post(f"/api/v1/pos/sessions/{sid}/close", {"counted_cash": "0.000"}, format="json").status_code == 403
    assert acc.post(f"/api/v1/pos/sessions/{sid}/approve").status_code == 403
    other = member(s, "acc.sal", "accountant", s["b"]["SAL"])
    assert other.get(f"/api/v1/pos/sessions?branch_id={haw}").status_code == 403
    assert other.get(f"/api/v1/pos/sessions/{sid}/report").status_code == 403
    for role in ("auditor", "inventory_officer", "service_provider"):      # nobody else gained the drawer
        assert member(s, role, role).get(f"/api/v1/pos/sessions?branch_id={haw}").status_code == 403


def test_supplier_debts_by_branch_and_reading_only(salon):  # noqa: F811
    s = salon
    grn = _purchase(s, "A", "10.000", 30, "pa")                            # received at HAW
    path = "/api/v1/inventory/payables"
    whole, haw, sal = member(s, "a1", "accountant"), member(s, "a2", "accountant", s["b"]["HAW"]), member(s, "a3", "accountant", s["b"]["SAL"])
    assert whole.get(path).json()["grand_total"] == haw.get(path).json()["grand_total"] == "10.000"
    assert sal.get(path).json()["suppliers"] == [] and sal.get(path).json()["grand_total"] == "0.000"
    bill = haw.get(path).json()["suppliers"][0]["bills"][0]
    assert bill["receipt_id"] == grn["id"]
    assert whole.post(f"/api/v1/inventory/bills/{bill['bill_id']}/payments", {"amount": "1.000", "reference": "T"}, format="json",
                      HTTP_IDEMPOTENCY_KEY="x").status_code == 403


def test_one_branch_sees_and_pays_its_own_staff_only(salon):  # noqa: F811
    s = salon
    with tenant_context(s["t"].id):
        StaffBranch.objects.all().delete()
        ids = {}
        for name, codes in (("haw", ["HAW"]), ("sal", ["SAL"]), ("both", ["HAW", "SAL"])):
            m = StaffMember.objects.create(full_name_ar=name)
            ids[name] = m.id
            for c in codes:
                StaffBranch.objects.create(staff=m, branch=s["b"][c])
        everyone = set(StaffMember.objects.values_list("id", flat=True))
    acc, whole = member(s, "c1", "accountant", s["b"]["HAW"]), member(s, "c2", "accountant")
    for path in ("/api/v1/commissions", "/api/v1/staff/tips"):
        rows = [r["staff_id"] for r in acc.get(path).json()]
        assert sorted(rows) == sorted([ids["haw"], ids["both"]])          # each once, also when working in two branches
        assert {r["staff_id"] for r in whole.get(path).json()} == everyone
    fm = member(s, "fm", "finance_manager", s["b"]["HAW"])
    body = {"amount": "1.000", "reference": "R", "method": "bank", "branch_id": s["b"]["HAW"].id}
    for what in ("payout", "tips/payout"):
        assert fm.post(f"/api/v1/staff/{ids['sal']}/{what}", body, format="json", HTTP_IDEMPOTENCY_KEY=what).status_code == 404
        assert fm.post(f"/api/v1/staff/{ids['haw']}/{what}", body, format="json", HTTP_IDEMPOTENCY_KEY=what + "2").json()["error"]["code"] == "overpayment"
