"""Online channels, delivery and pharmacy dispensing are listed but not built: nobody can switch them on until they are."""
from django.db import migrations

CODES = ["ecommerce", "delivery", "pharmacy"]


def off(apps, schema_editor):
    apps.get_model("features", "Feature").objects.filter(code__in=CODES).update(is_active=False)


class Migration(migrations.Migration):
    dependencies = [("features", "0004_management_app")]
    operations = [migrations.RunPython(off, migrations.RunPython.noop)]
