from django.db import migrations

from apps.core.db import composite_tenant_fk

T = "finance_estimatereview"


class Migration(migrations.Migration):
    """Answers point only inside their company, and cannot be edited or deleted."""
    dependencies = [("finance", "0005_estimate_reviews")]
    operations = [composite_tenant_fk(T, "legal_entity_id", "tenancy_legalentity"), composite_tenant_fk(T, "fiscal_year_id", "accounting_fiscalyear"),
                  composite_tenant_fk(T, "entry_id", "accounting_journalentry"),
                  migrations.RunSQL(f"CREATE TRIGGER {T}_immutable BEFORE UPDATE OR DELETE ON {T} FOR EACH ROW EXECUTE FUNCTION pos_immutable();",
                                    f"DROP TRIGGER {T}_immutable ON {T};")]
