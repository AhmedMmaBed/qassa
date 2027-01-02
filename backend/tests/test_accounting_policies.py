"""The company's accounting policies: a choice reaches only what it says, from its first day; the sheet is approved by the company itself."""
from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from django.db import DatabaseError, connection, transaction
from rest_framework.test import APIClient

from apps.accounting.models import FiscalPeriod, JournalEntry, XbrlMapping
from apps.accounting.services import closing, deferred, finance, xbrl
from apps.accounting.services.integrity import check_books
from apps.accounting.services.ledger import create_fiscal_year
from apps.accounting.services.posting import Line, post_entry, resolve_role, reverse_entry
from apps.audit.models import AuditLog
from apps.booking.models import Appointment
from apps.booking.services.appointments import set_status
from apps.core.dates import accounting_date
from apps.finance import policy_text
from apps.finance.models import AccountingPolicy, PolicyApproval
from apps.finance.services import chart, policies
from apps.identity.models import User
from apps.inventory.services import purchasing
from apps.payments.models import OnlinePayment
from apps.reporting.core import REPORTS, Ctx
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, LegalEntity
from tests.conftest import add_member
from tests.test_accounting_review_fixes import clock  # noqa: F401 -- fixture
from tests.test_bad_debts import switch
from tests.test_concurrency import run_parallel
from tests.test_features import make_shop
from tests.test_klickpay import _app_booking, kpr  # noqa: F401 -- fixture
from tests.test_phase3_operations import salon  # noqa: F401 -- fixture
from tests.test_retail_products import balance, code, product, shop  # noqa: F401 -- fixture
from tests.test_retail_stock import client_for

URL = "/api/v1/accounting/policies"
DAY = timedelta(days=1)


def today():
    return accounting_date()


class Books:
    def __init__(self, t, user, entity):
        self.t, self.e, self.api, self.n = t, entity, client_for(user, t), 0

    def get(self, path="", **q):
        return self.api.get(f"{URL}{path}", {"legal_entity_id": self.e.id, **q})

    def post(self, path="", key=None, **body):
        return self.api.post(f"{URL}{path}?legal_entity_id={self.e.id}", body, format="json", HTTP_IDEMPOTENCY_KEY=key or self._next())

    def choose(self, value="all", on=None, key="inventory_losses", reason="قرار المحاسب", idem=None):
        return self.api.post(f"{URL}?legal_entity_id={self.e.id}", {"key": key, "value": value, "valid_from": str(on or today()), "reason": reason},
                             format="json", HTTP_IDEMPOTENCY_KEY=idem or self._next())

    def _next(self):
        self.n += 1
        return f"{id(self)}-{self.n}"

    def approve(self, **kw):
        body = {"seen": self.get().json()["seen"], "name": "سارة", "capacity": "company", **kw}
        return self.post("/approvals", **body)


@pytest.fixture
def b(shop):  # noqa: F811
    t, owner, branch = shop
    switch(t, name="accounting_policies")
    return Books(t, owner, branch.legal_entity)


def lose(e, on=None, damaged="4", expired="3", counted="2"):
    """Stock lost in three ways, beside a sale of 100 that cost 40."""
    chart.apply_template(e, "retail", User.objects.get(email="owner@shop.test"))
    total = sum(map(D, (damaged, expired, counted)))
    post_entry(legal_entity_id=e.id, entry_date=on or today(), kind="auto", lines=[
        Line("CASH_DRAWER", debit=D(100)), Line("PRODUCT_REVENUE", credit=D(100)), Line("COGS_PRODUCTS", debit=D(40)), Line("INVENTORY_LOSSES", debit=D(damaged)),
        Line("EXPIRY_LOSSES", debit=D(expired)), Line("COUNT_DIFFERENCES", debit=D(counted)), Line("INVENTORY_RETAIL", credit=D(40) + total)])


