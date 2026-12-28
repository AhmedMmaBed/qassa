"""Social media marketing joins the catalogue: in no plan, so off until the platform grants it to a company."""
from django.db import migrations

from apps.features import catalogue


def seed(apps, schema_editor):
    catalogue.sync(lambda name: apps.get_model("features", name))


class Migration(migrations.Migration):
    dependencies = [("features", "0009_goods_rules_draft")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
