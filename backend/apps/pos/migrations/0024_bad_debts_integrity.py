"""Write-offs and what comes back on them belong to one company and are never edited."""
from django.db import migrations

from apps.core.db import composite_tenant_fk

FKS = [("pos_baddebt", "invoice_id", "pos_invoice"), ("pos_baddebtback", "bad_debt_id", "pos_baddebt"),
       ("pos_baddebtback", "payment_id", "pos_payment"), ("pos_baddebtback", "credit_note_id", "pos_creditnote")]


class Migration(migrations.Migration):
    dependencies = [("pos", "0023_bad_debts")]
    operations = [composite_tenant_fk(t, c, r) for t, c, r in FKS] + [migrations.RunSQL(
        f"CREATE TRIGGER {t}_immutable BEFORE UPDATE OR DELETE ON {t} FOR EACH ROW EXECUTE FUNCTION pos_immutable();",
        f"DROP TRIGGER {t}_immutable ON {t};") for t in ("pos_baddebt", "pos_baddebtback")]