def gross(e, a=None, z=None):
    """Gross profit wherever it is shown; they must agree."""
    a, z = a or today(), z or today()
    s, p = finance.income_statement(e, a, z), finance.profit_summary(a, z)["profit"]
    r = REPORTS["profit_net"].fn(Ctx(a, z, cost=True), "").totals
    spent = REPORTS["expenses"].fn(Ctx(a, z, cost=True), "").totals["amount"]
    assert D(s["gross_profit"]) == D(p["gross"]) == r["gross"] and D(s["net_profit"]) == D(p["net"]) == r["net"] == D(51)
    assert D(s["gross_profit"]) - spent == 51 and REPORTS["cogs"].fn(Ctx(a, z, cost=True), "").totals["cost"] == 100 - r["gross"]
    return r["gross"]


def cost_on_form(e):
    tags = xbrl.mapping(e.id, today())
    return [tags[resolve_role(e.id, r).id] for r in ("COGS_PRODUCTS", "COUNT_DIFFERENCES", "INVENTORY_LOSSES", "EXPIRY_LOSSES")]


COST, GENERAL = "ifrs-full:CostOfSales", "ifrs-full:GeneralAndAdministrativeExpense"


# ---------- what a choice does ----------
def test_without_a_choice_nothing_changes(b):
    lose(b.e)
    assert gross(b.e) == 58
    assert cost_on_form(b.e) == [COST, None, COST, None]          # as it was before there were choices
    assert policies.value(b.e.id, "kept_deposit", today()) == "other_income" and not AccountingPolicy.objects.exists()


def test_stock_losses_move_into_cost_of_sales(b):
    lose(b.e)
    entries = JournalEntry.objects.count()
    assert b.choose().status_code == 201
    assert gross(b.e) == 51 and cost_on_form(b.e) == [COST] * 4
    assert JournalEntry.objects.count() == entries                # presentation only
    assert b.choose("count_only").status_code == 201              # chosen by mistake: replaced the same day
    assert gross(b.e) == 58 and cost_on_form(b.e) == [COST, COST, GENERAL, GENERAL]


def test_goods_lost_in_transit_are_a_stock_loss_with_or_without_an_account_of_their_own(b):
    owner, branch = User.objects.get(email="owner@shop.test"), Branch.objects.first()
    p = product(owner, qty=10, cost="2.000", branch=branch)
    b.choose()

    def lost():
        purchasing.adjust(branch=branch, product_id=p.id, qty_delta=-1, reason="on the road", user=owner, cause="shrinkage", role="TRANSIT_LOSSES")
        chosen = {c["id"]: c["ok"] for c in xbrl.report(b.e, today())["checks"]}["COST_OF_SALES_AS_CHOSEN"]
        return finance.income_statement(b.e, today(), today())["gross_profit"], REPORTS["cogs"].fn(Ctx(today(), today(), cost=True), "").totals["cost"], chosen
    assert lost() == ("-2.000", 2, True)                          # no account of its own yet: with the other losses
    chart.apply_template(b.e, "electronics", owner)
    assert lost() == ("-4.000", 4, True) and balance("TRANSIT_LOSSES") == 2
    assert xbrl.mapping(b.e.id, today())[resolve_role(b.e.id, "TRANSIT_LOSSES").id] == COST
    purchasing.adjust(branch=branch, product_id=p.id, qty_delta=-1, reason="replaced", user=owner, cause="damaged", role="WARRANTY_COSTS")
    assert finance.income_statement(b.e, today(), today())["gross_profit"] == "-4.000"      # a promise to the customer, not a loss of stock
    b.choose("count_only")
    assert finance.income_statement(b.e, today(), today())["gross_profit"] == "0.000"


def test_a_statement_follows_the_choice_of_its_last_day(b):
    if today().month == 12 and today().day > 28:
        create_fiscal_year(b.e, today().year + 1)
    first = today()
    lose(b.e)
    assert b.choose(on=first + DAY).status_code == 201
    assert gross(b.e) == 58
    assert gross(b.e, first, first + DAY) == 51                    # the whole period, also its days before the choice
    r = REPORTS["expenses"].fn(Ctx(first + DAY, first + DAY, cost=True), "previous")
    assert {x["code"] for x in r.rows}.isdisjoint({"5103", "5104", "5105"})       # the period beside it is shown the same way


