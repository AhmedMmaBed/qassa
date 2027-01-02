"""Year-end estimates: closing a year asks for an entry or a reason for each one; the system never works out an amount."""
from datetime import date

import pytest
from django.db import DatabaseError, connection, transaction
from rest_framework.test import APIClient

from apps.accounting.models import Account, FiscalYear, JournalEntry
from apps.accounting.services import closing, finance
from apps.accounting.services.integrity import check_books
from apps.accounting.services.ledger import create_fiscal_year
from apps.accounting.services.posting import Line, post_entry, reverse_entry
from apps.audit.models import AuditLog
from apps.core.errors import DomainError
from apps.finance.models import EstimateReview
from apps.finance.policy_text import ESTIMATES
from apps.finance.services import estimates
from apps.identity.models import User
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, LegalEntity
from tests.conftest import add_member
from tests.test_accounting_policies import DAY, URL, Books, b  # noqa: F401 -- fixture
from tests.test_accounting_review_fixes import clock  # noqa: F401 -- fixture
from tests.test_bad_debts import switch
from tests.test_concurrency import run_parallel
from tests.test_features import make_shop
from tests.test_retail_products import code, shop  # noqa: F401 -- fixture
from tests.test_retail_stock import client_for

PATH = "/estimates"
DEBTS, WARRANTY, POINTS, SERVICE = ESTIMATES


@pytest.fixture
def y(b, clock):  # noqa: F811
    """The company in January, with last year still open."""
    b.fy = FiscalYear.objects.filter(legal_entity=b.e).order_by("-start_date").first()
    b.owner = User.objects.get(email="owner@shop.test")
    b.on = lambda *parts: (clock(*parts), setattr(b, "api", client_for(b.owner, b.t)))         # signed in again on that day
    b.on(b.fy.start_date.year + 1, 1, 5, 12)
    if not FiscalYear.objects.filter(legal_entity=b.e, start_date__gt=b.fy.end_date).exists():
        create_fiscal_year(b.e, b.fy.start_date.year + 1)
    return b


def entry(b, on=None, kind="manual", **kw):  # noqa: F811
    return post_entry(legal_entity_id=b.e.id, entry_date=on or b.fy.end_date, kind=kind, user=b.owner, lines=[Line("SALARIES", debit=50), Line("ACCRUED_EXPENSES", credit=50)], **kw)


def say(b, key=DEBTS, entry="", note="", year=None, idem=None):  # noqa: F811
    return b.api.post(f"{URL}{PATH}?legal_entity_id={b.e.id}", {"year": year or b.fy.id, "key": key, "entry": entry, "note": note}, format="json",
                      HTTP_IDEMPOTENCY_KEY=idem or b._next())


def add_accounts(b, key=DEBTS):  # noqa: F811
    return b.api.post(f"{URL}{PATH}/accounts?legal_entity_id={b.e.id}", {"key": key}, format="json", HTTP_IDEMPOTENCY_KEY=b._next())


def asked(b, year=True):  # noqa: F811
    return [(f["code"], f["level"]) for f in closing.checklist(b.fy.periods.order_by("-number").first(), year=year) if f["code"].startswith("estimate_")]


def test_closing_a_year_asks_for_each_and_an_answer_settles_it(y):
    assert asked(y) == [(k, "reason") for k in ESTIMATES] and asked(y, year=False) == [(k, "info") for k in ESTIMATES]
    assert not [f for f in closing.checklist(y.fy.periods.order_by("number").first()) if f["code"].startswith("estimate_")]      # other months are not asked
    je = entry(y)
    y.approve()
    before = JournalEntry.objects.count()
    assert say(y, DEBTS, entry=je.number).status_code == 201 == say(y, WARRANTY, note="لا توجد بضاعة بضمان").status_code == say(y, POINTS, note="لا يوجد برنامج نقاط").status_code
    with pytest.raises(DomainError) as x:
        finance.close_year(y.fy, y.owner)
    assert x.value.code == "period_close_needs_reason" and [c["code"] for c in x.value.details["checks"]] == [SERVICE]
    assert say(y, SERVICE, entry=je.number, note="نفس القيد").status_code == 201 and asked(y) == []      # one entry may carry two of them
    row = y.get().json()["estimates"]["years"][1]["rows"][0]
    assert row["answer"]["entry"] == je.number and row["asked"] and not row["answer"]["reversed"]
    assert JournalEntry.objects.count() == before and check_books(y.e) == []
    finance.close_year(y.fy, y.owner)
    assert code(say(y, DEBTS, note="متأخر")) == "year_already_closed"


def test_a_year_closes_without_answers_only_with_a_reason(y):
    entry(y)
    y.approve()
    finance.close_year(y.fy, y.owner, reason="المحاسب يراجعها لاحقًا")
    assert AuditLog.objects.get(action="fiscal_year.closed").data["accepted"] == list(ESTIMATES)


