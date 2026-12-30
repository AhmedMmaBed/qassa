"""A commission payout recorded by mistake is cancelled; a commission paid before its sale was returned is settled."""
from decimal import Decimal

import pytest
from django.db import IntegrityError, connection, transaction

from apps.accounting.models import FiscalPeriod
from apps.accounting.services.integrity import check_books
from apps.audit.models import AuditLog
from apps.pos.models import CashMovement, CashSession
from apps.pos.services.sales import close_session, expected_cash
from apps.staff.models import CommissionEntry
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Membership
from tests.conftest import client_for, make_company
from tests.test_concurrency import run_parallel
from tests.test_commission_payout import earned, pay, row  # noqa: F401
from tests.test_phase3_operations import balance, checkout, open_drawer, salon  # noqa: F401
from tests.test_phase4 import manager, owner

pytestmark = pytest.mark.django_db
D = Decimal


def post(s, path, key, who=None, **body):
    return (who or owner(s)).post(f"/api/v1/staff/{path}", body, format="json", HTTP_IDEMPOTENCY_KEY=key)


def cancel(s, st, key, entry=None, reason="صرف بالغلط", who=None):
    entry = entry or next(e["id"] for e in row(s, st)["recent"] if e["kind"] == "payout")
    return post(s, f"{st.id}/commission-entries/{entry}/cancel", key, who, reason=reason)


def cancel_recovery(s, st, key, **kw):
    return cancel(s, st, key, next(e["id"] for e in row(s, st)["payments"] if e["kind"] == "recovery" and not e["cancelled"]), **kw)


def recover(s, st, key, who=None, **body):
    return post(s, f"{st.id}/commission-recovery", key, who, branch_id=s["b"]["HAW"].id, **body)


def give_back(s, inv, amount="15.000"):
    r = manager(s).post(f"/api/v1/pos/invoices/{inv['id']}/credit-notes", {"lines": [{"invoice_line_id": inv["lines"][0]["id"], "amount": amount}], "reason": "مرتجع"},
                        format="json", HTTP_IDEMPOTENCY_KEY="back" + amount)
    assert r.status_code == 201, r.content


def books(s):
    with tenant_context(s["t"].id):
        return check_books(s["b"]["HAW"].legal_entity)


def code(r):
    return r.json()["error"]["code"]


def drawer(s):
    with tenant_context(s["t"].id):
        return expected_cash(CashSession.objects.get(status="open"))


@pytest.mark.parametrize("method,role", [("cash", "CASH_DRAWER"), ("bank", "BANK"), ("payroll", "SALARIES_PAYABLE")])
def test_cancelled_payout_returns_everything_once(earned, method, role):  # noqa: F811
    s, st, _ = earned
    before, till = balance(s, role), drawer(s)
    assert pay(s, st, "p", amount="1.500", method=method, reference="TR1").status_code == 201
    assert balance(s, role) == before - D("1.500")
    entry = next(e["id"] for e in row(s, st)["recent"] if e["kind"] == "payout")
    assert cancel(s, st, "c0", reason="  ").status_code == 400
    r = cancel(s, st, "c")
    assert r.status_code == 201 and r.json()["balance"] == "1.500"
    assert cancel(s, st, "c").status_code == 201                      # the same request again changes nothing
    assert code(cancel(s, st, "c2", entry)) == "commission_already_cancelled"
    assert balance(s, role) == before and balance(s, "COMMISSIONS_PAYABLE") == D("-1.500") and drawer(s) == till
    got = row(s, st)
    assert got["month"] == "1.500" and [(e["kind"], e["cancelled"]) for e in got["recent"]] == [("cancel", False), ("payout", True), ("accrual", False)]
    assert books(s) == []
    with tenant_context(s["t"].id):
        assert AuditLog.objects.filter(action="staff.commission_cancelled").count() == 1
    assert pay(s, st, "again", amount="1.500", method="payroll").status_code == 201   # and it can be paid out properly


def test_old_payout_without_a_method_goes_back_to_the_bank(earned):  # noqa: F811
    s, st, _ = earned
    bank = balance(s, "BANK")
    pay(s, st, "p", amount="1.000", reference="TR")
    with tenant_context(s["t"].id), connection.cursor() as c:   # as recorded before the method was asked for
        c.execute("SET CONSTRAINTS ALL IMMEDIATE")
        c.execute("ALTER TABLE staff_commissionentry DISABLE TRIGGER staff_commissionentry_immutable")
        c.execute("UPDATE staff_commissionentry SET method='' WHERE kind='payout'")
        c.execute("ALTER TABLE staff_commissionentry ENABLE TRIGGER staff_commissionentry_immutable")
    assert cancel(s, st, "c").status_code == 201
    assert balance(s, "BANK") == bank and books(s) == []


