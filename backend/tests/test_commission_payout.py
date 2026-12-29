"""Commission screen: this month apart from everything not paid out, and a payout recorded where the money came from."""
from decimal import Decimal

import pytest

from apps.accounting.services.integrity import check_books
from apps.pos.models import CashSession
from apps.pos.services.sales import expected_cash
from apps.staff.models import CommissionEntry, StaffMember
from apps.tenancy.context import tenant_context
from tests.conftest import client_for
from tests.test_phase3_operations import balance, checkout, open_drawer, salon  # noqa: F401
from tests.test_phase4 import manager, owner

pytestmark = pytest.mark.django_db
D = Decimal


@pytest.fixture
def earned(salon):  # noqa: F811
    """One wash of 15.000 at 10%: 1.500 earned in HAW this month; the drawer opened with 20.000."""
    s = salon
    st = s["staff"][0]
    with tenant_context(s["t"].id):
        StaffMember.objects.filter(id=st.id).update(commission_percent=10)
    open_drawer(s)
    r = checkout(s, s["cashier"], [{"service_id": s["wash"].id, "staff_id": st.id}], [{"method": "cash", "amount": "15.000"}])
    assert r.status_code == 201, r.content
    return s, st, r.json()


def row(s, st, query=""):
    return next(x for x in owner(s).get("/api/v1/commissions" + query).json() if x["staff_id"] == st.id)


def pay(s, st, key, **body):
    return owner(s).post(f"/api/v1/staff/{st.id}/payout", {"branch_id": s["b"]["HAW"].id, **body}, format="json", HTTP_IDEMPOTENCY_KEY=key)


def test_month_is_apart_from_what_was_never_paid_out(earned):
    s, st, inv = earned
    with tenant_context(s["t"].id):   # an older month nobody recorded as paid
        CommissionEntry.objects.create(staff=st, kind="accrual", amount=D("7.000"), base=D("70.000"), rate=10)
    other = next(b for code, b in s["b"].items() if code != "HAW")
    assert (row(s, st)["month"], row(s, st)["balance"]) == ("1.500", "8.500")
    assert row(s, st, f"?branch_id={s['b']['HAW'].id}")["month"] == "1.500"
    assert row(s, st, f"?branch_id={other.id}")["month"] == "0.000"
    manager(s).post(f"/api/v1/pos/invoices/{inv['id']}/credit-notes",
                    {"lines": [{"invoice_line_id": inv["lines"][0]["id"], "amount": "5.000"}], "reason": "جزئي"}, format="json", HTTP_IDEMPOTENCY_KEY="r")
    assert row(s, st)["month"] == "1.000"
    assert client_for(s["cashier"], s["t"]).get("/api/v1/commissions").status_code == 403


def test_cash_payout_leaves_the_drawer_and_not_the_bank(earned):
    s, st, _ = earned
    bank = balance(s, "BANK")
    assert pay(s, st, "a", amount="1.000", method="cash").status_code == 201
    with tenant_context(s["t"].id):
        assert expected_cash(CashSession.objects.get(status="open")) == D("20.000") + D("15.000") - D("1.000")
        assert check_books(s["b"]["HAW"].legal_entity) == []
    assert balance(s, "BANK") == bank and balance(s, "COMMISSIONS_PAYABLE") == D("-0.500")
    assert pay(s, st, "b", amount="0.250", method="payroll").status_code == 201
    assert balance(s, "SALARIES_PAYABLE") == D("-0.250")
    assert pay(s, st, "c", amount="0.250").json()["error"]["code"] == "payment_reference_required"   # the bank, as before
    assert pay(s, st, "d", amount="0.250", reference="TR1").json()["balance"] == "0.000"
    assert balance(s, "BANK") == bank - D("0.250") and row(s, st)["month"] == "1.500"
    assert [e["method"] for e in row(s, st)["recent"] if e["kind"] == "payout"] == ["bank", "payroll", "cash"]


def test_cash_payout_needs_an_open_drawer_that_holds_it(earned):
    s, st, _ = earned
    with tenant_context(s["t"].id):
        CommissionEntry.objects.create(staff=st, kind="accrual", amount=D("100.000"), base=D("1000.000"), rate=10)
    r = pay(s, st, "a", amount="90.000", method="cash").json()["error"]
    assert r["code"] == "transfer_not_enough" and r["details"]["available"] == "35.000"
    with tenant_context(s["t"].id):
        CashSession.objects.filter(status="open").update(status="closed")
    assert pay(s, st, "b", amount="1.000", method="cash").json()["error"]["code"] == "no_open_session"
    assert pay(s, st, "c", amount="1.000", method="gift").status_code == 400
