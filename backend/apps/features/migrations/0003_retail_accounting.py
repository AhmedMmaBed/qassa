"""Retail accounting and sales tax join the catalogue. Retail activities get the first; sales tax is only ever switched on by hand."""
from django.db import migrations

from apps.features import catalogue


def seed(apps, schema_editor):
    catalogue.sync(lambda name: apps.get_model("features", name))
    for a in apps.get_model("features", "Activity").objects.filter(business_type="retail"):
        if "retail_accounting" not in a.features:
            a.features = [*a.features, "retail_accounting"]
            a.save(update_fields=["features"])


class Migration(migrations.Migration):
    dependencies = [("features", "0002_integrity_and_catalogue")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
