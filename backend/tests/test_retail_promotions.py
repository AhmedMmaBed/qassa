"""Phase 6: offers, coupons, points rules, gift cards, credit limits, the customer's account and joining duplicates."""
from datetime import datetime, time, timedelta
from decimal import Decimal as D
from threading import Thread

import pytest
from django.db import connection
from django.db.models import Sum
from django.utils import timezone

from apps.accounting.services.integrity import check_books
from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.customers.models import ConsentEvent, Customer, CustomerGroup, CustomerSegment
from apps.customers.services import crm
from apps.features.models import Feature, TenantFeature
from apps.inventory.models import Brand, PriceList, PriceListItem, Product, ProductCategory
from apps.inventory.services.pricing import Pricer
from apps.loyalty.models import Coupon, EarnRule, LoyaltySettings, PointsEntry, Promotion, PromotionItem, PromotionUse
from apps.loyalty.services import points
from apps.pos.models import GiftCard, GiftCardEntry, Invoice
from apps.pos.services import gift_cards, receivables, sales, store_credit
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, LegalEntity, Membership
from tests.conftest import add_member
from tests.test_features import code
from tests.test_retail_products import balance, sell
from tests.test_retail_products import shop as base_shop  # noqa: F401
from tests.test_retail_stock import client_for, ledger_ok, second_branch, stocked

API = "/api/v1/"
ON = ("retail_pos", "exchanges", "store_credit", "promotions", "gift_cards", "customer_groups", "credit_limits", "price_lists", "quotations", "coupons", "loyalty")


@pytest.fixture
def shop(base_shop):  # noqa: F811
    t, owner, branch = base_shop
    for f in ON:
        TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code=f), defaults={"enabled": True})
    return t, owner, branch


def offer(kind, value, ins=(), gets=(), outs=(), **kw):
    p = Promotion.objects.create(name_ar=kw.pop("name", kind), kind=kind, value=D(value), **kw)
    for role, rows in (("in", ins), ("get", gets), ("out", outs)):
        for r in rows:
            r, qty = r if isinstance(r, tuple) else (r, 1)
            field = {"Product": "product", "ProductCategory": "category", "Brand": "brand"}[type(r).__name__]
            PromotionItem.objects.create(promotion=p, role=role, qty=qty, **{field: r})
    return p


def quote(branch, *lines, **kw):
    q = sales.quote(sales.CheckoutIn(branch=branch, lines=[sales.LineIn(product_id=p.id, qty=n, **(x[0] if x else {})) for p, n, *x in lines], **kw))
    assert D(q["total"]) == sum(D(x["total"]) for x in q["lines"])
    return q


def pays(branch, *lines, **kw):
    return D(quote(branch, *lines, **kw)["total"])


def person(name="Sara Ali", phone="96555550001", **kw):
    return Customer.objects.create(full_name=name, phone=phone, **kw)


def books_ok():
    assert [d for d in check_books(Branch.objects.first().legal_entity) if not d["check"].startswith("INVENTORY_")] == []


# ---------- each kind of offer ----------
def test_off_each_piece(shop):
    t, owner, b = shop
    a, c = stocked(owner, b, name="A", price="4.000"), stocked(owner, b, name="C", price="3.000")
    p = offer("percent", "25", [a])
    assert pays(b, (a, 2), (c, 1)) == D("9.000")
    p.delete()
    p = offer("amount", "0.500", [a])
    assert pays(b, (a, 2), (c, 1)) == D("10.000")
    p.delete()
    offer("price", "2.750")
    assert pays(b, (a, 2), (c, 1)) == D("8.250")


def test_category_with_its_children_brand_and_exclusions(shop):
    t, owner, b = shop
    top = ProductCategory.objects.create(name_ar="ملابس")
    sub = ProductCategory.objects.create(name_ar="قمصان", parent=top)
    br = Brand.objects.create(name_ar="ماركة")
    a = stocked(owner, b, name="A", price="10.000", category=sub)
    c = stocked(owner, b, name="C", price="10.000", category=sub, brand=br)
    d = stocked(owner, b, name="D", price="10.000")
    offer("percent", "10", [top], outs=[br])
    assert pays(b, (a, 1)) == D("9.000")
    assert pays(b, (c, 1), (d, 1)) == D("20.000")


def test_buy_two_get_one_gives_the_cheapest_and_spreads_it(shop):
    t, owner, b = shop
    a, c = stocked(owner, b, name="A", price="6.000"), stocked(owner, b, name="C", price="3.000")
    offer("buy_get", "100", [a, c], buy_qty=2, get_qty=1)
    assert pays(b, (a, 2)) == D("12.000")
    q = quote(b, (a, 2), (c, 1))
    assert D(q["total"]) == D("12.000")
    assert [D(x["total"]) for x in q["lines"]] == [D("9.600"), D("2.400")]        # every piece carries its share of the gift
    assert pays(b, (a, 3), (c, 3)) == D("21.000")        # two gifts: the two cheapest


def test_buy_one_get_another_for_half(shop):
    t, owner, b = shop
    a, c = stocked(owner, b, name="Phone", price="50.000"), stocked(owner, b, name="Cover", price="4.000")
    p = offer("buy_get", "50", [a], gets=[c], buy_qty=1, get_qty=1)
    assert pays(b, (a, 1)) == D("50.000")
    assert pays(b, (a, 1), (c, 1)) == D("52.000")
    assert pays(b, (a, 1), (c, 3)) == D("60.000")        # one phone, one cover for half
    assert pays(b, (a, 2), (c, 3)) == D("108.000")
    Promotion.objects.filter(id=p.id).update(max_times=1)
    assert pays(b, (a, 2), (c, 3)) == D("110.000")


