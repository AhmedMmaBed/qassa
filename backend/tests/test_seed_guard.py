import pytest
from django.core.management import CommandError, call_command

pytestmark = pytest.mark.django_db


def test_seed_does_nothing_in_production(settings, monkeypatch):
    from apps.tenancy.models import Tenant
    settings.ENVIRONMENT = "production"
    monkeypatch.setenv("SEED_PASSWORD", "a-long-seed-password-123")
    call_command("seed_dev")   # never fails the deploy, never creates demo salons
    assert not Tenant.objects.exists()


def test_seed_on_staging_requires_explicit_password(settings, monkeypatch):
    settings.ENVIRONMENT = "staging"
    monkeypatch.delenv("SEED_PASSWORD", raising=False)
    with pytest.raises(CommandError, match="SEED_PASSWORD"):
        call_command("seed_dev")
