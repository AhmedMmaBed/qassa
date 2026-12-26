"""The made-up grocery of the test copy (seed_shop)."""
import pytest
from django.core.management import CommandError, call_command

from apps.accounting.services.integrity import check_books
from apps.features.models import CashRule, GoodsRule
from apps.features.services import resolve
from apps.inventory.models import StockLevel
from apps.tenancy.context import tenant_context
from apps.tenancy.models import LegalEntity, Membership, Tenant
from tests.conftest import client_for, ensure_catalogue, ensure_plans

pytestmark = pytest.mark.django_db


def test_seeds_once_with_goods_that_sell(settings):
    ensure_plans()
    ensure_catalogue()
    call_command("seed_shop")
    call_command("seed_shop")
    t = Tenant.objects.get()
    with tenant_context(t.id):
        can = resolve.resolve(t.id).usable
        assert {"retail_pos", "barcode", "warehouses", "gift_cards"} <= can and "pharmacy" not in can
        assert StockLevel.objects.count() == 5 and check_books(LegalEntity.objects.get()) == [] and Membership.objects.count() == 4
        owner = Membership.objects.get(role__key="owner").user
        r = client_for(owner, t).get("/api/v1/retail/scan", {"code": "2000000000015", "branch_id": StockLevel.objects.first().branch_id})
        assert r.status_code == 200, r.content
    assert not CashRule.objects.filter(is_active=True).exists() and not GoodsRule.objects.filter(is_active=True).exists()


def test_never_in_production_and_never_without_a_password_on_staging(settings, monkeypatch):
    monkeypatch.delenv("SEED_PASSWORD", raising=False)
    settings.ENVIRONMENT = "production"
    call_command("seed_shop")
    assert not Tenant.objects.exists()
    settings.ENVIRONMENT = "staging"
    with pytest.raises(CommandError):
        call_command("seed_shop")