def test_any_three_for_a_price_takes_the_dearest_and_never_costs_more(shop):
    t, owner, b = shop
    a, c = stocked(owner, b, name="A", price="3.000"), stocked(owner, b, name="C", price="1.000")
    offer("mix", "5.000", buy_qty=3)
    assert pays(b, (a, 2), (c, 1)) == D("5.000")
    assert pays(b, (a, 2), (c, 4)) == D("8.000")         # the second three cost 3.000 without the offer
    assert pays(b, (c, 3)) == D("3.000")


def test_bundle_needs_all_of_its_parts(shop):
    t, owner, b = shop
    a, c = stocked(owner, b, name="Burger", price="2.000"), stocked(owner, b, name="Cola", price="0.500")
    offer("bundle", "2.500", [(a, 1), (c, 2)])
    assert pays(b, (a, 1), (c, 1)) == D("2.500")
    assert pays(b, (a, 1), (c, 2)) == D("2.500")
    assert pays(b, (a, 2), (c, 5)) == D("5.500")


def test_basket_offers_and_minimums(shop):
    t, owner, b = shop
    a = stocked(owner, b, name="A", price="5.000", qty=50)
    offer("basket_amount", "3.000", min_total=D("20.000"))
    assert pays(b, (a, 3)) == D("15.000")
    assert pays(b, (a, 4)) == D("17.000")
    Promotion.objects.all().delete()
    offer("basket_percent", "10", min_total=D("20.000"), max_discount=D("2.500"))
    assert pays(b, (a, 4)) == D("18.000")
    assert pays(b, (a, 10)) == D("47.500")
    Promotion.objects.all().delete()
    offer("percent", "20", min_qty=6)
    assert (pays(b, (a, 5)), pays(b, (a, 6))) == (D("25.000"), D("24.000"))


def test_weighed_goods_take_a_percentage_but_not_a_gift(shop):
    t, owner, b = shop
    a = stocked(owner, b, name="Cheese", price="4.000", unit="kg")
    p = offer("buy_get", "100", [a], buy_qty=1, get_qty=1)
    assert pays(b, (a, D("1.500"))) == D("6.000")
    p.delete()
    offer("percent", "50", [a])
    assert pays(b, (a, D("1.250"))) == D("2.500")


# ---------- choosing between offers ----------
def test_one_piece_takes_one_offer_and_the_better_one(shop):
    t, owner, b = shop
    a = stocked(owner, b, name="A", price="10.000")
    offer("percent", "10", [a], name="ten")
    offer("percent", "30", [a], name="thirty")
    q = quote(b, (a, 1))
    assert (D(q["total"]), [o["name_ar"] for o in q["offers"]]) == (D("7.000"), ["thirty"])
    Promotion.objects.filter(name_ar="ten").update(priority=50)      # the owner's order comes before the size
    assert pays(b, (a, 1)) == D("9.000")


def test_offers_marked_to_combine_work_on_what_is_left(shop):
    t, owner, b = shop
    a = stocked(owner, b, name="A", price="10.000")
    offer("percent", "20", [a], combine=True, priority=20)
    offer("amount", "1.000", [a], combine=True)
    offer("basket_percent", "10", combine=True)
    q = quote(b, (a, 2))
    assert D(q["total"]) == D("12.600")          # 20 - 4 - 2 = 14, less a tenth
    assert sum(D(o["amount"]) for o in q["offers"]) == D("7.400")
    offer("percent", "15", [a], priority=99)      # does not combine: it takes the pieces first
    assert pays(b, (a, 2)) == D("17.000")


def test_leftover_pieces_go_to_the_next_offer(shop):
    t, owner, b = shop
    a = stocked(owner, b, name="A", price="3.000")
    offer("mix", "5.000", [a], buy_qty=2, priority=20)
    offer("percent", "10", [a])
    assert pays(b, (a, 3)) == D("7.700")


def test_minimum_price_special_price_typed_price_and_quotation(shop):
    t, owner, b = shop
    a = stocked(owner, b, name="A", price="10.000", min_price=D("9.000"))
    p = offer("percent", "50", [a])
    assert pays(b, (a, 2)) == D("18.000")
    Promotion.objects.filter(id=p.id).update(below_minimum=True)
    assert pays(b, (a, 2)) == D("10.000")
    assert pays(b, (a, 1, {"override_price": D("9.500")})) == D("9.500")          # a price the manager typed is final
    pl = PriceList.objects.create(name="Week")
    PriceListItem.objects.create(price_list=pl, product=a, method="fixed", value=D("9.500"))
    assert pays(b, (a, 1)) == D("4.750")
    Promotion.objects.filter(id=p.id).update(on_special_price=False)
    assert pays(b, (a, 1)) == D("9.500")


def test_when_and_where_and_for_whom(shop):
    t, owner, b = shop
    a = stocked(owner, b, name="A", price="10.000")
    vip = CustomerGroup.objects.create(name_ar="VIP")
    c = person(group=vip)
    p = offer("percent", "50", [a])

    def now(**kw):
        Promotion.objects.filter(id=p.id).update(**({"branches": [], "customer_groups": [], "valid_from": None, "valid_to": None, "weekdays": [], "time_from": None, "time_to": None} | kw))
        return pays(b, (a, 1), customer_id=c.id) == D("5.000")
    today, wd = timezone.localdate(), timezone.localdate().weekday()
    assert now() and now(branches=[b.id]) and not now(branches=[b.id + 999])
    assert now(customer_groups=[vip.id]) and not now(customer_groups=[vip.id + 999])
    assert pays(b, (a, 1)) == D("10.000") if now(customer_groups=[vip.id]) else False
    assert now(valid_from=today, valid_to=today) and not now(valid_from=today + timedelta(days=1)) and not now(valid_to=today - timedelta(days=1))
    assert now(weekdays=[wd]) and not now(weekdays=[(wd + 1) % 7])

    from apps.loyalty.services.promotions import Offers
    at = lambda d, h: timezone.make_aware(datetime.combine(d, time(h)))        # noqa: E731
    night = Promotion(time_from=time(22), time_to=time(2), weekdays=[3])        # Thursday night, until 02:00 on Friday
    thu = next(today + timedelta(days=i) for i in range(7) if (today + timedelta(days=i)).weekday() == 3)
    assert Offers._open(night, at(thu, 23)) and Offers._open(night, at(thu + timedelta(days=1), 1))
    assert not Offers._open(night, at(thu, 1)) and not Offers._open(night, at(thu + timedelta(days=1), 23)) and not Offers._open(night, at(thu, 12))


