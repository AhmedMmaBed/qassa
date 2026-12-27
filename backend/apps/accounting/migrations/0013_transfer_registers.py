"""Which drawer of a branch cash was moved from or to, when the branch has several registers. Kept as recorded, like the rest of the move (0012)."""
import django.db.models.deletion
from django.db import migrations, models

from apps.core.db import composite_tenant_fk


def register():
    return models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="pos.register")


class Migration(migrations.Migration):
    dependencies = [("accounting", "0012_cash_transfers"), ("pos", "0020_merge_opening_cash")]
    operations = [
        migrations.AddField("cashtransfer", "from_register", register()),
        migrations.AddField("cashtransfer", "to_register", register()),
        composite_tenant_fk("accounting_cashtransfer", "from_register_id", "pos_register"),
        composite_tenant_fk("accounting_cashtransfer", "to_register_id", "pos_register"),
        migrations.RunSQL("CREATE TRIGGER cashtransfer_registers BEFORE UPDATE ON accounting_cashtransfer FOR EACH ROW "
                          "EXECUTE FUNCTION accounting_frozen_columns('from_register_id', 'to_register_id');",
                          "DROP TRIGGER cashtransfer_registers ON accounting_cashtransfer;"),
    ]
