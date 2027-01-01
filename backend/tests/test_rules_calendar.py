"""The drafted rules themselves, switched on: what a shop may do the day before each start date and on the day."""
from datetime import date
from decimal import Decimal as D

import pytest

from apps.core import dates
from apps.core.errors import DomainError
from apps.features.models import BranchProfile, CashRule, GoodsRule
from apps.features.services import manage
from apps.pos.models import Invoice
from apps.pos.services import sales
from apps.staff.services import commissions  # noqa: F401  (loaded before the date is replaced, or it would keep the replaced one)
from apps.tenancy.models import Membership
from tests.conftest import draft_rules
from tests.test_retail_products import shop  # noqa: F401
from tests.test_retail_stock import stocked


@pytest.fixture
def till(shop, monkeypatch):  # noqa: F811
    t, owner, branch = shop
    sales.open_session(branch, "0", owner)
    draft_rules()
    CashRule.objects.update(is_active=True)
    GoodsRule.objects.update(is_active=True)

    def on(day, activity=None, site=None):
        for module in (dates, sales):
            monkeypatch.setattr(module, "business_date", lambda *a, **k: day)
        if activity:
            manage.set_branch(branch, actor=None, activity_code=activity)
        if site is not None:
            BranchProfile.objects.update_or_create(branch=branch, defaults={"site": site})

    def sell(p, *pays, **kw):
        try:
            return sales.checkout(sales.CheckoutIn(branch=branch, lines=[sales.LineIn(product_id=p.id, qty=D(1), **kw)], age_checked=True,
                                                   payments=[sales.PaymentIn(m, D(v), "ref") for m, v in pays]),
                                  user=owner, membership=Membership.objects.get(user=owner, tenant=t))
        except DomainError as e:
            return e.code
    return on, sell, lambda **kw: _goods(owner, branch, **kw)


def _goods(owner, branch, price="20.000", restricted=""):
    p = stocked(owner, branch, qty=100, price=price)
    p.restricted = restricted
    p.save()
    return p


@pytest.mark.parametrize("activity", ["mobiles", "electronics", "computers", "appliances"])
def test_phones_and_electronics_take_no_cash_from_20_january(till, activity):
    on, sell, goods = till
    p = goods()
    on(date(2027, 1, 19), activity)
    assert isinstance(sell(p, ("cash", 20)), Invoice)
    on(date(2027, 1, 20))
    assert sell(p, ("cash", 20)) == "cash_not_accepted" == sell(p, ("cash", 1), ("knet", 19))
    assert isinstance(sell(p, ("knet", 20)), Invoice)


@pytest.mark.parametrize(("site", "limit"), [("kiosk", 0), ("market", 50), ("coop", 200)])
def test_places_from_20_january(till, site, limit):
    on, sell, goods = till
    p = goods(price="300.000")
    on(date(2027, 1, 19), "toys", site)
    assert isinstance(sell(p, ("cash", 300)), Invoice)
    on(date(2027, 1, 20))
    if limit:
        assert sell(p, ("cash", limit + 1), ("knet", 299 - limit)) == "cash_part_over_limit"
        assert isinstance(sell(p, ("cash", limit), ("knet", 300 - limit)), Invoice)
    else:
        assert sell(p, ("cash", 300)) == "cash_not_accepted"


def test_tobacco_from_1_january(till):
    on, sell, goods = till
    p = goods(price="2.000", restricted="tobacco")
    on(date(2026, 12, 31), "grocery")
    assert isinstance(sell(p, ("cash", 2)), Invoice)
    on(date(2027, 1, 1))
    assert sell(p, ("cash", 2)) == "goods_not_here"
    on(date(2027, 1, 1), "toys", "kiosk")
    assert sell(p, ("cash", 2)) == "goods_not_here"
    on(date(2027, 1, 1), "grocery", "coop")
    assert isinstance(sell(p, ("cash", 2)), Invoice)
    assert sell(p, ("cash", "1.500"), discount=D("0.500")) == "goods_no_discount"


def test_energy_drinks_only_in_a_cooperative(till):
    on, sell, goods = till
    p = goods(price="1.000", restricted="energy")
    on(date(2026, 12, 28), "grocery")
    assert sell(p, ("cash", 1)) == "goods_not_here"
    on(date(2026, 12, 28), site="coop")
    assert isinstance(sell(p, ("cash", 1)), Invoice)


@pytest.mark.parametrize("activity,site", [("jewelry", None), (None, "exhibition")])
def test_no_cash_for_jewellery_nor_at_an_exhibition(till, activity, site):
    on, sell, goods = till
    p = goods()
    on(date(2027, 1, 20), activity, site)
    assert sell(p, ("cash", 20)) == "cash_not_accepted"


def test_a_pharmacy_takes_no_part_of_a_large_sale_in_cash(till):
    on, sell, goods = till
    p = goods()
    on(date(2027, 1, 20), "pharmacy")
    assert sell(p, ("cash", 5), ("knet", 15)) == "cash_over_limit"


def test_no_tobacco_in_a_pharmacy(till):
    on, sell, goods = till
    p = goods(price="1.000", restricted="tobacco")
    on(date(2027, 1, 1), "pharmacy")
    assert sell(p, ("cash", 1)) == "goods_not_here"
