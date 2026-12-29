"""Customer app beside booking: wallet, visits and their rating, notices, own details. Each customer sees their own and nothing else."""
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.dates import business_date
from apps.core.models import OutboxEvent
from apps.customers.models import Beneficiary, ConsentEvent, Customer
from apps.customers.services import otp
from apps.features.models import Feature, FeatureGrant, TenantFeature
from apps.loyalty.models import Coupon, CustomerPackage, LoyaltyMembership, LoyaltyProgram, LoyaltySettings, PackagePlan, PointsEntry, Promotion
from apps.loyalty.services import engine
from apps.notifications.models import Feedback, MessagingSettings
from apps.pos.models import GiftCard, InvoiceLine, StoreCreditEntry
from apps.pos.services import gift_cards
from apps.tenancy.context import tenant_context
from tests.test_phase3_operations import book, checkout, open_drawer, salon, soon  # noqa: F401

pytestmark = pytest.mark.django_db
A = "/api/v1/app/"
PATHS = ("wallet", "visits", "notices", "me/profile")


@pytest.fixture
def s(salon, settings):  # noqa: F811
    settings.PLATFORM_HOSTS = ["testserver"]
    t = salon["t"]
    for f in ("gift_cards", "store_credit", "coupons", "loyalty", "promotions", "product_catalogue", "customer_groups"):
        feature = Feature.objects.get(code=f)
        FeatureGrant.objects.create(tenant=t, feature=feature, starts_at=timezone.now() - timedelta(days=1), source="addon")
        TenantFeature.objects.update_or_create(tenant=t, feature=feature, defaults={"enabled": True})
    with tenant_context(t.id):
        MessagingSettings.objects.update_or_create(tenant=t, defaults={"feedback": True, "google_review_url": "https://g.page/r/test/review"})
        LoyaltySettings.objects.update_or_create(tenant=t, defaults={"rewards_enabled": True})
        salon["sara"] = Customer.objects.create(full_name="سارة", phone="96555551111")
        salon["mona"] = Customer.objects.create(full_name="منى", phone="96555552222")
    return salon


def app(s, who="sara", tenant=None):
    return APIClient(HTTP_X_SALON=(tenant or s["t"]).slug, HTTP_AUTHORIZATION=f"Customer {otp.issue_token(s['t'], s[who])}")


def buy(s, who="sara", key="k1", **kw):
    if key == "k1":
        open_drawer(s)
    r = checkout(s, s["cashier"], [{"service_id": s["wash"].id}], [{"method": "cash", "amount": "15.000"}], customer_id=s[who].id, key=key, **kw)
    assert r.status_code == 201, r.content
    return r.json()


def test_nothing_without_signing_in_or_at_another_company(s, company_b):
    for p in PATHS:
        assert APIClient(HTTP_X_SALON=s["t"].slug).get(A + p).status_code in (401, 403)
        assert app(s, tenant=company_b[0]).get(A + p).status_code in (401, 403)      # a login is for one company
        assert app(s).get(A + p).status_code == 200


def test_visits_are_the_customers_own_and_rated_once(s):
    inv, other = buy(s), buy(s, "mona", "k2")
    r = app(s).get(A + "visits").json()
    assert [v["id"] for v in r["items"]] == [inv["id"]] and r["next"] is None
    v = r["items"][0]
    assert (v["total"], v["returned"], v["owed"], v["can_rate"], v["rating"]) == ("15.000", "0.000", "0.000", True, None)
    assert [(ln["name_ar"], ln["qty"]) for ln in v["lines"]] == [("غسيل", "1")]
    assert app(s).post(A + f"visits/{other['id']}/rate", {"rating": 1}, format="json").status_code == 404     # someone else's
    assert app(s).post(A + f"visits/{inv['id']}/rate", {"rating": 9}, format="json").status_code == 400
    r = app(s).post(A + f"visits/{inv['id']}/rate", {"rating": 5, "comment": " حلو "}, format="json")
    assert r.status_code == 200 and r.json() == {"rating": 5, "review_url": "https://g.page/r/test/review"}
    r = app(s).post(A + f"visits/{inv['id']}/rate", {"rating": 1}, format="json")
    assert r.json()["error"]["code"] == "feedback_already_rated"
    with tenant_context(s["t"].id):
        assert Feedback.objects.filter(rating__isnull=False).values_list("rating", "comment").get() == (5, "حلو")
    v = app(s).get(A + "visits").json()["items"][0]
    assert v["rating"] == 5 and not v["can_rate"]


