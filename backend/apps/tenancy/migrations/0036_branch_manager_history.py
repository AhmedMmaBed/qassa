"""Branch managers see the history of what they may already open. Additive; their branches still limit it."""
from django.db import migrations


def grant(apps, schema_editor):
    Role = apps.get_model("tenancy", "Role")
    for role in Role.objects.filter(is_system=True, key="branch_manager"):
        role.permissions = sorted({*role.permissions, "audit.view"})
        role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("tenancy", "0035_bill_approve_permission")]
    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
