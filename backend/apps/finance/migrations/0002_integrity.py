from django.db import migrations

from apps.core.db import composite_tenant_fk

FKS = [*[(f"finance_{t}", "legal_entity_id", "tenancy_legalentity") for t in ("taxsetup", "taxrate", "taxfiling", "methodsettlement")],
       ("finance_taxpayment", "filing_id", "finance_taxfiling"), ("finance_methodsettlement", "method_id", "pos_paymentmethod")]


class Migration(migrations.Migration):
    """Rows point only inside their company; filed returns, their payments and settlements cannot be edited or deleted."""
    dependencies = [("finance", "0001_sales_tax"), ("pos", "0017_sales_tax")]
    operations = [composite_tenant_fk(t, c, r) for t, c, r in FKS] + [migrations.RunSQL(
        f"CREATE TRIGGER {t}_immutable BEFORE UPDATE OR DELETE ON {t} FOR EACH ROW EXECUTE FUNCTION pos_immutable();",
        f"DROP TRIGGER {t}_immutable ON {t};") for t in ("finance_taxfiling", "finance_taxpayment", "finance_methodsettlement")]
