"""Debts written off: the document, its entry, what comes back later, and every screen that says what a customer owes."""
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.db import DatabaseError, connection, transaction

from apps.accounting.models import Account, AccountRoleMapping, FiscalYear, JournalEntry
from apps.accounting.services import finance
from apps.accounting.services.posting import resolve_role
from apps.core.dates import accounting_date, business_date
from apps.customers.models import Customer
from apps.features.models import Feature, TenantFeature
from apps.finance.services import chart, reconcile, tax
from apps.pos.models import BadDebt, BadDebtBack, Invoice
from apps.pos.services import bad_debts, installments, receivables, sales
from apps.reporting import api  # noqa: F401 -- fills the list of reports
from apps.reporting.core import REPORTS, Ctx
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Membership
from tests.conftest import add_member
from tests.test_accounting_review_fixes import clock  # noqa: F401 -- fixture
from tests.test_concurrency import run_parallel
from tests.test_features import make_shop
from tests.test_retail_products import balance, code, product, sell, shop  # noqa: F401 -- fixture
from tests.test_retail_stock import client_for

API = "/api/v1/"


def switch(t, on=True, name="bad_debts"):
    TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code=name), defaults={"enabled": on})


@pytest.fixture
def debt(shop):  # noqa: F811
    """A sale of 25 at a cost of 10, with 10 paid."""
    t, owner, branch = shop
    switch(t)
    switch(t, name="credit_limits")
    who = Customer.objects.create(full_name="Debtor", phone="96555512345")
    p = product(owner, price="25.000", qty=10, cost="10.000", branch=branch)
    inv = sell(t, owner, branch, [{"product_id": p.id, "qty": D(1)}], pay=D(10), customer_id=who.id)
    return t, owner, branch, who, inv


def books(e):
    assert [x for x in reconcile.check(e) if x["check"] != "INVENTORY_RETAIL"] == []      # the shelf was filled without a document


def agree(who, inv, owed):
    """The invoice, the account, its ages, the statement, the report and the ledger all say the same."""
    owed = D(owed)
    s = receivables.summary(who)
    today = business_date()
    st = receivables.statement(who, today - timedelta(days=800), today + timedelta(days=1))
    rows = REPORTS["receivables"].fn(Ctx(today, today, cost=True), "").rows
    assert sales.invoice_state(inv)["balance"] == owed
    assert (D(s["owed"]), sum(D(x) for x in s["aging"].values()), D(st["closing"]), sum(r["amount"] for r in rows), balance("AR_CUSTOMERS")) == (owed,) * 5
    books(inv.legal_entity)


def lost(e):
    return finance.balance_of(e.id, resolve_role(e.id, chart.role_or(e.id, "BAD_DEBTS", "OTHER_EXPENSES")))


def refused(name, fn):
    with pytest.raises(Exception) as x, transaction.atomic():
        fn()
    assert x.value.code == name


def test_write_off_all_that_is_left(debt):
    t, owner, branch, who, inv = debt
    today = accounting_date()
    before = finance.profit_summary(today, today)
    doc = bad_debts.write_off(inv, amount="15", reason="left the country", user=owner)
    je = JournalEntry.objects.get(source_type="pos.bad_debt", source_id=str(doc.id))
    assert [(x.debit, x.credit, x.branch_id) for x in je.lines.order_by("line_no")] == [(D(15), 0, branch.id), (0, D(15), branch.id)]
    agree(who, inv, "0")
    after = finance.profit_summary(today, today)
    assert {k for k in before if before[k] != after[k]} <= {"expenses", "profit"} and before != after
    assert (balance("PRODUCT_REVENUE"), balance("COGS_PRODUCTS"), lost(inv.legal_entity)) == (D(-25), D(10), D(15))
    assert receivables.summary(who)["written_off"] == "15.000"


def test_part_and_limits(debt):
    t, owner, branch, who, inv = debt
    refused("bad_debt_more_than_owed", lambda: bad_debts.write_off(inv, amount="15.001", reason="x", user=owner))
    refused("payment_empty", lambda: bad_debts.write_off(inv, amount="0", reason="x", user=owner))
    refused("reason_required", lambda: bad_debts.write_off(inv, amount="1", reason="  ", user=owner))
    bad_debts.write_off(inv, amount="6", reason="agreed", user=owner)
    agree(who, inv, "9")
    refused("bad_debt_more_than_owed", lambda: bad_debts.write_off(inv, amount="9.001", reason="x", user=owner))
    sales.collect(inv, [sales.PaymentIn("cash", D(9))], user=owner)
    agree(who, inv, "0")
    assert lost(inv.legal_entity) == D(6)


