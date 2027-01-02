"""Approving supplier invoices gets its own permission. What it opens is switched off for every company."""
from django.db import migrations

ROLES = ("owner", "finance_manager", "accountant")


def grant(apps, schema_editor):
    Role = apps.get_model("tenancy", "Role")
    for role in Role.objects.filter(is_system=True, key__in=ROLES):
        role.permissions = sorted({*role.permissions, "inventory.bill.approve"})
        role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("tenancy", "0034_shift_closing")]
    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