def test_kept_deposits_go_where_the_company_chose(salon, kpr):  # noqa: F811
    _, _, booked, _ = _app_booking(salon, kpr)
    owner = salon["owner"]
    with tenant_context(salon["t"].id):
        first = Appointment.objects.get(id=booked["id"])
        e = first.branch.legal_entity

        def no_show(ref):
            a = Appointment.objects.create(branch=first.branch, customer=first.customer, beneficiary=first.beneficiary, starts_at=first.starts_at, ends_at=first.ends_at,
                                           business_date=first.business_date, source="online", deposit_amount="5", deposit_status="paid")
            OnlinePayment.objects.create(reference=ref, purpose="deposit", appointment=a, amount="5", status="paid", gateway_id=ref)
            post_entry(legal_entity_id=e.id, entry_date=today(), kind="auto", lines=[Line("GATEWAY_CLEARING", debit=D(5)), Line("CUSTOMER_DEPOSITS", credit=D(5))])
            set_status(a, "no_show", reason="لم يحضر")
        no_show("K1")
        assert (balance("OTHER_INCOME"), balance("SERVICE_REVENUE")) == (-5, 0)
        policies.choose(e, key="kept_deposit", value="service_revenue", valid_from=today(), reason="قرار المحاسب", user=owner)
        no_show("K2")
        assert (balance("OTHER_INCOME"), balance("SERVICE_REVENUE"), balance("CUSTOMER_DEPOSITS")) == (-5, -5, 0)
        moved = deferred.report(e, today(), today())["deposits"]
        assert (moved["kept"], moved["other"]) == ("10.000", "10.000")          # both found; the test's own receipts are "other"


def test_undoing_an_entry_keeps_its_accounts(b):
    je = post_entry(legal_entity_id=b.e.id, entry_date=today(), kind="auto", source_type="payments.deposit", source_id="7:kept", event_type="deposit.forfeited",
                    lines=[Line("CUSTOMER_DEPOSITS", debit=D(5)), Line("OTHER_INCOME", credit=D(5))])
    b.choose("service_revenue", key="kept_deposit")
    reverse_entry(je, on=today(), user=User.objects.get(email="owner@shop.test"), reason="x", by_source=True)
    assert balance("OTHER_INCOME") == 0 == balance("SERVICE_REVENUE")


# ---------- choosing ----------
def test_what_a_choice_needs(b):
    assert code(b.choose(on=today() - DAY)) == "policy_date_past"
    assert code(b.choose("everything")) == "policy_unknown" == code(b.choose(key="average_cost"))
    assert b.choose(reason=" ").status_code == 400
    assert b.choose(idem="one").status_code == 201 == b.choose(idem="one").status_code
    assert AccountingPolicy.objects.count() == 1
    assert code(b.choose()) == "policy_same"
    FiscalPeriod.objects.filter(legal_entity=b.e, start_date__lte=today(), end_date__gte=today()).update(status="closed")
    assert code(b.choose("count_only")) == "policy_date_closed"
    assert AuditLog.objects.filter(action="accounting.policy_chosen").count() == 1


def test_only_a_choice_that_has_not_begun_is_withdrawn(b):
    b.choose(on=today() + DAY)
    p = b.get().json()["history"][0]
    assert p["can_withdraw"]
    r = b.post(f"/{p['id']}/withdraw", reason="غلط")
    assert r.status_code == 201 and r.json()["sheet"]["choices"][0]["next"] == []
    assert policies.value(b.e.id, "inventory_losses", today() + DAY) == "count_only"
    assert code(b.post(f"/{p['id']}/withdraw", reason="غلط")) == "policy_withdrawn" == code(b.post(f"/{r.json()['history'][0]['id']}/withdraw", reason="غلط"))
    b.choose()
    assert code(b.post(f"/{b.get().json()['history'][0]['id']}/withdraw", reason="غلط")) == "policy_started"


def test_each_legal_entity_has_its_own(b):
    other = LegalEntity.objects.create(name_ar="أخرى", name_en="Other")
    b.choose()
    assert policies.value(other.id, "inventory_losses", today()) == "count_only"
    assert policies.state(other)["state"] == "never" and policies.sheet(other)["choices"][0]["since"] is None