def test_cash_comes_back_to_the_drawer_open_now(earned):  # noqa: F811
    s, st, _ = earned
    pay(s, st, "p", amount="1.500", method="cash")
    with tenant_context(s["t"].id):
        old = CashSession.objects.get(status="open")
        close_session(old, "33.500", s["cashier"])
    assert code(cancel(s, st, "c")) == "no_open_session"
    open_drawer(s)
    start = drawer(s)
    assert cancel(s, st, "c2").status_code == 201
    assert drawer(s) == start + D("1.500")
    with tenant_context(s["t"].id):
        old.refresh_from_db()
        assert old.expected_cash == D("33.500") == expected_cash(old)   # the closed shift did not move
    assert [d for d in books(s) if d["check"] not in ("CASH_DRAWER", "cash_opening_without_entry")] == []


def test_cancel_after_the_payout_period_was_closed_is_dated_today(earned):  # noqa: F811
    s, st, _ = earned
    pay(s, st, "p", amount="1.500", method="payroll")
    with tenant_context(s["t"].id):
        FiscalPeriod.objects.update(status="closed")
    assert code(cancel(s, st, "c")) == "period_closed"
    with tenant_context(s["t"].id):
        assert CommissionEntry.objects.filter(kind="cancel").count() == 0
        FiscalPeriod.objects.update(status="open")
    assert cancel(s, st, "c2").status_code == 201
    from apps.accounting.models import JournalEntry
    from apps.core.dates import accounting_date
    with tenant_context(s["t"].id):
        assert JournalEntry.objects.get(source_type="staff.commission_cancel").entry_date == accounting_date()


@pytest.mark.parametrize("method,role,extra", [("cash", "CASH_DRAWER", {}), ("bank", "BANK", {"reference": "TR9"}), ("payroll", "SALARIES_PAYABLE", {}),
                                               ("waived", "COMMISSION_EXPENSE", {"reason": "ترك العمل"})])
def test_returned_commission_is_settled_up_to_what_is_owed(earned, method, role, extra):  # noqa: F811
    s, st, inv = earned
    pay(s, st, "p", amount="1.500", method="payroll")
    assert code(recover(s, st, "r0", amount="1.000", method="payroll")) == "commission_nothing_owed"
    give_back(s, inv)
    assert row(s, st)["balance"] == "-1.500"
    before = balance(s, role)
    assert code(recover(s, st, "r1", amount="1.501", method=method, **extra)) == "overpayment"
    assert code(recover(s, st, "r2", amount="0", method=method, **extra)) == "overpayment"
    assert recover(s, st, "neg", amount="-1.000", method=method, **extra).status_code == 400
    assert recover(s, st, "r3", amount="0.500", method=method, **extra).json()["balance"] == "-1.000"
    assert recover(s, st, "r4", amount="1.000", method=method, **extra).json()["balance"] == "0.000"
    assert balance(s, role) == before + D("1.500") and balance(s, "COMMISSIONS_PAYABLE") == 0
    assert row(s, st)["month"] == "0.000" and books(s) == []
    assert code(recover(s, st, "r5", amount="0.001", method=method, **extra)) == "commission_nothing_owed"
    assert code(cancel(s, st, "c")) == "commission_already_recovered"   # the same money cannot come back twice
    assert row(s, st)["balance"] == "0.000"


def test_what_each_way_needs(earned):  # noqa: F811
    s, st, inv = earned
    pay(s, st, "p", amount="1.500", method="payroll")
    give_back(s, inv)
    assert code(recover(s, st, "a", amount="1.000", method="bank")) == "payment_reference_required"
    assert code(recover(s, st, "b", amount="1.000", method="waived")) == "reason_required"
    assert recover(s, st, "c", amount="1.000", method="gift").status_code == 400
    with tenant_context(s["t"].id):
        CashSession.objects.filter(status="open").update(status="closed")
    assert code(recover(s, st, "d", amount="1.000", method="cash")) == "no_open_session"


def test_cancel_after_the_sale_was_returned_ends_at_zero(earned):  # noqa: F811
    s, st, inv = earned
    pay(s, st, "p", amount="1.500", method="cash")
    give_back(s, inv)
    assert cancel(s, st, "c").json()["balance"] == "0.000"
    assert balance(s, "COMMISSIONS_PAYABLE") == 0 and books(s) == []