def test_reversing_the_entry_asks_again(y):
    je = entry(y)
    say(y, entry=je.number)
    assert DEBTS not in dict(asked(y))
    reverse_entry(je, on=y.fy.end_date, user=y.owner, reason="خطأ")
    assert DEBTS in dict(asked(y)) and y.get().json()["estimates"]["years"][1]["rows"][0]["answer"]["reversed"]
    assert say(y, note="لا ديون متأخرة").status_code == 201 and DEBTS not in dict(asked(y)) and EstimateReview.objects.count() == 2


def test_an_accrual_turned_back_next_year_still_counts(y):
    je, later = entry(y), y.fy.end_date + DAY
    say(y, entry=je.number)
    reverse_entry(je, on=later, user=y.owner, reason="عكس الاستحقاق")
    assert DEBTS not in dict(asked(y)) and not y.get().json()["estimates"]["years"][1]["rows"][0]["answer"]["reversed"]
    assert say(y, WARRANTY, entry=je.number).status_code == 201 and WARRANTY not in dict(asked(y))         # also when it was reversed before the answer


def test_the_entry_and_the_balance_are_shown(y):
    def row(year=1):
        return y.get().json()["estimates"]["years"][year]["rows"][0]
    assert row()["balance"] is None
    estimates.add_accounts(y.e, key=DEBTS, user=y.owner)
    acc = {a.name_en: a for a in Account.objects.filter(legal_entity=y.e)}
    cost, held = acc["Expected losses on customers' debts"], acc["Allowance for customers' debts"]
    je = post_entry(legal_entity_id=y.e.id, entry_date=y.fy.end_date, user=y.owner, lines=[Line(cost, debit=7), Line(held, credit=7)])
    post_entry(legal_entity_id=y.e.id, entry_date=y.fy.end_date + DAY, user=y.owner, lines=[Line(held, debit=2), Line(cost, credit=2)])
    say(y, entry=je.number)
    assert row()["balance"] == "7.000" and row(0)["balance"] == "5.000"                 # each on its own year's last day
    assert [(x["code"], x["debit"], x["credit"]) for x in row()["answer"]["lines"]] == [(cost.code, "7.000", "0.000"), (held.code, "0.000", "7.000")]


def test_what_an_answer_needs(y):
    je = entry(y)
    undone = entry(y)
    back = reverse_entry(undone, on=y.fy.end_date, user=y.owner, reason="خطأ")
    wrong = [undone.number, back.number, "JE-0000-1", entry(y, on=date(y.fy.start_date.year + 1, 1, 3)).number,
             entry(y, kind="auto", source_type="test", source_id="1", event_type="x").number]
    assert [code(say(y, entry=n)) for n in wrong] == ["estimate_entry_unknown"] * 5
    assert code(say(y)) == code(say(y, note=" ")) == "estimate_entry_or_note"
    assert say(y, "average_cost", note="سبب").status_code == 400 and say(y, note="سبب", year=999999).status_code == 404
    y.on(y.fy.end_date.year, 11, 30, 12)
    assert code(say(y, entry=je.number)) == "estimate_too_early"
    assert not EstimateReview.objects.exists()
    y.on(y.fy.end_date.year, 12, 1, 12)
    first, again = say(y, note="سبب", idem="one"), say(y, note="سبب", idem="one")
    assert first.status_code == again.status_code == 201 and EstimateReview.objects.count() == 1


def test_what_does_not_apply_is_not_asked(y):
    y.on(y.fy.end_date.year, 12, 30, 12)
    assert y.choose("none", key=POINTS, reason="لا نقاط ولاء").status_code == 201
    y.on(y.fy.end_date.year + 1, 1, 5, 12)
    assert POINTS not in dict(asked(y)) and code(say(y, POINTS, note="سبب")) == "estimate_not_asked"
    assert y.choose("none", key=SERVICE, reason="لا موظفين").status_code == 201
    assert SERVICE in dict(asked(y))                       # chosen in January: it does not reach the year that ended
    s = y.api.get("/api/v1/accounting/income-statement", {"legal_entity_id": y.e.id, "from": y.fy.start_date, "to": y.fy.end_date}).json()
    assert "policy_choices" not in s                       # it shapes no figure of a statement


def test_accounts_are_added_only_when_asked(y):
    add = [["مخصص خسائر ديون العملاء", "Allowance for customers' debts"], ["خسائر ديون العملاء المتوقعة", "Expected losses on customers' debts"]]
    n = Account.objects.count()
    assert y.get().json()["estimates"]["missing_accounts"][DEBTS] == add and Account.objects.count() == n
    for key in ESTIMATES:
        r = add_accounts(y, key)
        assert r.status_code == 201 and r.json()["estimates"]["missing_accounts"][key] == []
    estimates.add_accounts(y.e, key=DEBTS, user=y.owner)
    assert Account.objects.count() == n + 8
    acc = {a.name_en: a for a in Account.objects.filter(legal_entity=y.e)}
    je = post_entry(legal_entity_id=y.e.id, entry_date=y.fy.end_date, user=y.owner, lines=[Line(acc[add[1][1]], debit=7), Line(acc[add[0][1]], credit=7)])
    assert say(y, entry=je.number).status_code == 201 and check_books(y.e) == []          # customers' debts still agree with their invoices


