"""D-018: every addition to the till is a switch in the till settings, off until the owner turns it on."""
from decimal import Decimal as D

import pytest

from apps.audit.models import AuditLog
from apps.identity.models import User
from apps.inventory.models import Product
from apps.tenancy.context import tenant_context
from tests.conftest import add_member, client_for
from tests.test_retail_products import product, sell, shop  # noqa: F401 -- fixture
from tests.test_retail_reports import ago, clock  # noqa: F401 -- fixture

API = "/api/v1/"
SWITCHES = ("till_keep_cart", "till_quick_cash", "till_auto_print", "till_together", "till_one_press")


def test_all_off_until_the_owner_turns_one_on(company_a):
    t, _, branches = company_a
    owner = client_for(User.objects.get(email="owner@mykids.test"), t)
    cashier = client_for(add_member(t, "c@mykids.test", "cashier", branches["HAW"]), t)
    got = owner.get(API + "salon-settings").json()
    assert [got[k] for k in SWITCHES] == [False] * 5
    assert cashier.patch(API + "salon-settings", {"till_quick_cash": True}, format="json").status_code == 403
    after = owner.patch(API + "salon-settings", {"till_quick_cash": True}, format="json").json()
    assert after == {**got, "till_quick_cash": True}                          # one switch, and nothing else moves
    assert cashier.get(API + "salon-settings").json()["till_quick_cash"] is True
    assert AuditLog.objects.filter(action="org.salon_settings", data={"till_quick_cash": True}).exists()
    assert owner.patch(API + "salon-settings", {"till_quick_cash": False}, format="json").json() == got


def test_one_press_reaches_the_till_without_internet_for_its_branch_only(company_a):
    """D-023: the offline till has nothing but its snapshot, so the branch's own answer is in it."""
    t, _, branches = company_a
    owner = client_for(User.objects.get(email="owner@mykids.test"), t)
    a, b = list(branches.values())[:2]

    def snapshot(x):
        return owner.get(f"{API}pos/offline/bundle?branch_id={x.id}").json()["till_one_press"]
    assert [snapshot(a), snapshot(b)] == [False, False]
    assert owner.patch(f"{API}till-settings/{a.id}", {"till_one_press": True}, format="json").status_code == 200
    assert [snapshot(a), snapshot(b)] == [True, False]


@pytest.fixture
def pairs(shop, clock):  # noqa: F811
    t, owner, branch = shop
    tea, sugar, soap = (product(owner, name=n, price="1.000", qty=20, branch=branch) for n in ("Tea", "Sugar", "Soap"))
    with ago(1):                                                               # today is not counted until it is over
        for _ in range(6):
            sell(t, owner, branch, [{"product_id": tea.id, "qty": D(1)}, {"product_id": sugar.id, "qty": D(1)}])
        for _ in range(10):
            sell(t, owner, branch, [{"product_id": soap.id, "qty": D(1)}])
    return t, owner, branch, tea, sugar


def ask(client, p, branch):
    r = client.get(f"{API}pos/together/{p.id}?branch_id={branch.id}")
    assert r.status_code == 200, r.content
    return r.json()["results"]


def test_what_is_bought_together(pairs):
    t, owner, branch, tea, sugar = pairs
    c = client_for(owner, t)
    assert ask(c, tea, branch) == []                                           # the switch is off
    c.patch(API + "salon-settings", {"till_together": True}, format="json")
    cashier = client_for(add_member(t, "c@shop.test", "cashier", branch), t)
    row, = ask(cashier, tea, branch)
    assert row["id"] == sugar.id and not {"avg_cost", "purchase_price"} & set(row)     # a cashier never sees the cost
    with tenant_context(t.id):
        Product.objects.filter(id=sugar.id).update(restricted="energy")
    assert ask(cashier, tea, branch) == []                                     # never pushed on a customer
    with tenant_context(t.id):
        Product.objects.filter(id=sugar.id).update(restricted="", is_active=False)
    assert ask(cashier, tea, branch) == []


def test_not_suggested_when_the_shelf_is_empty(pairs):
    t, owner, branch, tea, sugar = pairs
    c = client_for(owner, t)
    c.patch(API + "salon-settings", {"till_together": True}, format="json")
    assert len(ask(c, tea, branch)) == 1
    with tenant_context(t.id):
        sell(t, owner, branch, [{"product_id": sugar.id, "qty": D(14)}])
    assert ask(c, tea, branch) == []
