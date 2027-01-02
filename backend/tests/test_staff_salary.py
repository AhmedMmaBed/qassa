"""A fixed salary instead of a commission, or with one (staff page)."""
from decimal import Decimal as D

import pytest
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.staff.models import CommissionEntry, StaffMember
from apps.tenancy.context import tenant_context
from tests.conftest import client_for
from tests.test_commission_payout import earned, row  # noqa: F401
from tests.test_older_release_inserts import filled, insert_without
from tests.test_phase3_operations import checkout, salon  # noqa: F401
from tests.test_phase4 import owner

pytestmark = pytest.mark.django_db
SALARY = {"pay_type": "salary", "salary": "350.000"}


def edit(client, staff, **body):
    return client.patch(f"/api/v1/staff/{staff.id}", body, format="json")


def listed(client, staff):
    return next(x for x in client.get("/api/v1/staff").json() if x["id"] == staff.id)


def test_a_salary_ends_the_commission_and_keeps_what_was_earned(earned):  # noqa: F811
    s, st, _ = earned
    r = edit(owner(s), st, **SALARY, commission_percent="10")
    assert r.status_code == 200 and (r.json()["pay_type"], r.json()["salary"], r.json()["commission_percent"]) == ("salary", "350.000", "0.00")
    sale = checkout(s, s["cashier"], [{"service_id": s["wash"].id, "staff_id": st.id}], [{"method": "cash", "amount": "15.000"}], key="second")
    assert sale.status_code == 201, sale.content
    with tenant_context(s["t"].id):
        assert CommissionEntry.objects.filter(staff=st).count() == 1
        log = AuditLog.objects.get(action="staff.pay_changed")
        assert (log.data["before"]["commission_percent"], log.data["after"]["salary"]) == ("10.00", "350.000")
    assert (row(s, st)["balance"], row(s, st)["pay_type"]) == ("1.500", "salary")
    # an app that knows only the rate cannot bring the commission back; choosing commission does
    assert edit(owner(s), st, commission_percent="20").json()["commission_percent"] == "0.00"
    back = edit(owner(s), st, pay_type="commission", commission_percent="20").json()
    assert (back["commission_percent"], back["salary"]) == ("20.00", "0.000")


@pytest.mark.parametrize("salary", ["0", "-5", None])
def test_a_salary_needs_an_amount(salon, salary):  # noqa: F811
    s, st = salon, salon["staff"][0]
    r = edit(owner(s), st, pay_type="salary", **({} if salary is None else {"salary": salary}))
    assert r.json()["error"]["code"] == "staff_salary_required"
    with tenant_context(s["t"].id):
        assert StaffMember.objects.get(id=st.id).pay_type == "commission"


def test_a_new_employee_on_a_salary(salon):  # noqa: F811
    r = owner(salon).post("/api/v1/staff", {"full_name_ar": "راتب", **SALARY, "branch_ids": [salon["b"]["HAW"].id]}, format="json")
    assert r.status_code == 201 and r.json()["salary"] == "350.000", r.content


def test_who_sees_and_sets_it(salon):  # noqa: F811
    s, st = salon, salon["staff"][0]
    assert edit(owner(s), st, **SALARY).status_code == 200
    assert listed(owner(s), st)["salary"] == "350.000"
    cashier = client_for(s["cashier"], s["t"])
    assert listed(cashier, st)["salary"] is None
    assert edit(cashier, st, salary="900").status_code == 403
    assert edit(APIClient(), st, salary="900").status_code in (401, 403, 404)
    assert listed(owner(s), st)["salary"] == "350.000"


def test_another_company_cannot_touch_it(salon):  # noqa: F811
    s = salon
    from apps.tenancy.models import Tenant
    other = Tenant.objects.create(name="Other", slug="other-salary")
    with tenant_context(other.id):
        theirs = StaffMember.objects.create(full_name_ar="غيرنا", commission_percent=5)
    assert edit(owner(s), s["staff"][0], **SALARY).status_code == 200
    assert edit(owner(s), theirs, **SALARY).status_code == 404
    with tenant_context(other.id):
        assert StaffMember.objects.get(id=theirs.id).pay_type == "commission"


def test_an_older_release_still_adds_staff(salon):  # noqa: F811
    new = {"pay_type": "commission", "salary": D("0")}
    with tenant_context(salon["t"].id):
        pk = insert_without(StaffMember(tenant_id=salon["t"].id, full_name_ar="قديم"), new)
        assert filled(StaffMember, pk, new) == new


def test_a_salary_with_a_commission_on_top(earned):  # noqa: F811
    s, st, _ = earned
    r = edit(owner(s), st, pay_type="both", salary="200.000").json()   # the rate they had stays
    assert (r["pay_type"], r["salary"], r["commission_percent"]) == ("both", "200.000", "10.00")
    sale = checkout(s, s["cashier"], [{"service_id": s["wash"].id, "staff_id": st.id}], [{"method": "cash", "amount": "15.000"}], key="second")
    assert sale.status_code == 201, sale.content
    assert row(s, st)["balance"] == "3.000"
    assert edit(owner(s), st, commission_percent="0").json()["error"]["code"] == "staff_rate_required"
    assert edit(owner(s), st, salary="0").json()["error"]["code"] == "staff_salary_required"
    assert listed(client_for(s["cashier"], s["t"]), st)["salary"] is None
    assert edit(owner(s), st, pay_type="salary").json()["commission_percent"] == "0.00"