def test_who_may_answer(y):
    branch = Branch.objects.first()
    acc = Books(y.t, add_member(y.t, "acc@shop.test", "accountant"), y.e)
    acc.fy = y.fy
    assert acc.get().json()["may"]["estimate"] and say(acc, note="سبب").status_code == 201
    assert add_accounts(acc).status_code == 403
    for email, role, kw in (("till@shop.test", "cashier", {}), ("one@shop.test", "finance_manager", {"branch": branch})):
        who = Books(y.t, add_member(y.t, email, role, **kw), y.e)
        who.fy = y.fy
        assert say(who, note="سبب").status_code in (403, 422), role
    from apps.platform.api.console import start_access
    u = User.objects.create_user("books@qassa.test", "Ops-Pass-2026!!", is_platform_accountant=True, mfa_required=True)
    start_access(u, y.t, "مراجعة الحسابات مع العميل", "books", 60)
    them = Books(y.t, u, y.e)
    them.fy = y.fy
    assert say(them, note="سبب").status_code == 403 and them.get().json()["may"]["estimate"] is False
    assert APIClient().post(f"{URL}{PATH}", {}, HTTP_X_TENANT=str(y.t.id)).status_code in (401, 403)
    with tenant_context(y.t.id):
        assert EstimateReview.objects.count() == 1
    switch(y.t, False, "accounting_policies")
    assert say(y, note="سبب").status_code == 403
    with tenant_context(y.t.id):
        assert asked(y) == []


def test_another_company_and_the_database(y):
    je = entry(y)
    assert say(y, entry=je.number).status_code == 201
    t2 = make_shop("owner@other.test", name="Other")
    switch(t2, name="accounting_policies")
    with tenant_context(t2.id):
        e2 = LegalEntity.objects.get()
        own = FiscalYear.objects.filter(legal_entity=e2).order_by("-start_date").first()
    them = Books(t2, User.objects.get(email="owner@other.test"), e2)
    them.fy = y.fy
    assert say(them, note="سبب").status_code == 404 and code(say(them, entry=je.number, year=own.id)) in ("estimate_entry_unknown", "estimate_too_early")
    assert them.api.post(f"{URL}{PATH}/accounts?legal_entity_id={y.e.id}", {"key": DEBTS}, format="json", HTTP_IDEMPOTENCY_KEY="x1").status_code == 404
    with tenant_context(y.t.id):
        assert EstimateReview.objects.count() == 1
        for q in ("UPDATE finance_estimatereview SET note = 'x'", "DELETE FROM finance_estimatereview", "INSERT INTO finance_estimatereview (tenant_id, legal_entity_id, fiscal_year_id, key, note, "
                  f"created_by_id, created_at) VALUES ({t2.id}, {e2.id}, {y.fy.id}, 'x', 'x', {y.owner.id}, now())"):
            with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as c:
                c.execute(q)


@pytest.mark.django_db(transaction=True)
def test_answering_while_the_year_closes(clock):  # noqa: F811
    t = make_shop()
    switch(t, name="accounting_policies")
    owner = User.objects.get(email="owner@shop.test")
    with tenant_context(t.id):
        e = LegalEntity.objects.get()
        fy = FiscalYear.objects.filter(legal_entity=e).order_by("-start_date").first()
        post_entry(legal_entity_id=e.id, entry_date=fy.end_date, lines=[Line("SALARIES", debit=5), Line("ACCRUED_EXPENSES", credit=5)])
    clock(fy.end_date.year + 1, 1, 5, 12)

    def one(i):
        if i == 0:
            with tenant_context(t.id):
                finance.close_year(fy, owner, reason="إقفال السنة")
            return "closed"
        me = Books(t, owner, e)
        me.fy = fy
        r = say(me, list(ESTIMATES)[i], note="لا ينطبق", idem=f"k{i}")
        return r.status_code if r.status_code == 201 else code(r)
    got, errors = run_parallel(4, one)
    assert errors == [] and "closed" in got and set(got) <= {"closed", 201, "year_already_closed"}
    with tenant_context(t.id):
        accepted = set(AuditLog.objects.get(action="fiscal_year.closed").data["accepted"]) & set(ESTIMATES)
        assert accepted | set(EstimateReview.objects.values_list("key", flat=True)) == set(ESTIMATES)
        assert accepted & set(EstimateReview.objects.values_list("key", flat=True)) == set()           # no answer after the close
