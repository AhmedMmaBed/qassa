"""Cancelling a commission payout or waiving what an employee owes gets its own permission. Additive. The finance manager,
who pays commissions out, does not get it: the company decides."""
from django.db import migrations

ROLES = ["owner", "operations_manager"]


def grant(apps, schema_editor):
    Role = apps.get_model("tenancy", "Role")
    for role in Role.objects.filter(is_system=True, key__in=ROLES):
        role.permissions = sorted({*role.permissions, "commission.correct"})
        role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("tenancy", "0025_bad_debts")]
    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
