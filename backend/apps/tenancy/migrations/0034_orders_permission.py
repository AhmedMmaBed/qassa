"""orders.manage for the system roles that have it now (additive only)."""
from django.db import migrations

KEYS = ("owner", "operations_manager", "branch_manager", "cashier", "inventory_officer")


def add(apps, schema_editor):
    for role in apps.get_model("tenancy", "Role").objects.filter(is_system=True, key__in=KEYS):
        role.permissions = sorted({*role.permissions, "orders.manage"})
        role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("tenancy", "0033_defaults_in_database")]
    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
