"""Transfers and counts get their own permissions. Additive; everything they open is behind features that start switched off."""
from django.db import migrations

ALL4 = ["inventory.transfer", "inventory.transfer.approve", "inventory.count", "inventory.count.approve"]
NEW = {"owner": ALL4, "operations_manager": ALL4, "branch_manager": ALL4, "inventory_officer": ["inventory.transfer", "inventory.count"]}


def grant(apps, schema_editor):
    Role = apps.get_model("tenancy", "Role")
    for role in Role.objects.filter(is_system=True, key__in=NEW):
        role.permissions = sorted({*role.permissions, *NEW[role.key]})
        role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("tenancy", "0017_alter_branch_business_type_and_more")]
    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