def test_a_sale_without_a_customer_is_refused(shop):  # noqa: F811
    t, owner, branch = shop
    switch(t)
    inv = sell(t, owner, branch, [{"product_id": product(owner, qty=5, branch=branch).id, "qty": D(1)}])
    refused("bad_debt_no_customer", lambda: bad_debts.write_off(inv, amount="0.100", reason="x", user=owner))


def test_money_that_comes_later(debt):
    t, owner, branch, who, inv = debt
    bad_debts.write_off(inv, amount="12", reason="closed shop", user=owner)
    refused("overpayment", lambda: sales.collect(inv, [sales.PaymentIn("cash", D(5))], user=owner))       # never by accident
    refused("overpayment", lambda: sales.collect(inv, [sales.PaymentIn("cash", D("15.001"))], user=owner, recover=True))
    sales.collect(inv, [sales.PaymentIn("cash", D(2)), sales.PaymentIn("cash", D(6))], user=owner, recover=True)      # 3 is still owed, 5 was written off
    assert [(b.kind, b.amount) for b in BadDebtBack.objects.all()] == [("recovered", D(5))]
    assert lost(inv.legal_entity) == D(7)
    agree(who, inv, "0")
    assert not sales.fully_paid(inv)
    sales.collect(inv, [sales.PaymentIn("cash", D(7))], user=owner, recover=True)
    assert lost(inv.legal_entity) == 0 and sales.fully_paid(inv)
    agree(who, inv, "0")


def test_money_after_the_year_was_closed(debt, clock):  # noqa: F811
    t, owner, branch, who, inv = debt
    e, y = inv.legal_entity, accounting_date().year
    bad_debts.write_off(inv, amount="15", reason="gone", user=owner)
    sales.close_session(sales.open_session_for(branch.id), D(10), user=owner)
    fy = FiscalYear.objects.get(legal_entity=e, start_date__year=y)
    clock(y + 1, 1, 5, 12, 0)
    finance.close_year(fy, owner, reason="the shelf of this test has no purchase document")
    sales.open_session(branch, "10", owner)
    sales.collect(inv, [sales.PaymentIn("cash", D(5))], user=owner, recover=True)
    je = JournalEntry.objects.get(source_type="pos.bad_debt_back")
    assert je.entry_date.year == y + 1 and lost(e) == D(-5)
    agree(who, inv, "0")


def test_goods_that_come_back(debt):
    t, owner, branch, who, inv = debt
    bad_debts.write_off(inv, amount="15", reason="gone", user=owner)
    ln = inv.lines.get()
    sales.credit_note(inv, lines=[(ln.id, D(20))], reason="back", refund=None, user=owner)
    assert BadDebtBack.objects.get().kind == "returned" and sales.owed_to_customer(inv) == D(5)          # paid 10 for what is worth 5 now
    assert lost(inv.legal_entity) == 0 and balance("AR_CUSTOMERS") == D(-5)
    books(inv.legal_entity)


def test_part_recovered_then_goods_come_back(debt):
    t, owner, branch, who, inv = debt
    bad_debts.write_off(inv, amount="15", reason="gone", user=owner)
    sales.collect(inv, [sales.PaymentIn("cash", D(5))], user=owner, recover=True)
    refused("refund_more_than_owed", lambda: sales.give_back(inv, method="cash", amount=D(5), user=owner))      # money goes back only for goods that came back
    sales.credit_note(inv, lines=[(inv.lines.get().id, D(12))], reason="back", refund=None, user=owner)
    assert (sales.owed_to_customer(inv), lost(inv.legal_entity), balance("AR_CUSTOMERS")) == (D(2), 0, D(-2))      # paid 15, kept 13
    books(inv.legal_entity)


def test_a_small_return_only_lowers_the_write_off(debt):
    t, owner, branch, who, inv = debt
    bad_debts.write_off(inv, amount="15", reason="gone", user=owner)
    sales.credit_note(inv, lines=[(inv.lines.get().id, D(4))], reason="back", refund=None, user=owner)
    assert sales.owed_to_customer(inv) == 0 and lost(inv.legal_entity) == D(11)
    agree(who, inv, "0")


def test_cancel_a_mistake(debt):
    t, owner, branch, who, inv = debt
    doc = bad_debts.write_off(inv, amount="15", reason="gone", user=owner)
    refused("reason_required", lambda: bad_debts.cancel(doc, reason=" ", user=owner))
    bad_debts.cancel(doc, reason="wrong customer", user=owner)
    assert lost(inv.legal_entity) == 0
    agree(who, inv, "15")
    refused("bad_debt_cancelled", lambda: bad_debts.cancel(doc, reason="again", user=owner))
    second = bad_debts.write_off(inv, amount="15", reason="gone", user=owner)
    sales.collect(inv, [sales.PaymentIn("cash", D(1))], user=owner, recover=True)
    refused("bad_debt_has_recovery", lambda: bad_debts.cancel(second, reason="late", user=owner))
    agree(who, inv, "0")


