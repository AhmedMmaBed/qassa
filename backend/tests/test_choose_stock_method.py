"""Choosing how goods are costed: once, before the first goods, by whoever manages the company, and only in a company the platform granted it to."""
import threading
from decimal import Decimal as D

import pytest
from django.db import connection
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.core.errors import DomainError
from apps.features.models import Feature, TenantFeature
from apps.finance.policy_text import FIFO_RULES
from apps.finance.services import policies
from apps.identity.models import User
from apps.inventory.models import StockLayer, StockLevel, StockMove
from apps.tenancy.context import tenant_context
from apps.tenancy.models import LegalEntity
from tests.conftest import add_member
from tests.test_accounting_policies import Books
from tests.test_bad_debts import switch
from tests.test_features import make_shop
from tests.test_retail_products import code, product, shop  # noqa: F401 -- fixture
from tests.test_retail_stock import client_for, grn, second_branch

PATH = "/stock-method"


def opened(t):
    for f in ("accounting_policies", "fifo_costing"):
        switch(t, name=f)


@pytest.fixture
def b(shop):  # noqa: F811
    t, owner, branch = shop
    opened(t)
    books = Books(t, owner, branch.legal_entity)
    books.branch, books.owner = branch, owner
    return books


def method(b):
    with tenant_context(b.t.id):          # a request that is signed out clears it
        return LegalEntity.objects.get(id=b.e.id).stock_method


def pick(b, value="fifo", accountant="سارة", agreed=True, **kw):
    return b.post(PATH, method=value, accountant=accountant, agreed=agreed, **kw)


def test_closed_until_the_platform_grants_it(shop):  # noqa: F811
    t, owner, branch = shop
    switch(t, name="accounting_policies")
    b = Books(t, owner, branch.legal_entity)
    f = Feature.objects.get(code="fifo_costing")
    assert f.is_active and not f.baseline and not TenantFeature.objects.filter(tenant=t, feature=f).exists()
    assert pick(b).status_code == 403 and method(b) == "average"
    assert b.get().json()["stock_method"] is None


def test_chosen_before_the_first_goods_then_everything_follows(b):
    assert b.approve().status_code == 201
    s = b.get().json()["stock_method"]
    assert (s["value"], s["locked"], s["may"]) == ("average", False, True)
    assert s["rules"]["fifo"] == [list(x) for x in FIFO_RULES.values()]          # read before choosing
    r = pick(b)
    assert r.status_code == 201 and r.json()["stock_method"]["value"] == "fifo" == method(b), r.content
    assert r.json()["state"] == "changed" and {c["code"] for c in r.json()["changes"]} == {"average_cost", *FIFO_RULES}      # the accountant approves the new sheet
    log = AuditLog.objects.get(action="accounting.stock_method_chosen")
    assert log.data == {"was": "average", "method": "fifo", "accountant": "سارة"} and log.actor_id == b.owner.id
    named = policies.on_statement(b.e)["policy_choices"]
    assert named[-1]["value"][1] == "First in, first out (FIFO)"
    assert client_for(b.owner, b.t).get("/api/v1/stock/settings").json()["costing"] == "fifo"
    grn(b.owner, b.branch, product(b.owner), 5, "2")
    assert StockLayer.objects.count() == 1


def test_the_accountant_can_disagree_with_each_rule(b):
    notes = [{"code": c, "agree": False, "note": f"ملاحظة {c}"} for c in FIFO_RULES]
    assert code(b.approve(remarks=notes[:1])) == "policy_unknown"          # not on the sheet of a company on average cost
    assert pick(b).status_code == 201
    r = b.approve(remarks=notes)
    assert r.status_code == 201 and r.json()["state"] == "remarks" and r.json()["approvals"][0]["remarks"] == notes


def test_the_example_on_the_sheet_is_what_the_program_does(b):
    from apps.inventory.services import stock
    assert pick(b).status_code == 201
    p = product(b.owner)
    grn(b.owner, b.branch, p, 10, "1.000")
    grn(b.owner, b.branch, p, 10, "2.000")
    assert -stock.issue(branch_id=b.branch.id, product_id=p.id, qty=12).value == D("14.000")
    assert StockLevel.objects.get(product=p).value == D("16.000")
    assert all("14.000" in x and "16.000" in x for x in FIFO_RULES["fifo_example"])