def test_rating_follows_the_shops_setting_and_age(s, monkeypatch):
    inv = buy(s)
    rate = lambda: app(s).post(A + f"visits/{inv['id']}/rate", {"rating": 4}, format="json").json()  # noqa: E731
    with tenant_context(s["t"].id):
        MessagingSettings.objects.update(feedback=False)
    assert rate()["error"]["code"] == "feedback_closed" and not app(s).get(A + "visits").json()["items"][0]["can_rate"]
    with tenant_context(s["t"].id):
        MessagingSettings.objects.update(feedback=True)
    monkeypatch.setattr("apps.customers.api.app_more.RATE_WITHIN", timedelta(0))        # an invoice's own time cannot be changed
    assert rate()["error"]["code"] == "feedback_closed"


def test_rated_in_the_app_means_no_whatsapp_request(s):
    from apps.notifications.auto import handle_feedback
    inv = buy(s)
    app(s).post(A + f"visits/{inv['id']}/rate", {"rating": 3}, format="json")
    handle_feedback(OutboxEvent(tenant_id=s["t"].id, payload={"invoice_id": inv["id"]}))
    with tenant_context(s["t"].id):
        assert Feedback.objects.count() == 1 and Feedback.objects.get().rating == 3


def test_visits_come_in_pages(s, monkeypatch):
    monkeypatch.setattr("apps.customers.api.app_more.PAGE", 2)
    ids = [buy(s, key=f"k{n}")["id"] for n in (1, 2, 3)]
    first = app(s).get(A + "visits").json()
    assert [v["id"] for v in first["items"]] == ids[:0:-1] and first["next"] == ids[1]
    rest = app(s).get(A + "visits", {"before": first["next"]}).json()
    assert [v["id"] for v in rest["items"]] == ids[:1] and rest["next"] is None
    assert app(s).get(A + "visits", {"before": "x"}).status_code == 200


def test_stamp_card_join_progress_and_reward(s):
    with tenant_context(s["t"].id):
        p = LoyaltyProgram.objects.create(kind="stamp", name_ar="كرت القص", slug="cut", status="published", rules={"stamps_target": 3, "reward": "قصة مجانية"})
        draft = LoyaltyProgram.objects.create(kind="stamp", name_ar="مسودة", slug="draft", rules={"stamps_target": 3})
    w = app(s).get(A + "wallet").json()
    assert w["cards"] == [] and [j["program_id"] for j in w["joinable"]] == [p.id]
    assert app(s).post(A + f"programs/{draft.id}/join").status_code == 404
    for _ in range(2):
        r = app(s).post(A + f"programs/{p.id}/join")
        assert r.status_code == 200 and len(r.json()["cards"]) == 1
    card = r.json()["cards"][0]
    assert (card["stamps"], card["target"], card["reward_ready"], card["rules"]["reward"]) == (0, 3, False, "قصة مجانية") and "token" not in card
    with tenant_context(s["t"].id):
        engine.earn(LoyaltyMembership.objects.get(), stamps=3)
    assert app(s).get(A + "wallet").json()["cards"][0]["reward_ready"]
    assert [n["kind"] for n in app(s).get(A + "notices").json()["items"]] == ["reward"]
    assert app(s, "mona").get(A + "wallet").json()["cards"] == [] and app(s, "mona").get(A + "notices").json()["items"] == []
    with tenant_context(s["t"].id):
        LoyaltySettings.objects.update(rewards_enabled=False)
    w = app(s).get(A + "wallet").json()
    assert w["cards"] == w["joinable"] == [] and app(s).post(A + f"programs/{p.id}/join").json()["error"]["code"] == "loyalty_disabled_tenant"


def gift(s, who, key, **kw):
    r = checkout(s, s["cashier"], [{"gift_card": {"amount": "10.000", **kw}}], [{"method": "cash", "amount": "10.000"}], customer_id=s[who].id, key=key)
    assert r.status_code == 201, r.content
    with tenant_context(s["t"].id):
        return GiftCard.objects.get(sold_on_line__invoice_id=r.json()["id"])


