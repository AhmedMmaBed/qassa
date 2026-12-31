"""Approving the company's accounting policies gets its own permission, for the owner and those who keep the books. Additive."""
from django.db import migrations

ROLES = ["owner", "finance_manager", "accountant"]


def grant(apps, schema_editor):
    Role = apps.get_model("tenancy", "Role")
    for role in Role.objects.filter(is_system=True, key__in=ROLES):
        role.permissions = sorted({*role.permissions, "accounting.policies.approve"})
        role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("tenancy", "0027_branch_till_settings")]
    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
