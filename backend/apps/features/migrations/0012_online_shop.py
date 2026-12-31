"""The online shop is built as far as showing products. It is in no plan, so it stays off until the platform grants it to a company."""
from django.db import migrations


def on(apps, schema_editor):
    apps.get_model("features", "Feature").objects.filter(code="ecommerce").update(is_active=True)


def off(apps, schema_editor):
    apps.get_model("features", "Feature").objects.filter(code="ecommerce").update(is_active=False)


class Migration(migrations.Migration):
    dependencies = [("features", "0011_bad_debts")]
    operations = [migrations.RunPython(on, off)]
