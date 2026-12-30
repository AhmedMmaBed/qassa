"""Which bank a move is from or to, kept as recorded like the rest of the move (0012), and the bank customers' transfers arrive in."""

import django.db.models.deletion
from django.db import migrations, models

from apps.core.db import composite_tenant_fk


class Migration(migrations.Migration):

    dependencies = [
        ("accounting", "0013_transfer_registers"),
        ("tenancy", "0025_bad_debts"),
    ]

    operations = [
        migrations.AddField(
            model_name="account",
            name="takes_transfers",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="cashtransfer",
            name="from_bank",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="accounting.account",
            ),
        ),
        migrations.AddField(
            model_name="cashtransfer",
            name="to_bank",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="accounting.account",
            ),
        ),
        migrations.AddConstraint(
            model_name="account",
            constraint=models.UniqueConstraint(
                condition=models.Q(("takes_transfers", True)),
                fields=("legal_entity",),
                name="uniq_account_transfers",
            ),
        ),
        composite_tenant_fk("accounting_cashtransfer", "from_bank_id", "accounting_account"),
        composite_tenant_fk("accounting_cashtransfer", "to_bank_id", "accounting_account"),
        migrations.RunSQL("CREATE TRIGGER cashtransfer_banks BEFORE UPDATE ON accounting_cashtransfer FOR EACH ROW "
                          "EXECUTE FUNCTION accounting_frozen_columns('from_bank_id', 'to_bank_id');",
                          "DROP TRIGGER cashtransfer_banks ON accounting_cashtransfer;"),
    ]
