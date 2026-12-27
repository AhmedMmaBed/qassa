"""Credit limits, joining duplicates and gift cards get their own permissions. Additive; behind features that start switched off."""
from django.db import migrations

NEW = {"owner": ["customers.credit", "customers.merge", "pos.giftcards.manage"],
       "operations_manager": ["customers.credit", "customers.merge", "pos.giftcards.manage"],
       "finance_manager": ["customers.credit", "customers.view", "pos.giftcards.manage"]}


def grant(apps, schema_editor):
    Role = apps.get_model("tenancy", "Role")
    for role in Role.objects.filter(is_system=True, key__in=NEW):
        role.permissions = sorted({*role.permissions, *NEW[role.key]})
        role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("tenancy", "0019_purchase_order_permissions")]
    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
