"""Staging-only accounts without MFA: refused in production, closed when the password is removed."""
from django.core.management import call_command

from apps.identity.models import User


def test_production_only_switches_them_off(db, settings, monkeypatch):
    settings.ENVIRONMENT = "production"
    monkeypatch.setenv("E2E_PASSWORD", "a-long-staging-password")
    User.objects.create_user("e2e-owner@qassa.test", "x-long-password-1", full_name="E2E")
    call_command("e2e_users")   # does not fail the deploy
    assert not User.objects.filter(email__startswith="e2e-", is_active=True).exists()


def test_created_without_mfa_then_closed(company_a, settings, monkeypatch):
    from apps.tenancy.models import Tenant
    Tenant.objects.filter(id=company_a[0].id).update(slug="my-kids")
    monkeypatch.setenv("E2E_PASSWORD", "a-long-staging-password")
    call_command("e2e_users")
    u = User.objects.get(email="e2e-owner@qassa.test")
    assert u.is_active and not u.mfa_required and u.memberships.get().role.key == "owner"
    monkeypatch.delenv("E2E_PASSWORD")
    call_command("e2e_users")
    assert not User.objects.filter(email__startswith="e2e-", is_active=True).exists()