def test_two_branches(debt):
    t, owner, branch, who, inv = debt
    other = Branch.objects.create(legal_entity=branch.legal_entity, name_ar="الثاني", code="SEC", business_type="retail")
    sales.open_session(other, "0", owner)
    bad_debts.write_off(inv, amount="15", reason="gone", user=owner)
    sales.collect(inv, [sales.PaymentIn("cash", D(5))], user=owner, branch_id=other.id, recover=True)
    assert {x.branch_id for x in JournalEntry.objects.get(source_type="pos.bad_debt_back").lines.all()} == {branch.id}
    agree(who, inv, "0")
    assert [r["lost"] for r in REPORTS["bad_debts"].fn(Ctx(business_date(), business_date(), branch_ids={other.id}, cost=True), "").rows] == []


def test_tax_is_not_reduced(shop):  # noqa: F811
    t, owner, branch = shop
    switch(t)
    e = branch.legal_entity
    tax.register(e, number="TRN-1", starts_on=accounting_date(), default={"code": "VAT", "name_ar": "ضريبة", "percent": "10"}, user=owner)
    who = Customer.objects.create(full_name="Debtor", phone="96555512345")
    p = product(owner, price="11.000", qty=5, branch=branch)
    inv = sell(t, owner, branch, [{"product_id": p.id, "qty": D(1)}], pay=D(0), customer_id=who.id)
    bad_debts.write_off(inv, amount="11", reason="gone", user=owner)
    assert balance("TAX_OUTPUT") == D(-1) and lost(e) == D(11)
    agree(who, inv, "0")


def test_the_account_it_goes_to(debt):
    t, owner, branch, who, inv = debt
    e = inv.legal_entity
    old = Account.objects.create(legal_entity=e, code="5315", name_ar="ديون معدومة", name_en="Bad debts", type="expense", parent=Account.objects.get(legal_entity=e, code="5"))
    AccountRoleMapping.objects.filter(legal_entity=e, role="BAD_DEBTS").delete()
    first = bad_debts.write_off(inv, amount="5", reason="a", user=owner)
    assert finance.balance_of(e.id, resolve_role(e.id, "OTHER_EXPENSES")) == D(5)
    chart.apply_template(e, "food", owner)
    assert resolve_role(e.id, "BAD_DEBTS") == old and Account.objects.filter(legal_entity=e, name_en="Bad debts").count() == 1
    bad_debts.write_off(inv, amount="4", reason="b", user=owner)
    assert finance.balance_of(e.id, old) == D(4)
    sales.collect(inv, [sales.PaymentIn("cash", D(11))], user=owner, recover=True)       # 6 owed, then 5 of the first: back to where it went
    assert bad_debts.left(first) == 0 and finance.balance_of(e.id, resolve_role(e.id, "OTHER_EXPENSES")) == 0 and finance.balance_of(e.id, old) == D(4)
    agree(who, inv, "0")


def test_never_edited(debt):
    t, owner, branch, who, inv = debt
    doc = bad_debts.write_off(inv, amount="15", reason="gone", user=owner)
    for sql in ("UPDATE pos_baddebt SET amount = 1 WHERE id = %s", "DELETE FROM pos_baddebt WHERE id = %s"):
        with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as c:
            c.execute(sql, [doc.id])


def test_installments_and_statement_and_report(debt):
    t, owner, branch, who, inv = debt
    plan = installments.create_plan(inv, user=owner, parts=3, first_due=business_date())
    doc = bad_debts.write_off(inv, amount="15", reason="gone", user=owner)
    assert installments.plan_out(plan)["left"] == "0.000"
    sales.collect(inv, [sales.PaymentIn("cash", D(5))], user=owner, recover=True)
    today = business_date()
    rows = receivables.statement(who, today, today)["rows"]
    assert {"bad_debt", "bad_debt_recovered"} <= {r["kind"] for r in rows}
    r = REPORTS["bad_debts"].fn(Ctx(today, today, cost=True), "")
    assert [(x["number"], x["lost"], x["back"]) for x in r.rows] == [(doc.number, D(15), 0), (doc.number, 0, D(5))]