def test_who_may_cancel_and_waive(earned):  # noqa: F811
    s, st, inv = earned
    pay(s, st, "p", amount="1.500", method="payroll")
    entry = row(s, st)["recent"][0]["id"]
    with tenant_context(s["t"].id):
        m = Membership.objects.get(user=s["cashier"])
        m.extra_permissions = ["commission.pay", "commission.view.all"]
        m.save()
    payer = client_for(s["cashier"], s["t"])
    assert cancel(s, st, "c", entry, who=payer).status_code == 403
    plain = client_for(s["cashier"], s["t"])
    with tenant_context(s["t"].id):
        Membership.objects.filter(user=s["cashier"]).update(extra_permissions=[])
    assert recover(s, st, "n", plain, amount="1.000", method="payroll").status_code == 403
    with tenant_context(s["t"].id):
        Membership.objects.filter(user=s["cashier"]).update(extra_permissions=["commission.pay", "commission.view.all"])
    give_back(s, inv)
    assert recover(s, st, "w", payer, amount="1.000", method="waived", reason="x").status_code == 403
    assert recover(s, st, "r", payer, amount="1.000", method="payroll").status_code == 201
    accrual = next(e["id"] for e in row(s, st)["recent"] if e["kind"] == "accrual")
    assert cancel(s, st, "x", accrual).status_code == 404   # only a payout
    from apps.tenancy.permissions_catalog import ROLE_TEMPLATES
    has = {k for k, r in ROLE_TEMPLATES.items() if "commission.correct" in r["permissions"]}
    assert has == {"owner", "operations_manager"}


def test_a_payout_of_another_branch_is_not_theirs(earned):  # noqa: F811
    s, st, _ = earned
    other = next(b for c, b in s["b"].items() if c != "HAW")
    pay(s, st, "p", amount="1.500", method="payroll")
    entry = row(s, st)["recent"][0]["id"]
    from apps.staff.models import StaffBranch
    from apps.tenancy.models import MembershipBranch
    with tenant_context(s["t"].id):
        StaffBranch.objects.get_or_create(staff=st, branch=other)
        m = Membership.objects.get(user=s["cashier"])
        m.extra_permissions, m.all_branches = ["commission.correct"], False
        m.save()
        MembershipBranch.objects.filter(membership=m).delete()
        MembershipBranch.objects.create(tenant=s["t"], membership=m, branch=other)
    elsewhere = client_for(s["cashier"], s["t"])
    assert cancel(s, st, "c", entry, who=elsewhere).status_code in (403, 404)
    with tenant_context(s["t"].id):
        Membership.objects.filter(user=s["cashier"]).update(extra_permissions=["commission.pay"])
    assert recover(s, st, "r", elsewhere, amount="1.000", method="payroll").status_code in (403, 404)
    with tenant_context(s["t"].id):
        assert not CommissionEntry.objects.filter(kind__in=("cancel", "recovery")).exists()
    assert cancel(s, st, "own", entry).status_code == 201   # the same payout, by who may


def test_the_database_keeps_one_cancel_per_payout(earned):  # noqa: F811
    s, st, _ = earned
    pay(s, st, "p", amount="1.500", method="payroll")
    cancel(s, st, "c")
    with tenant_context(s["t"].id):
        p = CommissionEntry.objects.get(kind="payout")
        for bad in ({"kind": "cancel", "cancels": p, "amount": D("1.500")}, {"kind": "cancel", "amount": D("1.000")},
                    {"kind": "recovery", "amount": D("-1.000")}, {"kind": "recovery", "cancels": p, "amount": D("1.000")}):
            with pytest.raises(IntegrityError), transaction.atomic():
                CommissionEntry.objects.create(staff=st, **bad)


def test_a_payout_without_its_entry_is_found(earned):  # noqa: F811
    s, st, _ = earned
    with tenant_context(s["t"].id):
        CommissionEntry.objects.create(staff=st, kind="payout", amount=D("-1.000"), method="bank")
    assert "commission_payout_without_entry" in {d["check"] for d in books(s)}


