"""Yearly payment and what a shop buys on top of its plan: extra branches, tills and handhelds."""
import datetime
from decimal import Decimal as D

import pytest

from apps.audit.models import AuditLog
from apps.core.errors import DomainError
from apps.features.services import resolve
from apps.identity.models import User
from apps.platform.models import Plan, PlatformInvoice, Subscription
from apps.platform.services import billing, shop_plans
from apps.platform.services.limits import plan_limit
from apps.tenancy.models import Branch, Tenant
from tests.conftest import client_for

pytestmark = pytest.mark.django_db
DAY = datetime.date


@pytest.fixture
def shop(company_a):
    """A paying company on the middle shop plan, with April 2026 invoiced and three branches."""
    t = company_a[0]
    shop_plans.add(show=True)
    Subscription.objects.filter(tenant=t).update(plan=Plan.objects.get(code="shop-pro"), current_period_end=DAY(2026, 3, 31))
    Tenant.objects.filter(id=t.id).update(status="active")
    t.refresh_from_db()
    billing.issue_due(DAY(2026, 4, 1))
    return t


def sub_of(t):
    return Subscription.objects.select_related("plan").get(tenant=t)


def change(t, day=DAY(2026, 4, 16), **kw):
    return billing.change(t, user=None, reason="asked by the owner", today=day, **kw)


def test_added_in_mid_month_pays_the_days_left_and_the_whole_price_later(shop):
    r = change(shop, new={"branches": 1, "registers": 2})
    # 15 of 30 days: half of 8 + 2 x 4
    assert r["now"]["amount"] == "8.000" and [(x["kind"], x["qty"], x["days"], x["amount"]) for x in r["now"]["lines"]] == [("branches", 1, 15, "4.000"), ("registers", 2, 15, "4.000")]
    inv = PlatformInvoice.objects.get(kind="added")
    assert (inv.amount, inv.period_start, inv.period_end, inv.due_on) == (D("8.000"), DAY(2026, 4, 16), DAY(2026, 4, 30), DAY(2026, 4, 23)) and inv.number == r["invoice"]
    assert plan_limit(sub_of(shop), "branches") == 4 and plan_limit(sub_of(shop), "registers") == 11 and plan_limit(sub_of(shop), "staff") == 10
    assert "invoice" not in change(shop, new={"branches": 1, "registers": 2})                          # the same again owes nothing
    [may] = billing.issue_due(DAY(2026, 5, 1))
    assert may.amount == D("45.000") and [x["kind"] for x in may.lines] == ["plan", "branches", "registers"]


def test_taken_away_and_added_again_is_not_paid_twice(shop):
    change(shop, new={"registers": 2})
    r = change(shop, DAY(2026, 4, 18), new={"registers": 0})
    assert r["now"]["amount"] == "0.000" and r["next"]["amount"] == "29.000"
    assert change(shop, DAY(2026, 4, 20), new={"registers": 2})["now"]["amount"] == "0.000"
    assert change(shop, DAY(2026, 4, 21), new={"registers": 3})["now"]["amount"] == "1.333"                 # one more, 10 of 30 days of 4
    assert PlatformInvoice.objects.filter(kind="added").count() == 2


def test_a_year_costs_ten_months_from_the_next_invoice(shop):
    r = change(shop, cycle="yearly", new={"branches": 1})
    assert r["now"]["amount"] == "4.000" and r["next"]["amount"] == "370.000"                               # this month is still paid as a month
    [y] = billing.issue_due(DAY(2026, 5, 1))
    assert (y.amount, y.period_start, y.period_end) == (D("370.000"), DAY(2026, 5, 1), DAY(2027, 4, 30))
    assert billing.issue_due(DAY(2027, 4, 29)) == []
    # added in a paid year: ten months' price for the share of the year that is left
    r = change(shop, DAY(2027, 4, 30), new={"registers": 1})
    assert r["now"]["amount"] == "0.110"                                                               # 40 x 1/365
    assert billing.monthly_value(sub_of(shop)) == D("410") / 12
    # a dearer plan is paid at once in a paid year; the tills it has without limit are no longer bought
    r = change(shop, DAY(2027, 4, 30), plan=Plan.objects.get(code="shop-chains"))
    assert r["now"]["amount"] == "1.096" and sub_of(shop).extra_registers == 0 and sub_of(shop).extra_branches == 1       # 400 x 1/365
    [z] = billing.issue_due(DAY(2027, 5, 1))
    assert (z.amount, z.period_end) == (D("770.000"), DAY(2028, 4, 30))


