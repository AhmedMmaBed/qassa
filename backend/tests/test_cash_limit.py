"""The legal cash limit: a sale above it takes no cash, not even part of it, at checkout or later."""
import pytest

from apps.platform.models import PlatformSettings
from apps.identity.models import User
from apps.pos.models import Invoice
from apps.tenancy.context import tenant_context

from .conftest import client_for
from .test_offline import device, drawer, receipt, sync
from .test_phase3_operations import checkout, open_drawer, salon  # noqa: F401

pytestmark = pytest.mark.django_db
CARD = {"method": "knet", "reference": "A1"}


@pytest.fixture
def limit(db):
    PlatformSettings.get()
    PlatformSettings.objects.update(cash_limit="10.000")


def refused(r):
    return r.status_code == 422 and r.json()["error"]["code"] == "cash_over_limit"


def wash(s, payments, key, user="cashier", **extra):   # 15.000
    return checkout(s, s[user], [{"service_id": s["wash"].id}], payments, key=key, **extra)


def test_no_part_of_a_sale_above_the_limit_is_cash(salon, limit):  # noqa: F811
    s = salon
    open_drawer(s)
    assert refused(wash(s, [{"method": "cash", "amount": "15.000"}], "all"))
    assert refused(wash(s, [{"method": "cash", "amount": "5.000"}, {**CARD, "amount": "10.000"}], "split"))
    with tenant_context(s["t"].id):
        assert not Invoice.objects.exists()
    assert wash(s, [{**CARD, "amount": "15.000"}], "card").status_code == 201


def test_up_to_the_limit_is_cash_and_a_tip_is_not_part_of_the_sale(salon, limit):  # noqa: F811
    s = salon
    open_drawer(s)
    r = checkout(s, s["cashier"], [{"service_id": s["cut"].id, "qty": 2}], [{"method": "cash", "amount": "11.000"}], key="ten", tip="1.000", tip_staff_id=s["staff"][0].id)
    assert r.status_code == 201, r.content


def test_paying_later_or_in_parts_does_not_go_around_it(salon, limit):  # noqa: F811
    s = salon
    open_drawer(s)
    c = client_for(s["manager"], s["t"])
    cust = c.post("/api/v1/customers", {"full_name": "نورة", "phone": "55511122"}, format="json").json()["id"]
    assert refused(wash(s, [{"method": "cash", "amount": "5.000"}], "part", user="manager", customer_id=cust))
    inv = wash(s, [], "credit", user="manager", customer_id=cust).json()

    def collect(payment, key):
        return c.post(f"/api/v1/pos/invoices/{inv['id']}/payments", {"payments": [payment]}, format="json", HTTP_IDEMPOTENCY_KEY=key)
    assert refused(collect({"method": "cash", "amount": "5.000"}, "c1"))
    assert collect({**CARD, "amount": "5.000"}, "c2").status_code == 201


def test_a_sale_made_without_internet_is_kept_for_review(salon, limit):  # noqa: F811
    s = salon
    drawer(s)
    dev = device(s)
    out = sync(s, dev, receipt(dev, 1, [{"service_id": s["wash"].id, "unit_price": "15.000"}], "15.000"),
               receipt(dev, 2, [{"service_id": s["cut"].id, "unit_price": "5.000"}], "5.000"))
    assert [(x["status"], x["flags"]) for x in out] == [("review", ["cash_over_limit"]), ("synced", [])]
    assert out[0]["invoice_number"]


def test_the_platform_sets_it_and_every_till_reads_it(salon):  # noqa: F811
    s = salon
    open_drawer(s)
    till = client_for(s["cashier"], s["t"])
    bundle = f"/api/v1/pos/offline/bundle?branch_id={s['b']['HAW'].id}"
    assert till.get("/api/v1/salon-settings").json()["cash_limit"] == till.get(bundle).json()["cash_limit"] == "0.000"
    assert wash(s, [{"method": "cash", "amount": "15.000"}], "off").status_code == 201        # off until it is set
    ops = client_for(User.objects.create_user("ops@limit.test", "Ops-Pass-2026!!", is_platform_staff=True))
    assert ops.patch("/api/v1/platform/settings", {"cash_limit": "-1"}, format="json").status_code == 400
    assert ops.patch("/api/v1/platform/settings", {"cash_limit": "10"}, format="json").status_code == 200
    assert till.get("/api/v1/salon-settings").json()["cash_limit"] == till.get(bundle).json()["cash_limit"] == "10.000"
    # a salon cannot change it for itself
    client_for(s["owner"], s["t"]).patch("/api/v1/salon-settings", {"cash_limit": "0"}, format="json")
    assert refused(wash(s, [{"method": "cash", "amount": "15.000"}], "on"))