def test_signed_out_and_other_companies_are_refused(earned):  # noqa: F811
    from rest_framework.test import APIClient

    from apps.identity.models import User
    s, st, inv = earned
    pay(s, st, "p", amount="1.500", method="payroll")
    entry = row(s, st)["recent"][0]["id"]
    out = APIClient()
    assert cancel(s, st, "o1", entry, who=out).status_code in (401, 403)
    assert recover(s, st, "o2", out, amount="1.000", method="payroll").status_code in (401, 403)
    other, _, _ = make_company("Other", "owner@other-commission.test")
    stranger = client_for(User.objects.get(email="owner@other-commission.test"), other)
    assert stranger.get("/api/v1/commissions").status_code == 200   # signed in, with every permission, in their own company
    assert cancel(s, st, "x1", entry, who=stranger).status_code == 404
    give_back(s, inv)
    assert recover(s, st, "x2", stranger, amount="1.000", method="payroll").status_code == 404
    assert row(s, st)["balance"] == "-1.500"
    assert recover(s, st, "x3", amount="1.500", method="payroll").status_code == 201


@pytest.mark.django_db(transaction=True)
def test_two_at_once_move_the_money_once():
    from apps.identity.models import User
    from apps.staff.models import StaffMember
    from apps.staff.services import commissions
    t, entity, branches = make_company("Race", "owner@race-commission.test")
    user, b = User.objects.get(email="owner@race-commission.test"), branches["HAW"]
    with tenant_context(t.id):
        st = StaffMember.objects.create(full_name_ar="منى")
        CommissionEntry.objects.create(staff=st, kind="accrual", amount=D("5.000"), base=D("50.000"), rate=10)
        where = {"legal_entity_id": entity.id, "branch_id": b.id, "user": user}
        payout = commissions.pay_out(staff=st, amount=D("5.000"), reference="", method="payroll", **where)

    def undo(_):
        with tenant_context(t.id):
            return commissions.cancel(original=payout, reason="مرتين", user=user)
    done, errors = run_parallel(4, undo)
    assert len(done) == 1 and {e.code for e in errors} == {"commission_already_cancelled"}
    with tenant_context(t.id):
        assert commissions.balance(st) == D("5.000")
        commissions.pay_out(staff=st, amount=D("5.000"), reference="", method="payroll", **where)
        CommissionEntry.objects.create(staff=st, kind="reversal", amount=D("-5.000"), base=D("50.000"), rate=10)

    def settle(_):
        with tenant_context(t.id):
            return commissions.recover(staff=st, amount=D("5.000"), method="payroll", reference="", reason="", **where)
    done, errors = run_parallel(4, settle)
    assert len(done) == 1 and {e.code for e in errors} == {"commission_nothing_owed"}
    with tenant_context(t.id):
        assert commissions.balance(st) == 0


def second_sale(s, st):
    r = checkout(s, s["cashier"], [{"service_id": s["wash"].id, "staff_id": st.id}], [{"method": "cash", "amount": "15.000"}], key="second")
    assert r.status_code == 201, r.content
    return r.json()


def test_an_older_payout_does_not_hide_a_recovery(earned):  # noqa: F811
    s, st, _ = earned
    bank = balance(s, "BANK")
    assert pay(s, st, "p1", amount="1.500", reference="TR1").status_code == 201
    inv = second_sale(s, st)
    assert pay(s, st, "p2", amount="1.500", reference="TR2").status_code == 201
    first, second = (next(e["id"] for e in row(s, st)["payments"] if e["reference"] == ref) for ref in ("TR1", "TR2"))
    give_back(s, inv)
    assert recover(s, st, "r", amount="1.500", method="cash").status_code == 201
    for n, entry in enumerate((second, first)):   # which of the two came back cannot be told: neither is cancelled over the recovery
        assert code(cancel(s, st, f"c{n}", entry)) == "commission_already_recovered"
    assert row(s, st)["balance"] == "0.000" and balance(s, "BANK") == bank - D("3.000")
    assert cancel_recovery(s, st, "cr").json()["balance"] == "-1.500"
    assert cancel(s, st, "c3", second).json()["balance"] == "0.000"
    assert balance(s, "BANK") == bank - D("1.500") and balance(s, "COMMISSIONS_PAYABLE") == 0 and books(s) == []


@pytest.mark.parametrize("method,role,extra", [("cash", "CASH_DRAWER", {}), ("bank", "BANK", {"reference": "TR9"}), ("payroll", "SALARIES_PAYABLE", {}),
                                               ("waived", "COMMISSION_EXPENSE", {"reason": "ترك العمل"})])
def test_wrong_recovery_is_cancelled_once(earned, method, role, extra):  # noqa: F811
    s, st, inv = earned
    pay(s, st, "p", amount="1.500", method="payroll")
    give_back(s, inv)
    before, till = balance(s, role), drawer(s)
    recover(s, st, "r", amount="1.500", method=method, **extra)
    entry = row(s, st)["payments"][0]["id"]
    assert cancel(s, st, "c", entry).json()["balance"] == "-1.500"
    assert code(cancel(s, st, "c2", entry)) == "commission_already_cancelled"
    assert balance(s, role) == before and drawer(s) == till and books(s) == []
    assert recover(s, st, "r2", amount="1.500", method="payroll").json()["balance"] == "0.000"   # and it is recorded properly