# ---------- approval ----------
def test_approve_change_approve_again(b):
    assert b.get().json()["state"] == "never"
    r = b.approve()
    assert r.status_code == 201 and r.json()["state"] == "approved"
    a = b.get(f"/approvals/{r.json()['approvals'][0]['id']}").json()
    assert a["intact"] and a["sheet"]["choices"][0]["value"] == "count_only" and len(a["sheet"]["facts"]) == len(policy_text.FACTS)
    b.choose()
    d = b.get().json()
    assert d["state"] == "changed" and [c["code"] for c in d["changes"]] == ["inventory_losses"] and d["changes"][0]["was"][1] == "Only count differences are in cost of sales"
    assert b.approve(remarks=[{"code": "estimate_points", "agree": False, "note": "نحتاج التزامًا"}, {"code": "estimate_warranty", "agree": True}]).json()["state"] == "remarks"
    assert PolicyApproval.objects.first().remarks == [{"code": "estimate_points", "agree": False, "note": "نحتاج التزامًا"}]
    assert b.get(f"/approvals/{a['id']}").json() == a


def test_approving_in_advance_covers_the_day_it_begins(b):
    b.choose(on=today() + DAY)
    b.approve()
    old = PolicyApproval.objects.get().sheet
    later = policies.sheet(b.e)
    c = later["choices"][0]
    c["value"], c["since"], c["next"] = "all", c["next"][0][0], []       # the sheet as it reads the day after
    day = accounting_date() + DAY
    with pytest.MonkeyPatch.context() as m:
        m.setattr(policies, "accounting_date", lambda *a: day)
        assert policies.changes(old, later) == []
    assert policies.state(b.e)["state"] == "approved"


def test_new_wording_is_a_change(b, monkeypatch):
    b.approve()
    monkeypatch.setitem(policy_text.FACTS, "store_credit", ("نص جديد", "New text"))
    monkeypatch.setitem(policy_text.FACTS, "another", ("سطر", "Line"))
    s = policies.state(b.e)
    assert s["state"] == "changed" and {c["code"]: c["now"] for c in s["changes"]} == {"store_credit": ["نص جديد", "New text"], "another": ["سطر", "Line"]}


def test_what_an_approval_needs(b):
    seen = b.get().json()["seen"]
    b.choose()
    assert code(b.approve(seen=seen)) == "policy_sheet_changed"
    assert code(b.approve(capacity="licensed")) == "policy_licence_required"
    assert code(b.approve(remarks=[{"code": "estimate_points", "agree": False}])) == "policy_note_required"
    assert code(b.approve(remarks=[{"code": "nothing", "agree": False, "note": "x"}])) == "policy_unknown"
    assert b.approve(name=" ").status_code == 400 and b.approve(capacity="ministry").status_code == 400
    assert not PolicyApproval.objects.exists()
    assert b.approve(capacity="licensed", licence="A-12").status_code == 201 == b.approve(capacity="owner").status_code


# ---------- who ----------
def test_who_may_do_what(b):
    branch = Branch.objects.get()
    acc = Books(b.t, add_member(b.t, "acc@shop.test", "accountant"), b.e)
    assert acc.get().json()["may"] == {"estimate": True, "choose": False, "approve": True, "as_owner": False}
    assert acc.choose().status_code == 403 and code(acc.approve(capacity="owner")) == "policy_owner_only" and acc.approve().status_code == 201
    ops = Books(b.t, add_member(b.t, "ops@shop.test", "operations_manager"), b.e)
    assert ops.choose().status_code == 403 == ops.post("/approvals", seen="x", name="x", capacity="company").status_code
    till = Books(b.t, add_member(b.t, "till@shop.test", "cashier"), b.e)
    assert till.get().status_code == 403
    one = Books(b.t, add_member(b.t, "one@shop.test", "finance_manager", branch=branch), b.e)
    assert code(one.get()) == code(one.choose()) == "all_branches_required"
    assert APIClient().get(URL, HTTP_X_TENANT=str(b.t.id)).status_code in (401, 403)


