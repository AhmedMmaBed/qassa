"""An older release running on the migrated database does not know the newest columns, so the database fills them itself."""
import datetime

import pytest
from django.db import connection

from apps.platform.models import Plan, PlatformSettings, SignUp, Subscription
from apps.tenancy.models import Tenant

TENANT = {"in_review": False, "self_opened": False}
SUBSCRIPTION = {"trial_closes": False}
SIGN_UP = {"branch_name": "", "tools_off": []}
SETTINGS = {"signup_open": False, "signup_daily_limit": 20, "lead_numbers": [], "support_numbers": [], "chat_facts": "", "chat_number": "", "chat_on": False}


def insert_without(obj, unknown):
    """Insert the row as a release without the `unknown` columns would."""
    fields = [f for f in obj._meta.local_concrete_fields if f.name not in unknown and not (f.primary_key and obj.pk is None)]
    row = [f.get_db_prep_save(f.pre_save(obj, True), connection) for f in fields]
    q = connection.ops.quote_name
    with connection.cursor() as c:
        c.execute(f"INSERT INTO {q(obj._meta.db_table)} ({', '.join(q(f.column) for f in fields)}) "
                  f"VALUES ({', '.join(['%s'] * len(row))}) RETURNING {q(obj._meta.pk.column)}", row)
        return c.fetchone()[0]


def filled(model, pk, unknown):
    return model._base_manager.filter(pk=pk).values(*unknown).get()


@pytest.mark.django_db
def test_a_company_and_its_subscription():
    pk = insert_without(Tenant(name="Older", slug="older-release"), TENANT)
    assert filled(Tenant, pk, TENANT) == TENANT
    plan = Plan.objects.first()
    day = datetime.date(2026, 12, 1)
    pk = insert_without(Subscription(tenant_id=pk, plan=plan, started_on=day, current_period_end=day), SUBSCRIPTION)
    assert filled(Subscription, pk, SUBSCRIPTION) == SUBSCRIPTION


@pytest.mark.django_db
def test_the_platform_settings():
    PlatformSettings.objects.all().delete()
    assert filled(PlatformSettings, insert_without(PlatformSettings(pk=1), SETTINGS), SETTINGS) == SETTINGS


@pytest.mark.django_db
def test_a_sign_up():
    pk = insert_without(SignUp(secret_hash="x", phone="96555512345", full_name="A", business_name="B", activity="gifts", terms_version="1"), SIGN_UP)
    assert filled(SignUp, pk, SIGN_UP) == SIGN_UP
