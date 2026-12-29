"""Writing off customers' debts gets its own permission. Additive; behind a feature that starts switched off."""
from django.db import migrations

ROLES = ["owner", "operations_manager", "finance_manager"]


def grant(apps, schema_editor):
    Role = apps.get_model("tenancy", "Role")
    for role in Role.objects.filter(is_system=True, key__in=ROLES):
        role.permissions = sorted({*role.permissions, "customers.writeoff"})
        role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("tenancy", "0024_manager_card")]
    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
