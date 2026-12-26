"""Tobacco and energy drinks: age, place and no offers. Expired goods: never to a customer, even picked by hand."""
from datetime import timedelta
from decimal import Decimal as D

import pytest

from apps.audit.models import AuditLog
from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.customers.models import Customer
from apps.features.models import GoodsRule
from apps.features.services import goods as law
from apps.features.services import manage
from apps.identity.models import User
from apps.inventory.models import Batch, StockMove
from apps.inventory.services import stock
from apps.loyalty.models import Coupon, LoyaltySettings, PointsEntry
from apps.pos.models import Invoice
from apps.pos.services import sales
from apps.tenancy.models import Membership
from tests.test_features import code
from tests.test_retail_products import API, shop  # noqa: F401
from tests.test_retail_stock import client_for, stocked


def rule(goods="tobacco", age=21, days=0, **kw):
    return GoodsRule.objects.create(goods=goods, min_age=age, starts_on=business_date() + timedelta(days=days), is_active=True, **kw)


@pytest.fixture
def till(shop):  # noqa: F811
    t, owner, branch = shop
    sales.open_session(branch, "0", owner)
    p = stocked(owner, branch, qty=50, price="2.000")
    p.restricted = "tobacco"
    p.save()

    def sell(*products, offline=None, total=None, line=None, **kw):
        products = products or (p,)
        lines = [sales.LineIn(product_id=x.id, qty=D(1), **(line or {})) for x in products]
        try:
            return sales.checkout(sales.CheckoutIn(branch=branch, lines=lines, payments=[sales.PaymentIn("cash", D(total or 2 * len(products)))], **kw),
                                  user=owner, membership=Membership.objects.get(user=owner, tenant=t), offline=offline)
        except DomainError as e:
            return e.code
    return t, owner, branch, p, sell


def test_the_drafts_change_nothing(till):
    *_, sell = till
    assert GoodsRule.objects.count() == 3 and not GoodsRule.objects.filter(is_active=True).exists()
    assert isinstance(sell(), Invoice)


def test_the_cashier_confirms_the_age_and_it_is_logged(till):
    t, owner, branch, p, sell = till
    rule()
    rule(age=99, days=1)                                   # not started yet
    assert sell() == "age_check_needed"
    q = client_for(owner, t).post(API + "pos/quote", {"branch_id": branch.id, "lines": [{"product_id": p.id, "qty": "1"}]}, format="json")
    assert q.json()["age_check"] == 21
    inv = sell(age_checked=True)
    log = AuditLog.objects.get(action="pos.age_checked")
    assert (log.actor_id, log.object_id, log.data) == (owner.id, str(inv.id), {"age": 21})


def test_where_it_may_be_sold(till):
    t, owner, branch, p, sell = till
    r = rule(not_sites=["kiosk"], not_activities=["grocery"])
    manage.set_branch(branch, actor=None, activity_code="grocery")
    assert sell(age_checked=True) == "goods_not_here"
    manage.set_branch(branch, actor=None, site="coop")     # a co-operative runs a grocery
    assert isinstance(sell(age_checked=True), Invoice)
    manage.set_branch(branch, actor=None, site="kiosk", activity_code="supermarket")
    assert sell(age_checked=True) == "goods_not_here"
    r.not_sites, r.only_sites = [], ["coop"]
    r.save()
    assert sell(age_checked=True) == "goods_not_here"


def test_no_discount_offer_or_points(till):
    t, owner, branch, p, sell = till
    rule(no_offers=True)
    other = stocked(owner, branch, qty=50, price="2.000", name_ar="شاي", sku="TEA")
    cust = Customer.objects.create(full_name="Noura", phone="+96550001234")
    day = business_date()
    Coupon.objects.create(code="HALF", kind="percent", value=D(50), valid_from=day, valid_to=day)
    LoyaltySettings.objects.update_or_create(tenant=t, defaults=dict(enabled=True, points_per_kd=D(1), welcome_points=0))
    assert sell(age_checked=True, line={"discount": D("0.5")}) == "goods_no_discount"
    assert sell(age_checked=True, line={"override_price": D("1")}) == "goods_no_discount"
    inv = sell(p, other, age_checked=True, coupon_code="HALF", customer_id=cust.id, total=3)
    assert [x.discount for x in inv.lines.order_by("id")] == [D(0), D(1)]
    assert sum(PointsEntry.objects.filter(customer=cust, kind="earn").values_list("points", flat=True)) == 1


def test_a_variant_and_a_bundle_follow_what_they_hold(till):
    from apps.inventory.models import BundleItem, Product
    t, owner, branch, p, sell = till
    child = Product.objects.create(sku="V1", name_ar="v", parent=p, sale_price=D(1))
    box = Product.objects.create(sku="B1", name_ar="b", type="bundle", sale_price=D(1))
    BundleItem.objects.create(bundle=box, component=p, qty=D(1))
    assert law.kinds_of([child, box]) == {child.id: {"tobacco"}, box.id: {"tobacco"}}


def test_a_receipt_made_without_internet_is_kept_and_flagged(till):
    from django.utils import timezone

    from apps.pos.services import offline_retail
    t, owner, branch, p, sell = till
    rule(not_sites=["kiosk"])
    manage.set_branch(branch, actor=None, site="kiosk")
    mine = next(x for x in offline_retail.bundle(branch, business_date())["products"] if x["id"] == p.id)
    assert mine["restricted"] is True                      # so the till does not sell it without internet
    ctx = sales.OfflineCtx(at=timezone.now(), ref="X-1", register_id=None)
    assert isinstance(sell(offline=ctx, line={"unit_price": D(2)}), Invoice) and "restricted_offline" in ctx.flags


def test_expired_goods_picked_by_hand_are_thrown_away_not_sold(shop):  # noqa: F811
    t, owner, branch = shop
    p = stocked(owner, branch, qty=5, price="1.000", track_batch=True, track_expiry=True,
                batches=[{"number": "A", "qty": D(5), "expires_on": business_date() + timedelta(days=5)}])
    b = Batch.objects.get(product=p)
    Batch.objects.filter(id=b.id).update(expires_on=business_date() - timedelta(days=1))
    rows = [{"batch": b.id, "qty": D(1)}]
    with pytest.raises(DomainError) as e:
        stock.issue(branch_id=branch.id, product_id=p.id, qty=1, user=owner, batches=rows)
    assert e.value.code == "stock_expired"
    stock.issue(branch_id=branch.id, product_id=p.id, qty=1, user=owner, batches=rows, kind=StockMove.Kind.ADJUST)


def test_only_the_platform_writes_the_rules(till):
    t, owner, *_ = till
    url = API + "platform/goods-rules"
    assert client_for(owner, t).get(url).status_code == 403
    ops = client_for(User.objects.create_user("ops@goods.test", "Ops-Pass-2026!!", is_platform_staff=True), t)
    body = {"goods": "energy", "min_age": 18, "only_sites": ["coop"], "not_activities": ["grocery"], "starts_on": str(business_date()), "is_active": True}
    r = ops.post(url, body, format="json")
    assert r.status_code == 201, r.content
    assert code(ops.post(url, body, format="json")) == "cash_rule_exists"
    assert ops.post(url, {**body, "not_activities": ["nope"]}, format="json").status_code == 400
    assert ops.patch(f"{url}/{r.json()['id']}", {"is_active": False}, format="json").status_code == 200