def test_cancelled_cash_recovery_needs_a_drawer_that_holds_it(earned):  # noqa: F811
    s, st, inv = earned
    pay(s, st, "p", amount="1.500", method="payroll")
    give_back(s, inv)
    recover(s, st, "r", amount="1.500", method="cash")
    with tenant_context(s["t"].id):
        session = CashSession.objects.get(status="open")
        CashMovement.objects.create(session=session, kind="drop", amount=expected_cash(session) - D("1.499"), user=s["cashier"])   # one fils short
    assert code(cancel_recovery(s, st, "c")) == "transfer_not_enough"
    with tenant_context(s["t"].id):
        CashSession.objects.filter(status="open").update(status="closed")
    assert code(cancel_recovery(s, st, "c2")) == "no_open_session"


def test_a_payout_stays_on_the_list_behind_many_services(earned):  # noqa: F811
    s, st, _ = earned
    pay(s, st, "p", amount="1.500", method="payroll")
    with tenant_context(s["t"].id):
        for _i in range(40):
            CommissionEntry.objects.create(staff=st, kind="accrual", amount=D("0.100"), base=D("1.000"), rate=10)
    got = row(s, st)
    assert "payout" not in {e["kind"] for e in got["recent"]} and [e["kind"] for e in got["payments"]] == ["payout"]
    assert {e["kind"] for e in got["earned"]} == {"accrual"}


def test_the_money_returns_to_the_account_it_left(earned):  # noqa: F811
    from apps.accounting.models import Account, AccountRoleMapping, JournalEntry
    s, st, _ = earned
    pay(s, st, "p", amount="1.500", reference="TR1")
    with tenant_context(s["t"].id):   # the company moves to another bank between the payout and its cancellation
        m = AccountRoleMapping.objects.select_related("account").get(role="BANK")
        old = m.account
        new = Account.objects.create(legal_entity=old.legal_entity, code="1199", name_ar="بنك ثان", name_en="Second bank", type=old.type, parent=old.parent,
                                     is_postable=True)
        AccountRoleMapping.objects.filter(id=m.id).update(account=new)
    assert cancel(s, st, "c").status_code == 201
    with tenant_context(s["t"].id):
        lines = {k: sorted((x.account_id, x.debit, x.credit) for x in JournalEntry.objects.get(source_type=k).lines.all())
                 for k in ("staff.commission_payout", "staff.commission_cancel")}
    assert lines["staff.commission_cancel"] == sorted((a, c, d) for a, d, c in lines["staff.commission_payout"])
    assert old.id in {x[0] for x in lines["staff.commission_cancel"]}


def test_nobody_but_the_owner_corrects_their_own(earned):  # noqa: F811
    from apps.identity.models import User
    from apps.staff.models import StaffMember
    s, st, inv = earned
    pay(s, st, "p", amount="1.500", method="payroll")
    entry = row(s, st)["payments"][0]["id"]
    with tenant_context(s["t"].id):
        Membership.objects.filter(user=s["cashier"]).update(extra_permissions=["commission.pay", "commission.correct"])
        StaffMember.objects.filter(id=st.id).update(user=s["cashier"])
    own = client_for(s["cashier"], s["t"])
    assert code(cancel(s, st, "c", entry, who=own)) == "commission_own"
    give_back(s, inv)
    assert code(recover(s, st, "w", own, amount="1.500", method="waived", reason="x")) == "commission_own"
    assert recover(s, st, "r", own, amount="0.500", method="payroll").status_code == 201   # paying it back is no favour
    with tenant_context(s["t"].id):
        boss = Membership.objects.get(role__key="owner").user_id
        StaffMember.objects.filter(id=st.id).update(user=User.objects.get(id=boss))
    assert recover(s, st, "o", amount="1.000", method="waived", reason="x").status_code == 201


def test_an_entry_missing_from_the_books_is_refused_plainly(earned):  # noqa: F811
    s, st, _ = earned
    with tenant_context(s["t"].id):
        e = CommissionEntry.objects.create(staff=st, kind="payout", amount=D("-1.000"), method="bank")
    r = cancel(s, st, "c", e.id)
    assert r.status_code == 422 and code(r) == "commission_entry_missing"
