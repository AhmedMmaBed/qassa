"""Orders and their approval get their own permissions. Additive; what they open is behind features that start switched off."""
from django.db import migrations

BOTH = ["inventory.order", "inventory.order.approve"]
NEW = {"owner": BOTH, "operations_manager": BOTH, "finance_manager": BOTH, "branch_manager": ["inventory.order"], "inventory_officer": ["inventory.order"]}


def grant(apps, schema_editor):
    Role = apps.get_model("tenancy", "Role")
    for role in Role.objects.filter(is_system=True, key__in=NEW):
        role.permissions = sorted({*role.permissions, *NEW[role.key]})
        role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("tenancy", "0018_stock_permissions")]
    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
