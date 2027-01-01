"""An exchange with the supplier leaves other pieces on the shelf: the layer they stand for."""

import django.db.models.deletion
from django.db import migrations, models

from apps.core.db import composite_tenant_fk

FROZEN = ["tenant_id", "level_id", "root_id", "entered_id", "restored_id", "came_qty", "came_value", "came_written_down"]


def frozen(columns):
    args = ", ".join(f"'{c}'" for c in columns)
    return ("DROP TRIGGER stocklayer_frozen ON inventory_stocklayer; CREATE TRIGGER stocklayer_frozen BEFORE UPDATE OR DELETE ON inventory_stocklayer "
            f"FOR EACH ROW EXECUTE FUNCTION accounting_frozen_columns({args});")


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0026_stock_layers_integrity"),
    ]

    operations = [
        migrations.AddField(
            model_name="stocklayer",
            name="stands_for",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="inventory.stocklayer",
            ),
        ),
        composite_tenant_fk("inventory_stocklayer", "stands_for_id", "inventory_stocklayer"),
        migrations.RunSQL(frozen([*FROZEN, "stands_for_id"]), frozen(FROZEN)),
    ]
