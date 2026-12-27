"""The made-up grocery of the test copy (seed_shop)."""
import pytest
from django.core.management import CommandError, call_command

from apps.accounting.services.integrity import check_books
from apps.features.models import CashRule, GoodsRule
from apps.features.services import resolve
from apps.identity.models import User
from apps.inventory.models import Product, StockLevel
from apps.platform.models import Plan, Subscription
from apps.tenancy.context import tenant_context
from apps.tenancy.models import LegalEntity, Membership, Tenant
from tests.conftest import client_for, ensure_catalogue, ensure_plans

pytestmark = pytest.mark.django_db


def test_seeds_once_with_goods_that_sell(settings):
    ensure_plans()
    ensure_catalogue()
    call_command("seed_shop")
    call_command("seed_shop")
    assert Tenant.objects.count() == 3
    t = Tenant.objects.get(subscription__plan__code="shop-chains")
    with tenant_context(t.id):
        can = resolve.resolve(t.id).usable
        assert {"retail_pos", "barcode", "warehouses", "gift_cards"} <= can and "pharmacy" not in can
        assert Product.objects.get(name_en="Test apples by weight").type == "weighted"        # else the till shows no scale button
        assert StockLevel.objects.count() == 5 and check_books(LegalEntity.objects.get()) == [] and Membership.objects.filter(tenant=t).count() == 4
        owner = Membership.objects.get(tenant=t, role__key="owner").user
        r = client_for(owner, t).get("/api/v1/retail/scan", {"code": "2000000000015", "branch_id": StockLevel.objects.first().branch_id})
        assert r.status_code == 200, r.content
    assert not CashRule.objects.filter(is_active=True).exists() and not GoodsRule.objects.filter(is_active=True).exists()


def test_each_plan_gives_what_it_sells(settings):
    ensure_plans()
    ensure_catalogue()
    call_command("seed_shop")
    can, shop = {}, {}
    for code in ("shop-basic", "shop-pro"):
        t = shop[code] = Tenant.objects.get(subscription__plan__code=code)
        with tenant_context(t.id):
            can[code] = resolve.resolve(t.id).usable
            assert StockLevel.objects.count() == 5 and check_books(LegalEntity.objects.get()) == []
    assert {"retail_pos", "barcode", "weighed_products", "expiry", "exchanges", "offline_pos"} <= can["shop-basic"]
    assert not {"warehouses", "purchase_orders", "promotions", "gift_cards", "insights", "wholesale_pricing"} & can["shop-basic"]
    assert {"warehouses", "purchase_orders", "promotions", "gift_cards", "insights"} <= can["shop-pro"] and "landed_cost" not in can["shop-pro"]
    t = shop["shop-basic"]
    with tenant_context(t.id):
        owner, branch = Membership.objects.get(tenant=t).user, StockLevel.objects.first().branch_id
    c = client_for(owner, t)
    sold = lambda: c.post("/api/v1/pos/checkout", {"branch_id": branch, "lines": [{"product_id": p, "qty": "1"}], "payments": [{"method": "cash", "amount": "0.450"}]}, format="json", HTTP_IDEMPOTENCY_KEY="plan-sale")
    p = c.get("/api/v1/retail/scan", {"code": "2000000000015", "branch_id": branch}).json()["product"]["id"]
    assert c.post("/api/v1/pos/sessions", {"branch_id": branch, "opening_float": "5"}, format="json").status_code == 201
    r = sold()
    assert r.status_code == 201, r.content
    names = [c.post("/api/v1/pos/registers", {"branch_id": branch, "name": n}, format="json") for n in ("1", "2")]
    assert names[-1].status_code >= 400                                      # one till only
    assert c.post("/api/v1/branches", {"name_ar": "ثان", "code": "B2", "business_type": "retail"}, format="json").status_code >= 400


def test_a_copy_seeded_before_the_shop_plans_moves_to_them(settings):
    ensure_plans()
    ensure_catalogue()
    call_command("seed_shop")
    sub = Subscription.objects.get(tenant__memberships__user__email="owner@baqala.dev", tenant__name="بقالة التجربة")
    Subscription.objects.filter(id=sub.id).update(plan=Plan.objects.get(code="pro"))
    Plan.objects.filter(code="shop-pro").update(monthly_price="31.000")
    call_command("seed_shop")
    sub.refresh_from_db()
    assert sub.plan.code == "shop-chains" and str(Plan.objects.get(code="shop-pro").monthly_price) == "31.000"   # edited prices stay


def test_never_in_production_and_never_without_a_password_on_staging(settings, monkeypatch):
    monkeypatch.delenv("SEED_PASSWORD", raising=False)
    settings.ENVIRONMENT = "production"
    call_command("seed_shop")
    assert not Tenant.objects.exists()
    settings.ENVIRONMENT = "staging"
    with pytest.raises(CommandError):
        call_command("seed_shop")


def test_a_changed_password_reaches_the_made_up_accounts_only(settings, monkeypatch):
    ensure_plans()
    ensure_catalogue()
    settings.ENVIRONMENT = "staging"
    monkeypatch.setenv("SEED_PASSWORD", "First-Pass-2026-aa")
    call_command("seed_shop")
    User.objects.create_user("someone@real-shop.dev", "Their-Own-Pass-2026")
    User.objects.create_user("support@qassa.dev", "First-Pass-2026-aa", is_platform_staff=True, mfa_required=True)
    monkeypatch.setenv("SEED_PASSWORD", "Second-Pass-2026-bb")
    call_command("seed_shop")
    for email in ("owner@baqala.dev", "store@baqala.dev", "owner@pro-shop.dev", "support@qassa.dev"):
        assert User.objects.get(email=email).check_password("Second-Pass-2026-bb")
    assert User.objects.get(email="support@qassa.dev").mfa_required
    assert User.objects.get(email="someone@real-shop.dev").check_password("Their-Own-Pass-2026")