# ---------- limits, budget, returns ----------
def test_limits_and_budget_and_what_a_return_gives_back(shop):
    t, owner, b = shop
    a = stocked(owner, b, name="A", price="10.000", qty=50)
    p = offer("percent", "50", [a], max_uses=1)
    inv = sell(t, owner, b, [{"product_id": a.id, "qty": 2}])
    line = inv.lines.get()
    assert (inv.total, line.promotions[0]["id"], line.promotions[0]["amount"]) == (D("10.000"), p.id, "10.000")
    assert PromotionUse.objects.get().discount == D("10.000")
    assert pays(b, (a, 1)) == D("10.000")
    sales.credit_note(inv, lines=[(line.id, D("5.000"), 1)], reason="x", refund=sales.PaymentIn("cash", D("5.000")), user=owner)
    assert pays(b, (a, 1)) == D("10.000")            # half came back: the use stays, the money returns to the budget
    assert p.uses.aggregate(s=Sum("discount"))["s"] == D("5.000")
    sales.credit_note(inv, lines=[(line.id, D("5.000"), 1)], reason="x", refund=sales.PaymentIn("cash", D("5.000")), user=owner)
    assert p.uses.aggregate(s=Sum("discount"), n=Sum("uses")) == {"s": D("0.000"), "n": 0}
    assert pays(b, (a, 1)) == D("5.000")
    Promotion.objects.filter(id=p.id).update(max_uses=None, budget=D("7.000"))
    assert pays(b, (a, 2)) == D("13.000")
    sell(t, owner, b, [{"product_id": a.id, "qty": 2}])
    assert pays(b, (a, 2)) == D("20.000")
    ledger_ok()


def test_limit_per_customer_needs_a_customer(shop):
    t, owner, b = shop
    a, c = stocked(owner, b, name="A", price="10.000"), person()
    offer("percent", "50", [a], max_uses_per_customer=1)
    assert pays(b, (a, 1)) == D("10.000")
    assert pays(b, (a, 1), customer_id=c.id) == D("5.000")
    sell(t, owner, b, [{"product_id": a.id}], customer_id=c.id)
    assert pays(b, (a, 1), customer_id=c.id) == D("10.000")


def test_returning_from_a_buy_two_get_one_leaves_no_free_piece(shop):
    t, owner, b = shop
    a = stocked(owner, b, name="A", price="3.000")
    offer("buy_get", "100", [a], buy_qty=2, get_qty=1)
    inv = sell(t, owner, b, [{"product_id": a.id}, {"product_id": a.id}, {"product_id": a.id}])
    assert [x.line_total for x in inv.lines.order_by("id")] == [D("2.000")] * 3


@pytest.mark.django_db(transaction=True)
def test_two_tills_cannot_both_take_the_last_use(shop):
    t, owner, b = shop
    a = stocked(owner, b, name="A", price="10.000", qty=20)
    offer("percent", "50", [a], max_uses=1)
    m = Membership.objects.get(user=owner, tenant=t)
    sales.open_session(b, "0", owner)
    totals = []

    def go():
        try:
            with tenant_context(t.id):
                # KNET is approved for the smaller amount first; the loser is told the price changed
                for amount in ("5.000", "10.000"):
                    try:
                        inv = sales.checkout(sales.CheckoutIn(branch=b, lines=[sales.LineIn(product_id=a.id)], payments=[sales.PaymentIn("cash", D(amount))], expected_total=D(amount)), user=owner, membership=m)
                        totals.append(inv.total)
                        return
                    except Exception as e:
                        if getattr(e, "code", "") != "price_changed":
                            raise
        finally:
            connection.close()
    ts = [Thread(target=go) for _ in range(4)]
    [x.start() for x in ts]
    [x.join() for x in ts]
    assert sorted(totals) == [D("5.000"), D("10.000"), D("10.000"), D("10.000")]


