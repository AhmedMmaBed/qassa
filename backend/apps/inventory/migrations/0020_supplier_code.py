"""Every supplier gets a number of its own (from 3001, in the order they were added); products already there keep their codes."""
from collections import defaultdict

from django.db import migrations, models


def number(apps, schema_editor):
    Supplier = apps.get_model("inventory", "Supplier")
    last = defaultdict(lambda: 3000)
    rows = []
    for s in Supplier._base_manager.order_by("id").only("id", "tenant_id"):
        last[s.tenant_id] += 1
        s.code = str(last[s.tenant_id])
        rows.append(s)
    Supplier._base_manager.bulk_update(rows, ["code"], batch_size=1000)


class Migration(migrations.Migration):
    dependencies = [("inventory", "0019_product_restricted")]
    operations = [
        migrations.AddField(model_name="supplier", name="code", field=models.CharField(blank=True, default="", max_length=6), preserve_default=False),
        migrations.RunPython(number, migrations.RunPython.noop),
    ]