def test_gift_cards_never_show_the_code_or_what_a_friend_has_left(s):
    open_drawer(s)
    MessagingSettings.unscoped.update(feedback=False)         # no rating notices here
    own, given = gift(s, "sara", "a", expires_on=(business_date() + timedelta(days=5)).isoformat()), gift(s, "sara", "b", recipient="ريم")
    gift(s, "mona", "c")
    gone = gift(s, "sara", "d")
    with tenant_context(s["t"].id):
        gift_cards.set_status(gone, "blocked", "x", s["owner"])
    cards = {g["id"]: g for g in app(s).get(A + "wallet").json()["gift_cards"]}
    assert set(cards) == {own.id, given.id, gone.id}
    assert cards[own.id]["balance"] == "10.000" and cards[given.id]["balance"] is None and cards[gone.id]["state"] == "blocked"
    assert not {"code", "code_hash", "code_enc"} & set(cards[own.id])
    assert [n["kind"] for n in app(s).get(A + "notices").json()["items"]] == ["gift_ending"]
    TenantFeature.objects.filter(feature__code="gift_cards").update(enabled=False)
    assert app(s).get(A + "wallet").json()["gift_cards"] == []


def test_coupons_are_the_customers_own_and_still_usable(s):
    today = business_date()
    kw = dict(kind="percent", value=D("10"), valid_from=today, valid_to=today + timedelta(days=9))
    with tenant_context(s["t"].id):
        Coupon.objects.create(code="SARA10", customer=s["sara"], **kw)
        Coupon.objects.create(code="MONA10", customer=s["mona"], **kw)
        Coupon.objects.create(code="STAFFONLY", **kw)                                  # general: not announced here
        Coupon.objects.create(code="USED", customer=s["sara"], max_uses=1, used_count=1, **kw)
        Coupon.objects.create(code="LATER", customer=s["sara"], kind="percent", value=D("5"), valid_from=today + timedelta(days=2), valid_to=today + timedelta(days=9))
    assert [c["code"] for c in app(s).get(A + "wallet").json()["coupons"]] == ["SARA10"]
    assert app(s).get(A + "notices").json()["items"] == []                              # did not ask for offers
    assert app(s).post(A + "me/profile", {"marketing_opt_in": True}, format="json").status_code == 200
    assert [n["code"] for n in app(s).get(A + "notices").json()["items"]] == ["SARA10"]


def test_offers_shown_are_open_to_this_customer(s):
    from apps.customers.models import CustomerGroup
    with tenant_context(s["t"].id):
        g = CustomerGroup.objects.create(name_ar="جملة")
        mk = lambda name, **k: Promotion.objects.create(name_ar=name, kind="percent", value=D("10"), **k)  # noqa: E731
        mk("للجميع")
        mk("بكود", needs_code=True)
        mk("للجملة", customer_groups=[g.id])
        mk("انتهى", valid_to=business_date() - timedelta(days=1))
        mk("نفد", max_uses=0)
        Customer.objects.filter(id=s["mona"].id).update(group=g)
    assert [o["name_ar"] for o in app(s).get(A + "wallet").json()["offers"]] == ["للجميع"]
    assert {o["name_ar"] for o in app(s, "mona").get(A + "wallet").json()["offers"]} == {"للجميع", "للجملة"}


def test_credit_debt_points_and_a_joined_duplicate(s):
    open_drawer(s)
    r = checkout(s, s["manager"], [{"service_id": s["wash"].id}], [{"method": "cash", "amount": "5.000"}], customer_id=s["mona"].id, credit=True)
    assert r.status_code == 201, r.content
    with tenant_context(s["t"].id):
        StoreCreditEntry.objects.create(legal_entity=s["entity"], customer=s["sara"], amount=D("3.250"), note="opening", created_by=s["owner"])
        LoyaltySettings.objects.update(enabled=True)
        PointsEntry.objects.create(customer=s["sara"], points=40, kind="gift", note="welcome")
    w = app(s).get(A + "wallet").json()
    assert (w["store_credit"], w["owed"]) == ("3.250", "0.000") and [(p["kind"], p["points"]) for p in w["points_history"]] == [("gift", 40)]
    assert app(s, "mona").get(A + "wallet").json()["owed"] == "10.000"
    from apps.customers.services import crm
    with tenant_context(s["t"].id):
        crm.merge(s["sara"], s["mona"], reason="same person", user=s["owner"])
    assert app(s).get(A + "wallet").json()["owed"] == "10.000"
    assert [v["owed"] for v in app(s).get(A + "visits").json()["items"]] == ["10.000"]