# ---------- coupons ----------
def test_coupon_that_opens_an_offer(shop):
    t, owner, b = shop
    a, c, other = stocked(owner, b, name="A", price="10.000"), person(), person("Omar", "96555550002")
    x = stocked(owner, b, name="X", price="1.000")
    p = offer("percent", "40", [a], needs_code=True)
    today = business_date()
    Coupon.objects.create(code="ONE", kind="promo", value=0, promotion=p, max_uses=1, valid_from=today, valid_to=today)
    Coupon.objects.create(code="SARA", kind="percent", value=10, customer=c, per_customer=1, valid_from=today, valid_to=today)
    assert pays(b, (a, 1)) == D("10.000")
    assert pays(b, (a, 1), coupon_code="one") == D("6.000")
    for lines, kw, err in (([(x, 1)], {"coupon_code": "ONE"}, "coupon_not_for_cart"), ([(a, 1)], {"coupon_code": "SARA"}, "coupon_needs_customer"),
                           ([(a, 1)], {"coupon_code": "SARA", "customer_id": other.id}, "coupon_other_customer")):
        with pytest.raises(DomainError) as e:
            pays(b, *lines, **kw)
        assert e.value.code == err
    inv = sell(t, owner, b, [{"product_id": a.id}], coupon_code="ONE")
    with pytest.raises(DomainError):
        pays(b, (a, 1), coupon_code="ONE")
    sales.credit_note(inv, lines=[(inv.lines.get().id, D("6.000"), 1)], reason="x", refund=None, user=owner)
    assert pays(b, (a, 1), coupon_code="ONE") == D("6.000")           # all of it came back: the code works again
    sell(t, owner, b, [{"product_id": a.id}], coupon_code="SARA", customer_id=c.id)
    with pytest.raises(DomainError) as e:
        pays(b, (a, 1), coupon_code="SARA", customer_id=c.id)
    assert e.value.code == "coupon_used_by_customer"


def test_an_offer_can_refuse_to_meet_a_coupon(shop):
    t, owner, b = shop
    a = stocked(owner, b, name="A", price="10.000")
    p = offer("percent", "20", [a])
    Coupon.objects.create(code="TEN", kind="percent", value=10, valid_from=business_date(), valid_to=business_date())
    assert pays(b, (a, 1), coupon_code="TEN") == D("7.200")
    Promotion.objects.filter(id=p.id).update(with_coupon=False)
    assert pays(b, (a, 1), coupon_code="TEN") == D("9.000")


# ---------- the switch, the salon, the api ----------
def test_nothing_happens_without_the_feature(shop):
    t, owner, b = shop
    a = stocked(owner, b, name="A", price="10.000")
    offer("percent", "50", [a])
    TenantFeature.objects.filter(feature__code="promotions").update(enabled=False)
    assert pays(b, (a, 1)) == D("10.000")
    assert code(client_for(owner, t).get(API + "promotions")) == "feature_disabled"


def test_offers_api(shop):
    t, owner, b = shop
    a, c = stocked(owner, b, name="A", price="10.000"), client_for(owner, t)
    base = {"name_ar": "عرض", "kind": "percent", "value": "20"}
    r = c.post(API + "promotions", {**base, "items": [{"product": a.id}], "branches": [b.id], "weekdays": [6, 1, 1]})
    assert r.status_code == 201, r.json()
    p = r.json()
    assert (p["weekdays"], p["items"][0]["product"], p["used"]) == ([1, 6], a.id, 0)
    for bad in ({"value": "120"}, {"kind": "buy_get"}, {"kind": "mix", "buy_qty": 1}, {"kind": "bundle"}, {"items": [{"role": "in"}]}, {"branches": [999999]},
                {"time_from": "10:00"}, {"valid_from": "2026-02-02", "valid_to": "2026-01-01"}, {"items": [{"product": a.id}, {"product": a.id}]}):
        assert c.post(API + "promotions", {**base, **bad}).status_code == 400, bad
    assert c.patch(f"{API}promotions/{p['id']}", {"weekdays": [], "value": "30"}).json()["value"] == "30.000"
    codes = c.post(f"{API}promotions/{p['id']}/codes", {"count": 50, "prefix": "EID", "valid_from": str(business_date()), "valid_to": str(business_date())}).json()["codes"]
    assert len(set(codes)) == 50 and all(x.startswith("EID") for x in codes)
    assert pays(b, (a, 1), coupon_code=codes[0]) == D("7.000")
    assert code(c.delete(f"{API}promotions/{p['id']}")) == "in_use"
    sell(t, owner, b, [{"product_id": a.id}])
    assert c.get(f"{API}promotions/{p['id']}/uses").json()["results"][0]["discount"] == "3.000"
    cashier = client_for(add_member(t, "c@shop.test", "cashier", b), t)
    assert cashier.get(API + "promotions").status_code == 200
    assert cashier.post(API + "promotions", base).status_code == 403


def test_an_offer_cannot_point_at_another_company(shop, company_a):
    from django.db import IntegrityError, transaction
    t, owner, b = shop
    p = offer("percent", "50", [stocked(owner, b, name="A", price="10.000")])
    with pytest.raises(IntegrityError), transaction.atomic(), connection.cursor() as c:
        c.execute("UPDATE loyalty_promotionitem SET tenant_id = %s WHERE promotion_id = %s", [company_a[0].id, p.id])


# ---------- points ----------
def test_points_rules_referral_and_returns(shop):
    t, owner, b = shop
    LoyaltySettings.objects.create(enabled=True, points_per_kd=10, point_value=D("0.010"), min_redeem=1, earn_min_total=D("5.000"), referral_points=100)
    a, x = stocked(owner, b, name="A", price="10.000", qty=50), stocked(owner, b, name="X", price="10.000", qty=50)
    EarnRule.objects.create(product=a, multiplier=3)
    EarnRule.objects.create(category=ProductCategory.objects.create(name_ar="دخان"), multiplier=0)
    by, c = person(), person("Omar", "96555550002")
    Customer.objects.filter(id=c.id).update(referred_by=by)
    inv = sell(t, owner, b, [{"product_id": a.id}, {"product_id": x.id}], customer_id=c.id)
    assert points.balance(c) == 400 + 100 and points.balance(by) == 100
    sales.credit_note(inv, lines=[(ln.id, ln.line_total, 1) for ln in inv.lines.all()], reason="x", refund=None, user=owner)
    assert points.balance(c) == 0 and points.balance(by) == 0
    small = stocked(owner, b, name="S", price="1.000")
    sell(t, owner, b, [{"product_id": small.id}], customer_id=c.id)
    assert points.balance(c) == 0


