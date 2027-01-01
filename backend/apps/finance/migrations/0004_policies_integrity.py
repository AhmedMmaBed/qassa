from django.db import migrations

from apps.core.db import composite_tenant_fk

TABLES = ("finance_accountingpolicy", "finance_policyapproval")


class Migration(migrations.Migration):
    """Choices and approvals point only inside their company, and cannot be edited or deleted."""
    dependencies = [("finance", "0003_accounting_policies")]
    operations = [*[composite_tenant_fk(t, "legal_entity_id", "tenancy_legalentity") for t in TABLES],
                  composite_tenant_fk("finance_accountingpolicy", "withdraws_id", "finance_accountingpolicy"),
                  *[migrations.RunSQL(f"CREATE TRIGGER {t}_immutable BEFORE UPDATE OR DELETE ON {t} FOR EACH ROW EXECUTE FUNCTION pos_immutable();",
                                      f"DROP TRIGGER {t}_immutable ON {t};") for t in TABLES]]
