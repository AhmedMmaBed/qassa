"""The management app joins the catalogue, switched off until someone turns it on."""
from django.db import migrations

from apps.features import catalogue


def seed(apps, schema_editor):
    catalogue.sync(lambda name: apps.get_model("features", name))


class Migration(migrations.Migration):
    dependencies = [("features", "0003_retail_accounting")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
