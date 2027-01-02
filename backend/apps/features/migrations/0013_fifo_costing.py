"""First in, first out joins the catalogue switched off for everyone. It is opened by a later migration, once a licensed accountant has agreed to the
worked examples (docs/accounting/FIFO_COSTING_DESIGN.md)."""
from django.db import migrations

from apps.features import catalogue


def seed(apps, schema_editor):
    catalogue.sync(lambda name: apps.get_model("features", name))


class Migration(migrations.Migration):
    dependencies = [("features", "0012_accounting_policies")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
