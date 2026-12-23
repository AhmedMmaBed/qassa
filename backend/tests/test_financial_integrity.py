"""Financial integrity hardening (docs/accounting/FINANCIAL_AUDIT_REGISTER.md): profit from the ledger, and the
database refusing what the application never does."""
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.core.management import CommandError, call_command
from django.db import DatabaseError, connection, transaction
from django.db.models import F
from django.utils import timezone

from apps.accounting.models import Expense, FiscalPeriod, FiscalYear, FixedAsset, JournalEntry, JournalLine
from apps.accounting.services import finance
from apps.accounting.services.integrity import check_books
from apps.accounting.services.posting import POLICY_VERSION, resolve_role, reverse_entry
from apps.loyalty.models import CustomerPackage, PackagePlan
from apps.pos.models import CashSession
from apps.pos.services import reports, sales
from apps.pos.services.shift_report import shift_report
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Membership, Role

from .conftest import client_for
from .test_accounting_review_fixes import base_salon, drawer, expense, package, salon  # noqa: F401
from .test_phase3_operations import checkout, open_drawer
from .test_phase4 import make_product, receive

pytestmark = pytest.mark.django_db


def today_report(branch_ids=None):
    d = timezone.localdate()
    # the shift day and the calendar day differ between midnight and 04:00
    return reports.sales(d_from=d - timedelta(days=1), d_to=d, branch_ids=branch_ids, show_cost=True)


def refused(action):
    with connection.cursor() as c:   # settle the checks still waiting for a commit, so that only the action can fail
        c.execute("SET CONSTRAINTS ALL IMMEDIATE")
        c.execute("SET CONSTRAINTS ALL DEFERRED")
    with pytest.raises(DatabaseError), transaction.atomic():
        action()
        with connection.cursor() as c:
            c.execute("SET CONSTRAINTS ALL IMMEDIATE")


# ---------- decision 1: a package sold is not profit ----------
def test_a_package_is_earned_session_by_session(salon, package):  # noqa: F811
    s = salon
    pkg, redeem = package("50.000", 5)
    with tenant_context(s["t"].id):
        r = today_report()
        assert r["stats"]["sales"] == "50.000" and r["money"] == {"received": "50.000", "refunded": "0.000", "net": "50.000"}
        assert r["profit"]["revenue"] == r["profit"]["net"] == "0.000"
        assert r["deferred"]["packages_balance"] == r["deferred"]["packages_sold"] == "50.000"
    assert redeem(1, key="u1").status_code == redeem(1, key="u2").status_code == 201
    with tenant_context(s["t"].id):
        PackagePlan.objects.update(price="90.000")   # a later price does not touch what was sold
    assert redeem(1, key="u3").status_code == 201
    with tenant_context(s["t"].id):
        r = today_report()
        assert r["profit"]["revenue"] == "30.000" and r["money"]["received"] == "50.000"
        assert r["stats"]["discounts"] == "0.000"   # sessions already paid for are not discounts
        assert shift_report(drawer(s))["discounts"] == "0.000"
        assert r["deferred"]["packages_earned"] == "30.000" and r["deferred"]["packages_balance"] == "20.000"
        assert check_books(s["entity"]) == []


