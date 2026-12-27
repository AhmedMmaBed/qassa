"""Branch rows stay inside their company, and the starter list of industries, activities and features. No plan and no
existing company gets a new feature here: existing salons keep exactly what they have."""
from django.db import migrations

from apps.core.db import composite_tenant_fk
from apps.features import catalogue


def seed(apps, schema_editor):
    catalogue.sync(lambda name: apps.get_model("features", name))


class Migration(migrations.Migration):
    dependencies = [("features", "0001_initial"), ("tenancy", "0017_alter_branch_business_type_and_more")]
    operations = [
        composite_tenant_fk("features_branchprofile", "branch_id", "tenancy_branch"),
        composite_tenant_fk("features_branchfeature", "branch_id", "tenancy_branch"),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