def test_a_written_off_plan_is_not_shown_as_paid(debt):
    t, owner, branch, who, inv = debt
    plan = installments.create_plan(inv, user=owner, parts=3, first_due=business_date())

    def rows():
        return [(x["paid"], x["left"], x["written_off"], x["status"]) for x in installments.plan_out(plan)["items"]]
    sales.collect(inv, [sales.PaymentIn("cash", D(3))], user=owner)
    bad_debts.write_off(inv, amount="8", reason="agreed", user=owner)       # 3 paid, 4 owed, 8 lost
    assert rows() == [("3.000", "2.000", "0.000", "partial"), ("0.000", "2.000", "3.000", "due"), ("0.000", "0.000", "5.000", "written_off")]
    bad_debts.write_off(inv, amount="4", reason="gone", user=owner)
    out = installments.plan_out(plan)
    assert (out["next"], out["left"], out["written_off"]) == (None, "0.000", "12.000") and [r[3] for r in rows()] == ["written_off"] * 3
    sales.collect(inv, [sales.PaymentIn("cash", D(2))], user=owner, recover=True)
    assert rows()[0] == ("5.000", "0.000", "0.000", "paid")


def test_a_plan_made_after_a_write_off_counts_its_own_money(debt):
    t, owner, branch, who, inv = debt
    bad_debts.write_off(inv, amount="6", reason="agreed", user=owner)
    plan = installments.create_plan(inv, user=owner, parts=3, first_due=business_date())
    sales.collect(inv, [sales.PaymentIn("cash", D(3))], user=owner)
    out = installments.plan_out(plan)
    assert (out["left"], out["written_off"]) == ("6.000", "0.000") and [x["status"] for x in out["items"]] == ["paid", "due", "due"]


def test_the_account_stays_while_a_debt_is_written_off(debt):
    from apps.customers.services import erase
    t, owner, branch, who, inv = debt
    bad_debts.write_off(inv, amount="15", reason="gone", user=owner)
    refused("account_has_debt", lambda: erase.erase(who))
    sales.collect(inv, [sales.PaymentIn("cash", D(15))], user=owner, recover=True)
    erase.erase(who)
    who.refresh_from_db()
    assert not who.is_active


def test_api_permission_feature_and_company(debt):
    t, owner, branch, who, inv = debt
    path, body = f"{API}pos/invoices/{inv.id}/bad-debts", {"amount": "15.000", "reason": "gone"}
    till = client_for(add_member(t, "cash@x.test", "cashier", branch=branch), t)
    assert till.post(path, body).status_code == 403
    c = client_for(owner, t)
    switch(t, False)
    assert code(c.post(path, body)) == "feature_disabled" and not BadDebt.objects.exists()
    switch(t)
    r = c.post(path, body)
    assert r.status_code == 201 and r.json()["state"]["written_off"] == "15.000" and r.json()["bad_debts"][0]["can_cancel"]
    doc = r.json()["bad_debts"][0]["id"]
    switch(t, False)
    assert till.post(f"{API}pos/bad-debts/{doc}/cancel", {"reason": "x"}).status_code == 403
    assert c.post(f"{API}pos/bad-debts/{doc}/cancel", {"reason": "mistake"}).status_code == 201
    pay = {"payments": [{"method": "cash", "amount": "15.000"}]}
    assert c.post(f"{API}pos/invoices/{inv.id}/payments", pay).json()["state"]["balance"] == "0.000"
    t2 = make_shop("other@shop.test", name="Other")
    other = client_for(Membership.objects.get(tenant=t2).user, t2)
    assert other.post(f"{API}pos/bad-debts/{doc}/cancel", {"reason": "x"}).status_code == 404


@pytest.mark.django_db(transaction=True)
def test_payment_and_write_off_at_once_take_the_balance_once():
    t = make_shop("race@shop.test")
    with tenant_context(t.id):
        switch(t)
        m = Membership.objects.get(tenant=t)
        branch = Branch.objects.get()
        who = Customer.objects.create(full_name="Debtor", phone="96555512345")
        inv = sell(t, m.user, branch, [{"product_id": product(m.user, price="25.000", qty=5, branch=branch).id, "qty": D(1)}], pay=D(10), customer_id=who.id)

    def go(i):
        with tenant_context(t.id):
            if i:
                return bad_debts.write_off(inv, amount="15", reason="gone", user=m.user)
            return sales.collect(Invoice.objects.get(id=inv.id), [sales.PaymentIn("cash", D(15))], user=m.user)
    done, errors = run_parallel(2, go)
    assert len(done) == 1 and errors[0].code in {"overpayment", "bad_debt_more_than_owed"}
    with tenant_context(t.id):
        assert sales.invoice_state(inv)["balance"] == 0
        books(branch.legal_entity)
