"""Cashiers and branch managers record purchases for their branches. Additive; a permission removed for one person stays removed."""
from django.db import migrations


def grant(apps, schema_editor):
    Role = apps.get_model("tenancy", "Role")
    for role in Role.objects.filter(is_system=True, key__in=["cashier", "branch_manager"]):
        if "inventory.purchase" not in role.permissions:
            role.permissions = sorted([*role.permissions, "inventory.purchase"])
            role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("tenancy", "0015_training_mode")]
    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