def test_points_spent_come_back_with_the_goods(shop):
    t, owner, b = shop
    LoyaltySettings.objects.create(enabled=True, points_per_kd=0, point_value=D("0.010"), min_redeem=1)
    a, c = stocked(owner, b, name="A", price="10.000"), person()
    points.record(c, 400, "adjust")
    inv = sell(t, owner, b, [{"product_id": a.id, "qty": 2}], customer_id=c.id, redeem_points=400)
    assert (inv.total, points.balance(c)) == (D("16.000"), 0)
    line = inv.lines.get()
    sales.credit_note(inv, lines=[(line.id, D("8.000"), 1)], reason="x", refund=None, user=owner)
    assert points.balance(c) == 200
    sales.credit_note(inv, lines=[(line.id, D("8.000"), 1)], reason="x", refund=None, user=owner)
    assert points.balance(c) == 400
    assert PointsEntry.objects.filter(kind="restore").count() == 2


# ---------- gift cards ----------
def card_line(amount="20.000", **kw):
    return {"gift_card": {"amount": D(amount), **kw}}


def sell_card(t, owner, b, amount="20.000", **kw):
    inv = sell(t, owner, b, [card_line(amount, **kw)])
    c = GiftCard.objects.get(sold_on_line__invoice=inv)
    return inv, c, kw.get("code") or gift_cards.read_code(c, owner)


def pay_with(t, owner, b, product, qty, *pays_, **kw):
    m = Membership.objects.get(user=owner, tenant=t)
    return sales.checkout(sales.CheckoutIn(branch=b, lines=[sales.LineIn(product_id=product.id, qty=qty)], payments=[sales.PaymentIn(*x) for x in pays_], **kw), user=owner, membership=m)


def test_gift_card_from_sale_to_the_last_fils(shop):
    t, owner, b = shop
    a = stocked(owner, b, name="A", price="8.000", qty=20)
    inv, card, secret = sell_card(t, owner, b)
    assert balance("GIFT_CARDS") == D("-20.000") and balance("PRODUCT_REVENUE") == 0
    assert secret not in str(GiftCard.objects.values()) and card.last4 == secret[-4:]
    inv2 = pay_with(t, owner, b, a, 1, ("gift", D("8.000"), secret.lower().replace("-", " ")))
    assert (gift_cards.balance(card), inv2.payments.get().reference) == (D("12.000"), f"****{card.last4}")
    pay_with(t, owner, b, a, 2, ("gift", D("12.000"), secret), ("cash", D("4.000")))
    with pytest.raises(DomainError) as e:
        pay_with(t, owner, b, a, 1, ("gift", D("8.000"), secret))
    assert e.value.code == "gift_card_not_enough"
    assert balance("GIFT_CARDS") == 0 and balance("PRODUCT_REVENUE") == D("-24.000")
    books_ok()


def test_goods_bought_with_a_card_are_refunded_to_the_card(shop):
    t, owner, b = shop
    a = stocked(owner, b, name="A", price="8.000", qty=20)
    _, card, secret = sell_card(t, owner, b, "10.000")
    inv = pay_with(t, owner, b, a, 2, ("gift", D("10.000"), secret), ("cash", D("6.000")))
    line = inv.lines.get()
    sales.credit_note(inv, lines=[(line.id, D("8.000"), 1)], reason="x", refund=sales.PaymentIn("cash", D("8.000")), user=owner)
    assert gift_cards.balance(card) == D("2.000")               # 6.000 was paid in cash, so only that comes out of the drawer
    assert inv.payments.get(direction="out", method="cash").amount == D("6.000")
    sales.credit_note(inv, lines=[(line.id, D("8.000"), 1)], reason="x", refund=sales.PaymentIn("gift", D("8.000")), user=owner)
    assert gift_cards.balance(card) == D("10.000")
    books_ok()
    plain = pay_with(t, owner, b, a, 1, ("cash", D("8.000")))
    with pytest.raises(DomainError) as e:
        sales.credit_note(plain, lines=[(plain.lines.get().id, D("8.000"), 1)], reason="x", refund=sales.PaymentIn("gift", D("8.000")), user=owner)
    assert e.value.code == "refund_no_gift_card"


def test_exchange_of_goods_paid_with_a_card(shop):
    t, owner, b = shop
    a, x = stocked(owner, b, name="A", price="8.000"), stocked(owner, b, name="X", price="5.000")
    _, card, secret = sell_card(t, owner, b, "10.000")
    inv = pay_with(t, owner, b, a, 1, ("gift", D("8.000"), secret))
    m = Membership.objects.get(user=owner, tenant=t)
    new = sales.exchange(inv, returns=[(inv.lines.get().id, D("8.000"), 1)], data=sales.CheckoutIn(branch=b, lines=[sales.LineIn(product_id=x.id)]), reason="size", leftover="cash", user=owner, membership=m)
    assert new.total == D("5.000") and gift_cards.balance(card) == D("5.000")     # the 3.000 left goes back to the card, not out of the drawer
    assert not inv.payments.filter(direction="out", method="cash").exists()
    books_ok()