def test_yearly_from_a_month_end_and_a_leap_day():
    plan = Plan(yearly_months=10)
    assert billing.next_end(Subscription(plan=plan, cycle="yearly", current_period_end=DAY(2027, 2, 28))) == DAY(2028, 2, 29)
    assert billing.next_end(Subscription(plan=plan, cycle="yearly", current_period_end=DAY(2028, 2, 29))) == DAY(2029, 2, 28)
    assert billing.next_end(Subscription(plan=Plan(yearly_months=0), cycle="yearly", current_period_end=DAY(2026, 1, 15))) == DAY(2026, 2, 15)


def test_free_during_a_trial(company_a):
    t = company_a[0]
    shop_plans.add(show=True)
    end = DAY(2026, 4, 30)
    Subscription.objects.filter(tenant=t).update(plan=Plan.objects.get(code="shop-pro"), current_period_end=end)
    r = change(t, new={"branches": 2})
    assert r["now"]["amount"] == "0.000" and not PlatformInvoice.objects.exists() and plan_limit(sub_of(t), "branches") == 5
    assert billing.issue_due(DAY(2026, 5, 1))[0].amount == D("45.000")


def test_cannot_drop_what_is_in_use(shop):
    change(shop, new={"branches": 1})
    entity = Branch.unscoped.filter(tenant=shop).first().legal_entity
    while Branch.unscoped.filter(tenant=shop, is_active=True).count() < 4:
        n = Branch.unscoped.filter(tenant=shop).count()
        Branch.unscoped.create(tenant=shop, legal_entity=entity, name_ar=f"فرع {n}", code=f"X{n}", business_type="kids")
    for kw in ({"new": {"branches": 0}}, {"plan": Plan.objects.get(code="shop-basic")}):
        with pytest.raises(DomainError) as e:
            change(shop, **kw)
        assert e.value.code == "plan_limit_branches"
    assert sub_of(shop).plan.code == "shop-pro" and sub_of(shop).extra_branches == 1


def test_a_handheld_switches_its_feature_on_and_off(shop):
    assert "pda" not in resolve.resolve(shop.id).entitled
    change(shop, new={"pda": 2})
    assert "pda" in resolve.resolve(shop.id).entitled
    change(shop, new={"pda": 0})
    assert "pda" not in resolve.resolve(shop.id).entitled
    change(shop, new={"pda": 1})
    change(shop, plan=Plan.objects.get(code="shop-chains"))
    assert "pda" in resolve.resolve(shop.id).entitled and sub_of(shop).extra_pda == 0                    # part of that plan


def test_salons_are_billed_as_before(company_a):
    t = company_a[0]
    Subscription.objects.filter(tenant=t).update(current_period_end=DAY(2026, 3, 31))
    price = sub_of(t).plan.monthly_price
    [inv] = billing.issue_due(DAY(2026, 4, 1))
    assert inv.amount == price and inv.period_end == DAY(2026, 4, 30)
    for kw, code in (({"cycle": "yearly"}, "yearly_not_sold"), ({"new": {"branches": 1}}, "addon_not_sold")):
        with pytest.raises(DomainError) as e:
            change(t, **kw)
        assert e.value.code == code
    change(t, plan=Plan.objects.get(code="chains"))                      # in a month, another plan counts from the next invoice
    assert PlatformInvoice.objects.count() == 1 and billing.issue_due(DAY(2026, 5, 1))[0].amount == D("69.000")


def test_the_console_asks_first_and_the_company_sees_it(company_a, monkeypatch):
    t = company_a[0]
    shop_plans.add(show=True)
    Subscription.objects.filter(tenant=t).update(plan=Plan.objects.get(code="shop-pro"))
    owner = client_for(User.objects.get(memberships__tenant=t, memberships__role__key="owner"), t)
    ops = client_for(User.objects.create_user("ops@qassa.test", "Ops-Pass-2026!!", is_platform_staff=True))
    url = f"/api/v1/platform/tenants/{t.id}/billing"
    assert owner.get(url).status_code == 403 and owner.put(url, {"extras": {"branches": 9}}, format="json").status_code == 403
    assert ops.get(url).json()["prices"] == {"branches": "8.000", "registers": "4.000", "pda": "5.000"}
    body = {"cycle": "yearly", "extras": {"registers": 1}}
    assert ops.put(url, {**body, "preview": True}, format="json").json()["next"]["amount"] == "330.000"
    assert sub_of(t).cycle == "monthly"                                  # a preview changes nothing
    assert ops.put(url, body, format="json").json()["error"]["code"] == "reason_required"
    assert ops.put(url, {"extras": {"registers": -1}, "reason": "x"}, format="json").status_code == 400
    r = ops.put(url, {**body, "reason": "asked"}, format="json").json()
    assert r["cycle"] == "yearly" and r["next_invoice"]["amount"] == "330.000"
    assert AuditLog.objects.filter(action="platform.subscription_changed").count() == 1
    mine = owner.get("/api/v1/subscription").json()
    assert mine["billing"]["extras"]["registers"] == 1 and mine["billing"]["next_invoice"]["amount"] == "330.000"
