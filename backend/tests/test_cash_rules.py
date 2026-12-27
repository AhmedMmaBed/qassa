"""Cash by activity and by kind of place: four modes, a start date, the strictest rule, and salons as before."""
from datetime import timedelta
from decimal import Decimal as D

import pytest

from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.features.models import Activity, CashRule
from apps.features.services import cash, manage
from apps.identity.models import User
from apps.inventory.services import purchasing
from apps.platform.models import PlatformSettings
from apps.pos.models import Invoice
from apps.pos.services import sales
from apps.tenancy.models import Membership
from tests.conftest import draft_rules
from tests.test_features import code
from tests.test_retail_products import API, shop  # noqa: F401
from tests.test_retail_stock import client_for, stocked


def rule(mode, amount=0, site="", activity=None, days=0, **kw):
    return CashRule.objects.create(mode=mode, amount=D(amount), site=site, activity=activity, starts_on=business_date() + timedelta(days=days), is_active=True, **kw)


def act(branch, name="toys"):
    a = Activity.objects.get(code=name)
    manage.set_branch(branch, actor=None, activity_code=name)
    return a


def buy(t, owner, branch, p, qty, *pays, **kw):
    m = Membership.objects.get(user=owner, tenant=t)
    try:
        return sales.checkout(sales.CheckoutIn(branch=branch, lines=[sales.LineIn(product_id=p.id, qty=D(qty))], payments=[sales.PaymentIn(k, D(v), "ref") for k, v in pays], **kw), user=owner, membership=m)
    except DomainError as e:
        return e.code


@pytest.fixture
def goods(shop):  # noqa: F811
    t, owner, branch = shop
    sales.open_session(branch, "0", owner)
    return t, owner, branch, stocked(owner, branch, qty=100, price="20.000")


def test_the_drafts_change_nothing_and_a_shop_is_not_a_salon(goods):
    draft_rules()
    t, owner, branch, p = goods
    PlatformSettings.get()
    PlatformSettings.objects.update(cash_limit="10.000")
    assert CashRule.objects.count() == 10 and not CashRule.objects.filter(is_active=True).exists()
    act(branch, "jewelry")
    assert isinstance(buy(t, owner, branch, p, 1, ("cash", 20)), Invoice)
    c = client_for(owner, t)
    assert c.get(API + "salon-settings").json()["cash_limit"] == "0.000"


def test_no_cash_at_all(goods):
    t, owner, branch, p = goods
    rule("none", activity=act(branch))
    assert buy(t, owner, branch, p, 1, ("cash", 1), ("knet", 19)) == "cash_not_accepted"
    assert isinstance(buy(t, owner, branch, p, 1, ("knet", 20)), Invoice)
    assert client_for(owner, t).get(f"{API}features?branch_id={branch.id}").json()["cash_rules"] == [{"mode": "none", "amount": "0.000"}]


def test_a_part_in_cash_and_the_rest_another_way(goods):
    t, owner, branch, p = goods
    rule("part", 50, site="market")
    assert isinstance(buy(t, owner, branch, p, 4, ("cash", 80)), Invoice)                 # not that kind of place
    c = client_for(owner, t)
    assert c.patch(f"{API}org/branches/{branch.id}/features", {"site": "market"}, format="json").json()["site"] == "market"
    assert buy(t, owner, branch, p, 4, ("cash", "50.001"), ("knet", "29.999")) == "cash_part_over_limit"
    assert isinstance(buy(t, owner, branch, p, 4, ("cash", 50), ("knet", 30)), Invoice)


def test_cash_paid_at_different_times_is_added_up(goods):
    from apps.customers.models import Customer
    t, owner, branch, p = goods
    rule("part", 50, activity=act(branch))
    cust = Customer.objects.create(full_name="Noura", phone="+96550001234")
    inv = buy(t, owner, branch, p, 5, ("cash", 30), customer_id=cust.id)
    with pytest.raises(DomainError) as e:
        sales.collect(inv, [sales.PaymentIn("cash", D(21))], user=owner)
    assert e.value.code == "cash_part_over_limit"
    sales.collect(inv, [sales.PaymentIn("cash", D(20)), sales.PaymentIn("knet", D(50), "r")], user=owner)


def test_the_strictest_the_latest_and_only_once_started(goods):
    t, owner, branch, p = goods
    a = act(branch)
    rule("part", 200, activity=a, days=-9)
    rule("whole", 10, activity=a, days=-1)
    rule("none", activity=a, days=3)
    assert [(r.mode, r.amount) for r in cash.rules(branch)] == [("whole", 10)]
    assert buy(t, owner, branch, p, 1, ("cash", 5), ("knet", 15)) == "cash_over_limit"
    manage.set_branch(branch, actor=None, site="kiosk")
    rule("none", site="kiosk")
    assert buy(t, owner, branch, p, 1, ("cash", 5), ("knet", 15)) == "cash_not_accepted"


def test_what_the_shop_buys_in_cash(goods):
    t, owner, branch, p = goods
    a = act(branch)
    r = rule("none", activity=a)
    lines = [purchasing.PurchaseLineIn(product_id=p.id, qty=D(1), unit_cost=D(1))]
    purchasing.purchase(branch=branch, lines=lines, user=owner, supplier_name="A", pay="cash")
    r.buying = True
    r.save()
    with pytest.raises(DomainError) as e:
        purchasing.purchase(branch=branch, lines=lines, user=owner, supplier_name="A", pay="cash")
    assert e.value.code == "cash_not_accepted"


def test_only_the_platform_writes_rules(goods):
    t, owner, branch, p = goods
    url, day = API + "platform/cash-rules", str(business_date())
    assert client_for(owner, t).get(url).status_code == 403
    ops = client_for(User.objects.create_user("ops@cash.test", "Ops-Pass-2026!!", is_platform_staff=True), t)
    body = {"activity": "toys", "mode": "whole", "amount": "10", "starts_on": day, "is_active": True}
    r = ops.post(url, body, format="json")
    assert r.status_code == 201, r.content
    assert code(ops.post(url, body, format="json")) == "cash_rule_exists"
    assert code(ops.post(url, {**body, "site": "kiosk"}, format="json")) == code(ops.post(url, {"mode": "none", "starts_on": day}, format="json")) == "cash_rule_target"
    assert code(ops.post(url, {**body, "activity": "gifts", "amount": "0"}, format="json")) == "amount_invalid"
    act(branch)
    assert buy(t, owner, branch, p, 1, ("cash", 20)) == "cash_over_limit"
    assert ops.patch(f"{url}/{r.json()['id']}", {"is_active": False}, format="json").status_code == 200
    assert isinstance(buy(t, owner, branch, p, 1, ("cash", 20)), Invoice)