def test_gift_card_rules(shop):
    t, owner, b = shop
    a = stocked(owner, b, name="A", price="8.000", qty=20)
    m = Membership.objects.get(user=owner, tenant=t)
    c = person()

    def refused(fn):
        with pytest.raises(DomainError) as e:
            fn()
        return e.value.code
    inv, card, secret = sell_card(t, owner, b, "10.000")
    again = sales.CheckoutIn(branch=b, lines=[sales.LineIn(**card_line("5.000"))], payments=[sales.PaymentIn("gift", D("5.000"), secret)])
    assert refused(lambda: sales.checkout(again, user=owner, membership=m)) == "gift_card_by_gift_card"
    unpaid = sales.CheckoutIn(branch=b, lines=[sales.LineIn(**card_line("5.000"))], customer_id=c.id)
    assert refused(lambda: sales.checkout(unpaid, user=owner, membership=m)) == "gift_card_needs_payment"
    assert refused(lambda: sell_card(t, owner, b, code="123")) == "gift_card_code_short"
    sell_card(t, owner, b, code="PRINTED-000123")
    assert refused(lambda: sell_card(t, owner, b, code="printed 000123")) == "gift_card_code_taken"
    assert refused(lambda: pay_with(t, owner, b, a, 1, ("gift", D("8.000"), "WRONG-CODE-1234"))) == "gift_card_unknown"
    gift_cards.set_status(card, "blocked", "lost", owner)
    assert refused(lambda: pay_with(t, owner, b, a, 1, ("gift", D("8.000"), secret))) == "gift_card_not_active"
    new = gift_cards.replace(card, code="", reason="lost", user=owner)
    assert gift_cards.balance(card) == 0 and gift_cards.balance(new) == D("10.000")
    assert refused(lambda: pay_with(t, owner, b, a, 1, ("gift", D("8.000"), secret))) == "gift_card_not_active"
    line = inv.lines.get()
    assert refused(lambda: sales.credit_note(inv, lines=[(line.id, line.line_total)], reason="x", refund=None, user=owner)) == "gift_card_used"
    old, dead, s2 = sell_card(t, owner, b, "4.000", expires_on=business_date() - timedelta(days=1))
    assert refused(lambda: pay_with(t, owner, b, a, 1, ("gift", D("4.000"), s2), ("cash", D("4.000")))) == "gift_card_expired"
    line = old.lines.get()
    sales.credit_note(old, lines=[(line.id, line.line_total)], reason="x", refund=sales.PaymentIn("cash", D("4.000")), user=owner)
    assert GiftCard.objects.get(id=dead.id).status == "void"
    books_ok()
    other = Branch.objects.create(legal_entity=LegalEntity.objects.create(name_ar="ثانية", name_en="Other"), name_ar="بعيد", name_en="Far", code="F", business_type="retail")
    with pytest.raises(DomainError) as e:
        gift_cards.take(gift_cards.read_code(new, owner), D("1"), other.legal_entity_id, t.id, other.id, owner)
    assert e.value.code == "gift_card_other_company"


def test_gift_card_code_is_readable_for_a_day_and_entries_are_final(shop):
    from django.db import transaction
    t, owner, b = shop
    _, card, secret = sell_card(t, owner, b)
    GiftCard.objects.filter(id=card.id).update(created_at=timezone.now() - timedelta(hours=25))
    card.refresh_from_db()
    with pytest.raises(DomainError) as e:
        gift_cards.read_code(card, owner)
    assert e.value.code == "gift_card_code_gone" and gift_cards.forget_codes() == 1
    assert gift_cards.find(t.id, secret, owner).id == card.id
    with pytest.raises(Exception), transaction.atomic():
        GiftCardEntry.objects.update(amount=D("999"))


@pytest.mark.django_db(transaction=True)
def test_a_card_is_not_spent_twice_at_once(shop):
    t, owner, b = shop
    a = stocked(owner, b, name="A", price="8.000", qty=20)
    _, card, secret = sell_card(t, owner, b, "8.000")
    out = []

    def go():
        try:
            with tenant_context(t.id):
                out.append(pay_with(t, owner, b, a, 1, ("gift", D("8.000"), secret)).total)
        except DomainError as e:
            out.append(e.code)
        finally:
            connection.close()
    ts = [Thread(target=go) for _ in range(4)]
    [x.start() for x in ts]
    [x.join() for x in ts]
    assert sorted(map(str, out)) == ["8.000"] + ["gift_card_not_enough"] * 3
    assert gift_cards.balance(card) == 0


def test_gift_card_api(shop):
    t, owner, b = shop
    c = client_for(owner, t)
    sales.open_session(b, "0", owner)
    r = c.post(API + "pos/checkout", {"branch_id": b.id, "lines": [{"gift_card": {"amount": "15.000", "recipient": "Mona"}}], "payments": [{"method": "cash", "amount": "15.000"}]})
    assert r.status_code == 201, r.json()
    got = c.post(f"{API}pos/invoices/{r.json()['id']}/gift-cards").json()[0]
    assert got["recipient"] == "Mona" and got["code"] not in str(r.json())
    assert c.post(API + "gift-cards/check", {"code": got["code"]}).json()["balance"] == "15.000"
    lst = c.get(API + "gift-cards").json()
    assert lst["count"] == 1 and list(lst["outstanding"].values()) == ["15.000"]
    new = c.post(f"{API}gift-cards/{got['id']}/replace", {"reason": "lost"}).json()
    assert c.post(f"{API}gift-cards/{new['id']}/code").json()["code"] != got["code"]
    assert code(c.post(API + "gift-cards/check", {"code": "NOPE-NOPE-NOPE"})) == "gift_card_unknown"
    cashier = client_for(add_member(t, "c@shop.test", "cashier", b), t)
    assert cashier.get(API + "gift-cards").status_code == 403 and cashier.post(API + "gift-cards/check", {"code": got["code"]}).status_code == 200
    rep = c.get(API + "reports/sales").json()["stats"]
    assert (rep["sales"], rep["gift_cards"]) == ("0.000", "15.000")


# ---------- credit ----------
def on_credit(t, owner, b, product, qty, customer, paid="0"):
    return pay_with(t, owner, b, product, qty, ("cash", D(paid)), customer_id=customer.id)