def test_another_company_sees_and_changes_nothing(b):
    b.choose(on=today() + DAY)
    b.approve()
    p, a = AccountingPolicy.objects.get().id, PolicyApproval.objects.get().id
    assert b.get(f"/approvals/{a}").status_code == 200
    t2 = make_shop("owner@other.test", name="Other")
    with tenant_context(t2.id):
        e2 = LegalEntity.objects.get()
    switch(t2, name="accounting_policies")
    them = Books(t2, User.objects.get(email="owner@other.test"), e2)
    assert them.get().json()["history"] == [] and them.get(f"/approvals/{a}").status_code == 404 and them.post(f"/{p}/withdraw", reason="x").status_code == 404
    assert them.api.get(URL, {"legal_entity_id": b.e.id}).status_code == 404
    with tenant_context(b.t.id):
        assert AccountingPolicy.objects.count() == 1 and policies.state(b.e)["state"] == "approved"


def test_the_platform_never_answers_for_a_company(b):
    from apps.platform.api.console import start_access
    u = User.objects.create_user("books@qassa.test", "Ops-Pass-2026!!", is_platform_accountant=True, mfa_required=True)
    start_access(u, b.t, "مراجعة الحسابات مع العميل", "books", 60)
    them = Books(b.t, u, b.e)
    assert them.get().json()["may"] == {"estimate": False, "choose": False, "approve": False, "as_owner": False}
    assert them.choose().status_code == 403 == them.approve().status_code
    inside = add_member(b.t, "both@shop.test", "finance_manager")            # also when a member of the platform is a member of the company
    User.objects.filter(id=inside.id).update(is_platform_staff=True)
    both = Books(b.t, User.objects.get(id=inside.id), b.e)
    assert both.choose().status_code == 403 == both.approve().status_code
    assert not AccountingPolicy.objects.exists() and not PolicyApproval.objects.exists()


def test_off_until_the_company_has_it(b):
    switch(b.t, False, "accounting_policies")
    assert b.get().status_code == 403 and b.choose().status_code == 403
    assert "policies" not in b.api.get("/api/v1/accounting/income-statement", {"legal_entity_id": b.e.id, "from": today(), "to": today()}).json()
    p = FiscalPeriod.objects.filter(legal_entity=b.e, start_date__lte=today()).order_by("-start_date").first()
    assert not [f for f in closing.checklist(p, year=True) if f["code"].startswith("policies_")]


def test_a_choice_goes_on_and_is_named_after_the_feature_is_off(b):
    def statement(path, **q):
        return b.api.get(f"/api/v1/accounting/{path}", {"legal_entity_id": b.e.id, **q}).json()
    lose(b.e)
    period = {"from": today(), "to": today()}
    assert "policy_choices" not in statement("income-statement", **period)
    b.choose()
    switch(b.t, False, "accounting_policies")
    named = [{"name": ["خسائر المخزون في قائمة الدخل", "Stock losses in the income statement"], "value": ["كل خسائر المخزون ضمن تكلفة المبيعات", "All stock losses are in cost of sales"]}]
    s = statement("income-statement", **period)
    assert gross(b.e) == 51 and s["policy_choices"] == named == statement("xbrl", year_end=today())["policy_choices"] and "policies" not in s
    r = b.api.post(f"/api/v1/accounting/report-versions?legal_entity_id={b.e.id}", {"kind": "income_statement", "params": {k: str(v) for k, v in period.items()}}, format="json")
    assert b.api.get(f"/api/v1/accounting/report-versions/{r.json()['id']}").json()["data"]["policy_choices"] == named
    before = {"from": today() - DAY, "to": today() - DAY}
    assert "policy_choices" not in statement("income-statement", **before) and "policy_choices" not in statement("balance-sheet", as_of=today())


def test_the_form_says_when_a_mapping_by_hand_disagrees(b):
    def check():
        return {c["id"]: c for c in xbrl.report(b.e, today())["checks"]}.get("COST_OF_SALES_AS_CHOSEN")
    lose(b.e)
    assert check() is None                                        # nothing chosen: nothing to compare with
    b.choose()
    assert check()["ok"]
    lost = resolve_role(b.e.id, "INVENTORY_LOSSES")
    XbrlMapping.objects.create(legal_entity=b.e, account=lost, tag=GENERAL)
    assert not check()["ok"] and check()["values"] == [f"{lost.code} {lost.name_ar}"]
    b.choose("count_only")
    assert check()["ok"]