def test_profit_equals_the_income_statement_with_every_kind_of_cost(salon):  # noqa: F811
    s, d = salon, timezone.localdate()
    open_drawer(s)
    p = make_product(s, price="3.000")
    receive(s, p["id"], "10", "1.000", "g1")
    r = checkout(s, s["cashier"], [{"service_id": s["cut"].id, "staff_id": s["staff"][0].id}, {"product_id": p["id"], "qty": 2}],
                 [{"method": "cash", "amount": "11.000"}])
    assert r.status_code == 201, r.content
    with tenant_context(s["t"].id):
        expense(s, "2")
        finance.add_asset(entity=s["entity"], branch=s["b"]["HAW"], name="chair", acquired_on=d.replace(day=1), cost="120", residual_value=0,
                          life_months=12, paid_from="bank", reference="", user=s["owner"])
        end = (d.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        finance.run_depreciation(s["entity"], end, s["owner"])   # never reached the reports screen before
        rep = finance.profit_summary(d.replace(day=1), end)["profit"]
        inc = finance.income_statement(s["entity"], d.replace(day=1), end)
        assert (rep["revenue"], rep["gross"], rep["net"]) == (inc["total_revenue"], inc["gross_profit"], inc["net_profit"])
        assert rep["expenses"] == "12.000" and rep["cogs"] == "2.000"
        one = finance.profit_summary(d.replace(day=1), end, [s["b"]["HAW"].id])["profit"]
        other = finance.profit_summary(d.replace(day=1), end, [s["b"]["JAH"].id])["profit"]
        assert one == rep and other["revenue"] == other["net"] == "0.000"


def test_refund_of_an_unused_package_is_not_a_loss(salon, package):  # noqa: F811
    s = salon
    pkg, _ = package("50.000", 5)
    with tenant_context(s["t"].id):
        line = pkg.sold_on_line
        sales.credit_note(line.invoice, lines=[(line.id, line.line_total)], reason="r", refund=sales.PaymentIn("cash", D("50")), user=s["owner"])
        r = today_report()
        assert r["profit"]["net"] == "0.000" and r["money"] == {"received": "50.000", "refunded": "50.000", "net": "0.000"}
        assert r["deferred"]["packages_refunded"] == "50.000" and r["deferred"]["packages_balance"] == "0.000"


# ---------- the database refuses it too ----------
def test_a_posted_line_cannot_be_moved_to_a_draft(salon):  # noqa: F811
    with tenant_context(salon["t"].id):
        e = expense(salon)
        je = JournalEntry.objects.get(source_type="expense", source_id=str(e.id))
        assert je.policy_version == POLICY_VERSION
        draft = JournalEntry.objects.create(legal_entity=je.legal_entity, period=je.period, entry_date=je.entry_date)
        refused(lambda: JournalLine.objects.filter(entry=je, line_no=1).update(entry=draft))


def test_nothing_is_posted_into_a_closed_or_wrong_period(salon):  # noqa: F811
    with tenant_context(salon["t"].id):
        e = expense(salon)
        je = JournalEntry.objects.get(source_type="expense", source_id=str(e.id))
        accounts = list(je.lines.values_list("account_id", flat=True))

        def post(period, on):
            d = JournalEntry.objects.create(legal_entity=je.legal_entity, period=period, entry_date=on)
            JournalLine.objects.create(entry=d, line_no=1, account_id=accounts[0], debit=1)
            JournalLine.objects.create(entry=d, line_no=2, account_id=accounts[1], credit=1)
            JournalEntry.objects.filter(id=d.id).update(status="posted")
        post(je.period, je.entry_date)
        refused(lambda: post(FiscalPeriod.objects.exclude(id=je.period_id).first(), je.entry_date))
        FiscalPeriod.objects.filter(id=je.period_id).update(status="closed")
        refused(lambda: post(je.period, je.entry_date))


def test_recorded_amounts_cannot_change(salon, package):  # noqa: F811
    s = salon
    pkg, redeem = package("20.000", 2)
    assert redeem(1).status_code == 201
    with tenant_context(s["t"].id):
        e = expense(s, paid_from="accrued")
        finance.pay_accrued(e, paid_on=timezone.localdate(), reference="T1", user=s["owner"])
        finance.add_asset(entity=s["entity"], branch=None, name="x", acquired_on=timezone.localdate(), cost="120", residual_value=0,
                          life_months=12, paid_from="bank", reference="", user=s["owner"])
        packages, drawers = CustomerPackage.objects.filter(id=pkg.id), CashSession.objects.filter(id=drawer(s).id)
        for change in (lambda: Expense.objects.update(amount=1), lambda: Expense.objects.update(paid_reference="T2"), lambda: Expense.objects.all().delete(),
                       lambda: FixedAsset.objects.update(cost=1), lambda: packages.update(session_value=1),
                       lambda: packages.update(sessions_left=F("sessions_left") + 1), lambda: packages.delete(),
                       lambda: drawers.update(opening_float=99)):
            refused(change)
        sales.close_session(drawer(s), sales.expected_cash(drawer(s)), s["owner"])
        for change in (dict(counted_cash=1), dict(status="open"), dict(variance_status="approved")):
            refused(lambda: drawers.update(**change))


# ---------- check_books ----------
def test_check_books_finds_what_does_not_agree(salon, capsys):  # noqa: F811
    s = salon
    open_drawer(s)
    r = checkout(s, s["cashier"], [{"service_id": s["cut"].id}], [{"method": "cash", "amount": "5.000"}])
    assert r.status_code == 201
    call_command("check_books", tenant=s["t"].id)
    with tenant_context(s["t"].id):
        reverse_entry(JournalEntry.objects.get(event_type="invoice.issued"), on=timezone.localdate(), reason="from the journal screen", user=s["owner"], by_source=True)   # what the screen used to allow
        assert check_books(s["entity"]) == [{"check": "AR_CUSTOMERS", "expected": "0.000", "actual": "-5.000", "difference": "-5.000"}]
    with pytest.raises(CommandError):
        call_command("check_books", tenant=s["t"].id)


# ---------- a member of one branch ----------
def test_accounting_of_other_branches_is_closed_to_a_one_branch_member(salon):  # noqa: F811
    s, d = salon, timezone.localdate()
    with tenant_context(s["t"].id):
        m = Membership.objects.get(user=s["manager"], tenant=s["t"])
        assert m.branch_ids() == {s["b"]["HAW"].id}
        Role.objects.filter(id=m.role_id).update(permissions=[*m.role.permissions, "accounting.view", "accounting.journal.post",
                                                              "accounting.journal.reverse", "accounting.period.close"])
        rent = resolve_role(s["entity"].id, "RENT")
        mine, other, company = [finance.record_expense(entity=s["entity"], branch=b, expense_date=d, account=rent, amount="5", paid_from="accrued",
                                                       description="x", reference="", user=s["owner"]) for b in (s["b"]["HAW"], s["b"]["JAH"], None)]
        entry = {e.id: JournalEntry.objects.get(source_type="expense", source_id=str(e.id)).id for e in (mine, other, company)}
        year = FiscalYear.objects.first().id
    c, q = client_for(s["manager"], s["t"]), f"?legal_entity_id={s['entity'].id}"
    post = lambda url, body, key: c.post(f"/api/v1/accounting/{url}", body, format="json", HTTP_IDEMPOTENCY_KEY=key)  # noqa: E731
    assert {e["id"] for e in c.get(f"/api/v1/accounting/journal-entries{q}").json()} == {entry[mine.id]}
    for i, e in enumerate((other, company)):
        assert post(f"journal-entries/{entry[e.id]}/reverse", {"reason": "not mine"}, f"r{i}").status_code in (403, 422)
        assert post(f"expenses/{e.id}/cancel", {"reason": "not mine"}, f"c{i}").status_code in (403, 422)
        assert post(f"expenses/{e.id}/pay", {"paid_on": str(d), "reference": "T"}, f"p{i}").status_code in (403, 422)
    for url in (f"years/{year}/close", f"settlements{q}", f"report-versions{q}"):
        r = c.get(f"/api/v1/accounting/{url}")
        assert r.json()["error"]["code"] == "all_branches_required", (url, r.content)
    body = {"expense_date": str(d), "account_id": rent.id, "description": "x", "amount": "1", "paid_from": "accrued"}
    assert post(f"expenses{q}", body, "e1").json()["error"]["code"] == "all_branches_required"
    assert post(f"expenses{q}", {**body, "branch_id": s["b"]["HAW"].id}, "e2").status_code == 201
    assert post(f"expenses/{mine.id}/cancel", {"reason": "my own branch"}, "r9").status_code == 200