def test_credit_limit_of_customer_then_group(shop):
    t, owner, b = shop
    a = stocked(owner, b, name="A", price="10.000", qty=50)
    sales.open_session(b, "0", owner)
    g = CustomerGroup.objects.create(name_ar="جملة", credit_limit=D("25.000"), payment_days=30)
    c = person(group=g)
    on_credit(t, owner, b, a, 2, c)
    with pytest.raises(DomainError) as e:
        on_credit(t, owner, b, a, 1, c)
    assert (e.value.code, e.value.details["left"]) == ("credit_limit_exceeded", "5.000")
    on_credit(t, owner, b, a, 1, c, paid="5.000")
    Customer.objects.filter(id=c.id).update(credit_limit=D("0"))
    c = Customer.objects.get(id=c.id)
    with pytest.raises(DomainError):
        on_credit(t, owner, b, a, 1, c)
    s = receivables.summary(c)
    assert (s["owed"], s["limit"], s["aging"]["current"], len(s["invoices"])) == ("25.000", "0.000", "25.000", 2)
    TenantFeature.objects.filter(feature__code="credit_limits").update(enabled=False)
    on_credit(t, owner, b, a, 1, c)           # as before the feature


def test_payment_on_account_settles_the_oldest_first(shop):
    t, owner, b = shop
    a = stocked(owner, b, name="A", price="10.000", qty=50)
    sales.open_session(b, "0", owner)
    c, api = person(), client_for(owner, t)
    one, two = on_credit(t, owner, b, a, 1, c), on_credit(t, owner, b, a, 2, c)
    r = api.post(f"{API}customers/{c.id}/payments", {"branch_id": b.id, "method": "cash", "amount": "15.000"})
    assert [x["left"] for x in r.json()["paid"]] == ["0.000", "15.000"], r.json()
    assert (sales.invoice_state(one)["balance"], sales.invoice_state(two)["balance"]) == (D("0.000"), D("15.000"))
    assert code(api.post(f"{API}customers/{c.id}/payments", {"branch_id": b.id, "method": "cash", "amount": "15.001"})) == "overpayment"
    st = api.get(f"{API}customers/{c.id}/statement").json()
    assert (st["closing"], [x["kind"] for x in st["rows"]]) == ("15.000", ["invoice", "invoice", "payment", "payment"])
    assert api.get(API + "customers/debtors").json()[0]["owed"] == "15.000"
    books_ok()


def test_who_may_set_credit_terms(shop):
    t, owner, b = shop
    c, api = person(), client_for(owner, t)
    assert api.patch(f"{API}customers/{c.id}/account", {"credit_limit": "50.000", "payment_days": 14}).json()["limit"] == "50.000"
    assert api.patch(f"{API}customers/{c.id}", {"credit_limit": "9999"}).json()["credit_limit"] == "50.000"       # not through the ordinary form
    cashier = client_for(add_member(t, "c@shop.test", "cashier", b), t)
    assert cashier.patch(f"{API}customers/{c.id}/account", {"credit_limit": "9999"}).status_code == 403
    g = CustomerGroup.objects.create(name_ar="G")
    assert cashier.patch(f"{API}retail/customer-groups/{g.id}", {"credit_limit": "9999"}).status_code == 403
    assert cashier.patch(f"{API}retail/customer-groups/{g.id}", {"name_ar": "GG"}).status_code == 200


# ---------- the customer's file ----------
def test_price_agreed_with_one_customer(shop):
    t, owner, b = shop
    a, c = stocked(owner, b, name="A", price="10.000"), person()
    pl = PriceList.objects.create(name="Sara", customer=c)
    PriceListItem.objects.create(price_list=pl, product=a, method="fixed", value=D("8.000"))
    assert Pricer(b, c).price(a).amount == D("8.000") and Pricer(b).price(a).amount == D("10.000")
    assert pays(b, (a, 1), customer_id=c.id) == D("8.000")


def test_joining_duplicates_moves_what_is_alive_and_keeps_documents(shop):
    t, owner, b = shop
    a = stocked(owner, b, name="A", price="10.000", qty=50)
    keep, drop = person("سارة علي"), person("ساره على", "5555550001"[-8:] + "9")
    sales.open_session(b, "0", owner)
    LoyaltySettings.objects.create(enabled=True, points_per_kd=1)
    debt = on_credit(t, owner, b, a, 1, drop)
    paid = sell(t, owner, b, [{"product_id": a.id}], customer_id=drop.id)
    sales.credit_note(paid, lines=[(paid.lines.get().id, D("4.000"))], reason="x", refund=sales.PaymentIn("store", D("4.000")), user=owner)
    had, entity = points.balance(drop), b.legal_entity_id
    assert {x["why"] for x in crm.duplicates()} == {"name"}
    crm.merge(keep, drop, reason="same person", user=owner)
    keep, drop = Customer.objects.get(id=keep.id), Customer.objects.get(id=drop.id)
    assert (drop.is_active, drop.merged_into_id, points.balance(keep), points.balance(drop)) == (False, keep.id, had, 0)
    assert store_credit.balance(keep, entity) == D("4.000") and store_credit.balance(drop, entity) == 0
    assert Invoice.objects.get(id=debt.id).customer_id == drop.id and receivables.owed(keep) == D("10.000")
    sales.collect(debt, [sales.PaymentIn("cash", D("10.000"))], user=owner)
    assert points.balance(keep) == had + 10                 # what the old invoice still earns goes to the one who stays
    again = sell(t, owner, b, [{"product_id": a.id}], customer_id=drop.id)
    assert again.customer_id == keep.id
    api = client_for(owner, t)
    assert [x["id"] for x in api.get(API + "customers", {"q": drop.phone}).json()] == [keep.id]
    h = api.get(f"{API}customers/{keep.id}/history").json()
    assert (h["visits"], h["spent"], h["top"][0]["times"]) == (3, "26.000", 3)
    for bad in ((keep, keep), (keep, drop)):
        with pytest.raises(DomainError):
            crm.merge(*bad, reason="x", user=owner)
    books_ok()