# ---------- the database, the statements and closing ----------
def test_nothing_is_edited_or_deleted(b):
    b.choose()
    b.approve()
    for table in ("finance_accountingpolicy", "finance_policyapproval"):
        for q in (f"UPDATE {table} SET created_at = now()", f"DELETE FROM {table}"):
            with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as c:
                c.execute(q)


def test_statements_and_closing_say_so(b):
    period = FiscalPeriod.objects.get(legal_entity=b.e, start_date__lte=today(), end_date__gte=today())

    def level(year):
        return [(f["code"], f["level"]) for f in closing.checklist(period, year=year) if f["code"].startswith("policies_")]

    def line(path, **q):
        return b.api.get(f"/api/v1/accounting/{path}", {"legal_entity_id": b.e.id, **q}).json()["policies"]
    assert level(False) == [("policies_never", "info")] and level(True) == [("policies_never", "reason")]
    assert line("income-statement", **{"from": today(), "to": today()})["state"] == "never"
    b.approve()
    User.objects.filter(email="owner@shop.test").update(full_name="")
    assert line("balance-sheet", as_of=today())["by"] == ""       # no name: not the email, a statement leaves the company
    User.objects.filter(email="owner@shop.test").update(full_name="منى")
    assert level(False) == [] == level(True)
    want = {"state": "approved", "name": "سارة", "capacity": "company", "on": str(today()), "by": "منى"}
    assert line("balance-sheet", as_of=today()) == want == line("xbrl", year_end=today()) == line("income-statement", **{"from": today(), "to": today()})
    r = b.api.post(f"/api/v1/accounting/report-versions?legal_entity_id={b.e.id}", {"kind": "balance_sheet", "params": {"as_of": str(today())}}, format="json")
    assert b.api.get(f"/api/v1/accounting/report-versions/{r.json()['id']}").json()["data"]["policies"] == want
    b.choose()
    assert level(False) == [("policies_changed", "info")]


def test_a_year_closes_over_it_only_with_a_reason(b, clock):  # noqa: F811
    y = today().year
    owner = User.objects.get(email="owner@shop.test")
    lose(b.e)
    fy = FiscalPeriod.objects.filter(legal_entity=b.e, start_date=date(y, 1, 1)).get().fiscal_year
    fy.periods.update(status="closed")                       # every month was closed before
    FiscalPeriod.objects.filter(id=fy.periods.order_by("-number").first().id).update(status="open")
    clock(y + 1, 1, 5, 12)
    with pytest.raises(Exception) as x:
        finance.close_year(fy, owner)
    assert x.value.code == "period_close_needs_reason" and {c["code"] for c in x.value.details["checks"]} == {"policies_never", *policy_text.ESTIMATES}
    finance.close_year(fy, owner, reason="المحاسب يراجع الورقة هذا الأسبوع")
    assert "policies_never" in AuditLog.objects.get(action="fiscal_year.closed").data["accepted"]


@pytest.mark.django_db(transaction=True)
def test_two_at_once():
    t = make_shop()
    switch(t, name="accounting_policies")
    owner = User.objects.get(email="owner@shop.test")
    with tenant_context(t.id):
        e = LegalEntity.objects.get()
    seen = Books(t, owner, e).get().json()["seen"]

    def one(i):
        me = Books(t, owner, e)
        return (i, (me.choose(idem=f"c{i}") if i else me.post("/approvals", key="a", seen=seen, name="سارة", capacity="company")).status_code)
    got, errors = run_parallel(4, one)
    got = dict(got)
    assert errors == [] and [got[i] for i in (1, 2, 3)].count(201) == 1
    with tenant_context(t.id):
        assert AccountingPolicy.objects.count() == 1
        assert policies.state(e)["state"] == ("changed" if got[0] == 201 else "never")      # never "approved" with a choice the approver did not see
        assert check_books(e) == []