def test_notices_for_a_booking_a_package_and_a_visit(s):
    r = book(s, soon(120))
    inv = buy(s)
    with tenant_context(s["t"].id):
        from apps.booking.models import Appointment
        Appointment.objects.filter(id=r.json()["id"]).update(customer=s["sara"])
        plan = PackagePlan.objects.create(name_ar="باقة", service=s["wash"], sessions=5, price=D("50"))
        CustomerPackage.objects.create(customer=s["sara"], plan=plan, service=s["wash"], sold_on_line=InvoiceLine.objects.get(invoice_id=inv["id"]),
                                       sessions_total=5, sessions_left=2, session_value=D("10"), expires_on=business_date() + timedelta(days=3))
    items = app(s).get(A + "notices").json()["items"]
    assert [n["kind"] for n in items] == ["booking", "package_ending", "rate"] and len({n["key"] for n in items}) == 3
    assert items[2]["visit"] == inv["id"]
    assert app(s).get(A + "notices").json()["items"] == items          # the same happening keeps its key
    assert app(s, "mona").get(A + "notices").json()["items"] == []


def test_own_details_and_consent_are_recorded(s):
    with tenant_context(s["t"].id):
        Beneficiary.objects.create(customer=s["sara"], full_name="سارة", relation="self")
    r = app(s).post(A + "me/profile", {"full_name": "سارة علي", "email": "s@example.test", "preferred_language": "en", "marketing_opt_in": True,
                                        "whatsapp_opt_in": False, "phone": "96555559999", "credit_limit": "999", "is_active": False}, format="json")
    assert r.status_code == 200, r.content
    me = r.json()
    assert (me["full_name"], me["phone"], me["preferred_language"], me["marketing_opt_in"], me["whatsapp_opt_in"]) == ("سارة علي", "96555551111", "en", True, False)
    assert me["beneficiaries"][0]["full_name"] == "سارة علي"
    with tenant_context(s["t"].id):
        c = Customer.objects.get(id=s["sara"].id)
        assert c.credit_limit is None and c.is_active and Customer.objects.get(id=s["mona"].id).full_name == "منى"
        assert set(ConsentEvent.objects.values_list("customer_id", "channel", "given", "source")) == {(c.id, "marketing", True, "customer"), (c.id, "service", False, "customer")}
    app(s).post(A + "me/profile", {"marketing_opt_in": True}, format="json")        # no change, no new record
    with tenant_context(s["t"].id):
        assert ConsentEvent.objects.count() == 2
    assert app(s).post(A + "me/profile", {"full_name": " "}, format="json").status_code == 400


def test_a_company_that_may_only_look_takes_no_more_from_its_customers(s):
    t = s["t"]
    mine = book(s, soon(180)).json()["id"]
    with tenant_context(t.id):
        Appointment.objects.filter(id=mine).update(customer=s["sara"], walk_in_name="")
        Customer.objects.filter(id=s["sara"].id).update(whatsapp_opt_in=True, marketing_opt_in=True)
    t.status = t.Status.READ_ONLY
    t.save()
    c = app(s)
    for p in PATHS:
        assert c.get(A + p).status_code == 200
    for p in ("me/beneficiaries", "bookings", "bookings/1/pay", "visits/1/rate", "programs/1/join", "register", "me/profile"):
        r = c.post(A + p, {"full_name": "New"}, format="json")
        assert r.json()["error"]["code"] == "salon_read_only", p
    assert c.post(A + "me/profile", {"marketing_opt_in": True}, format="json").json()["error"]["code"] == "salon_read_only"
    r = c.post(A + "me/profile", {"marketing_opt_in": False, "whatsapp_opt_in": False}, format="json")
    assert r.status_code == 200 and r.json()["marketing_opt_in"] is False
    r = c.post(A + f"bookings/{mine}/cancel")                          # the shop must not wait for them
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert c.post(A + "me/delete").status_code == 204                  # leaving is always possible