def test_consent_addresses_segments(shop):
    t, owner, b = shop
    api = client_for(owner, t)
    r = api.post(API + "customers", {"full_name": "Company A", "phone": "55550009", "kind": "company", "company_name": "A W.L.L", "tags": ["vip", " vip "], "marketing_opt_in": True})
    assert r.status_code == 201 and r.json()["tags"] == ["vip"], r.json()
    cid = r.json()["id"]
    api.patch(f"{API}customers/{cid}", {"marketing_opt_in": False})
    assert [(e.channel, e.given) for e in ConsentEvent.objects.order_by("id")] == [("marketing", True), ("marketing", False)]
    for n in ("one", "two"):
        assert api.post(f"{API}customers/{cid}/addresses", {"label": n, "details": "Block 1", "is_default": True}).status_code == 201
    assert [x["is_default"] for x in api.get(f"{API}customers/{cid}/addresses").json()] == [True, False]
    a, other = stocked(owner, b, name="A", price="10.000"), person()
    sell(t, owner, b, [{"product_id": a.id, "qty": 2}], customer_id=cid)
    for rules, who in (({"tags": ["vip"]}, [cid]), ({"min_spent": "20"}, [cid]), ({"min_spent": "20.001"}, []), ({"kind": "person"}, [other.id]),
                       ({"min_visits": 1, "within_days": 30}, [cid]), ({"away_days": 10}, []), ({"marketing": True}, [])):
        assert sorted(c.id for c in crm.segment(rules)) == who, rules
    s = api.post(API + "customers/segments", {"name": "VIP", "rules": {"tags": ["vip"], "min_spent": "5"}})
    assert s.status_code == 201, s.json()
    assert api.get(f"{API}customers/segments/{s.json()['id']}").json()["results"][0]["id"] == cid
    assert api.get(API + "customers/segments").json()[0]["count"] == 1 and CustomerSegment.objects.count() == 1


def test_a_salon_has_none_of_it(company_a):
    from apps.identity.models import User
    from tests.conftest import client_for as plain
    c = plain(User.objects.get(email="owner@mykids.test"), company_a[0])
    for path in ("promotions", "gift-cards", "customers/duplicates", "customers/debtors", "customers/segments"):
        assert code(c.get(API + path)) == "feature_disabled", path


def test_branch_manager_makes_offers_for_own_branch_only(shop):
    t, owner, b = shop
    far = second_branch(t)
    from apps.tenancy.models import Role
    role = Role.objects.get(key="branch_manager")
    role.permissions = sorted({*role.permissions, "marketing.manage"})
    role.save()
    c = client_for(add_member(t, "m@shop.test", "branch_manager", b), t)
    body = {"name_ar": "x", "kind": "percent", "value": "5"}
    assert code(c.post(API + "promotions", body)) == "promotion_own_branches"
    assert c.post(API + "promotions", {**body, "branches": [far.id]}).status_code == 403
    assert c.post(API + "promotions", {**body, "branches": [b.id]}).status_code == 201


def test_training_erases_the_new_work(db):
    from apps.identity.models import User
    from apps.tenancy.context import set_context
    from apps.tenancy.services.training import go_live
    from tests.test_features import make_shop
    t = make_shop(training=True)
    set_context(t.id)
    owner, b = User.objects.get(email="owner@shop.test"), Branch.objects.get()
    TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code="gift_cards"), defaults={"enabled": True})
    a, c = stocked(owner, b, name="A", price="10.000"), person()
    p = offer("percent", "50", [a])
    Coupon.objects.create(code="MINE", kind="percent", value=5, customer=c, valid_from=business_date(), valid_to=business_date())
    PriceList.objects.create(name="Sara", customer=c)
    sell_card(t, owner, b)
    sell(t, owner, b, [{"product_id": a.id}], customer_id=c.id)
    go_live(t.id, actor=owner)
    set_context(t.id)
    assert not Customer.objects.exists() and not GiftCard.objects.exists() and not Coupon.objects.exists()
    assert Promotion.objects.get().id == p.id and Product.objects.exists()
    set_context(None)


def test_feature_is_checked_when_selling_a_card(shop):
    t, owner, b = shop
    TenantFeature.objects.filter(feature__code="gift_cards").update(enabled=False)
    with pytest.raises(Exception) as e:
        sell(t, owner, b, [card_line()])
    assert e.value.code == "feature_disabled"


def test_an_expired_card_can_be_given_a_later_last_day(shop):
    t, owner, b = shop
    a, today = stocked(owner, b, price="4.000", qty=9), business_date()
    _, card, secret = sell_card(t, owner, b, "4.000", expires_on=today - timedelta(days=1))
    c = client_for(owner, t)

    def extend(**kw):
        return c.post(f"{API}gift-cards/{card.id}/extend", {"reason": "refund on it", **kw}, format="json")
    assert code(extend(expires_on=str(today - timedelta(days=5)))) == code(extend(expires_on=str(card.expires_on))) == "gift_card_extend_later"
    assert extend(expires_on=str(today + timedelta(days=30))).status_code == 201
    pay_with(t, owner, b, a, 1, ("gift", D("4.000"), secret))
    assert extend(expires_on=None).json()["expires_on"] is None and code(extend(expires_on=str(today))) == "gift_card_extend_later"