def test_free_to_go_back_until_goods_arrive_then_never(b):
    assert pick(b).status_code == 201 == pick(b, "average").status_code
    assert code(pick(b, "average")) == "policy_same"
    assert "policy_choices" not in policies.on_statement(b.e)
    grn(b.owner, b.branch, product(b.owner), 5, "2")
    assert code(pick(b)) == "stock_method_locked" and method(b) == "average"
    s = b.get().json()["stock_method"]
    assert s["locked"] and not s["may"]


def test_goods_that_came_and_went_still_lock_it(b):
    from apps.inventory.services import stock
    p = product(b.owner)
    grn(b.owner, b.branch, p, 5, "2")
    stock.issue(branch_id=b.branch.id, product_id=p.id, qty=5)
    assert code(pick(b)) == "stock_method_locked"


def test_what_it_needs(b):
    assert pick(b, agreed=False).status_code == 400 == pick(b, "lifo").status_code
    assert pick(b, accountant=" ").status_code == 400
    assert pick(b, key="one").status_code == 201 == pick(b, key="one").status_code
    assert AuditLog.objects.filter(action="accounting.stock_method_chosen").count() == 1


def test_who_may(b):
    url = f"/api/v1/accounting/policies{PATH}?legal_entity_id={b.e.id}"
    body = {"method": "fifo", "accountant": "x", "agreed": True}
    acct = client_for(add_member(b.t, "acct@x.test", "accountant"), b.t)
    assert acct.post(url, body).status_code == 403
    assert acct.get("/api/v1/accounting/policies", {"legal_entity_id": b.e.id}).json()["stock_method"]["may"] is False
    one_branch = client_for(add_member(b.t, "one@x.test", "owner", second_branch(b.t)), b.t)
    assert code(one_branch.post(url, body)) == "all_branches_required"
    other = make_shop(email="o2@shop.test", name="Second")
    opened(other)
    assert client_for(User.objects.get(email="o2@shop.test"), other).post(url, body).status_code == 404
    User.objects.filter(id=b.owner.id).update(is_platform_staff=True)
    assert client_for(User.objects.get(id=b.owner.id), b.t).post(url, body).status_code == 403
    User.objects.filter(id=b.owner.id).update(is_platform_staff=False)
    assert APIClient().post(url, body, format="json").status_code in (401, 403)
    assert method(b) == "average"
    assert client_for(User.objects.get(id=b.owner.id), b.t).post(url, body).status_code == 201


def test_the_other_company_of_the_same_owner_keeps_its_method(b):
    two = LegalEntity.objects.create(name_ar="الثانية")
    assert pick(b).status_code == 201
    two.refresh_from_db()
    assert two.stock_method == "average"
    assert client_for(b.owner, b.t).get("/api/v1/stock/settings").json()["costing"] == "mixed"


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("n", range(3))
def test_the_choice_and_the_first_goods_at_once(b, n):
    p, gate, said = product(b.owner), threading.Barrier(2), []

    def run(work):
        try:
            with tenant_context(b.t.id):
                gate.wait()
                work()
                said.append("ok")
        except DomainError as e:
            said.append(e.code)
        finally:
            connection.close()
    jobs = [threading.Thread(target=run, args=(w,)) for w in (lambda: grn(b.owner, b.branch, p, 5, "2"),
                                                             lambda: policies.set_stock_method(b.e, method="fifo", accountant="x", user=b.owner))]
    [j.start() for j in jobs]
    [j.join() for j in jobs]
    assert sorted(said) in (["ok", "ok"], ["ok", "stock_method_locked"])
    lv = StockLevel.objects.get(product=p)
    assert (lv.qty, lv.value) == (5, D(10)) and lv.layered == (method(b) == "fifo") == StockLayer.objects.exists() and StockMove.objects.count() == 1
