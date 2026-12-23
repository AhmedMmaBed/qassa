from django.db import migrations

from apps.core.db import composite_tenant_fk

FKS = [("pos_register", "branch_id", "tenancy_branch"), ("pos_cashsession", "register_id", "pos_register"), ("pos_posdevice", "register_id", "pos_register"),
       ("pos_cashmovement", "session_id", "pos_cashsession"), ("pos_creditnote", "cash_session_id", "pos_cashsession"),
       ("pos_storecreditentry", "customer_id", "customers_customer"), ("pos_storecreditentry", "legal_entity_id", "tenancy_legalentity"),
       ("pos_storecreditentry", "payment_id", "pos_payment"),
       ("pos_heldsale", "branch_id", "tenancy_branch"), ("pos_quotation", "branch_id", "tenancy_branch"),
       ("pos_quotation", "customer_id", "customers_customer"), ("pos_quotation", "invoice_id", "pos_invoice")]


class Migration(migrations.Migration):
    dependencies = [("pos", "0012_retail_till"), ("customers", "0007_retail_integrity")]
    operations = [composite_tenant_fk(t, c, r) for t, c, r in FKS] + [migrations.RunSQL(
        f"CREATE TRIGGER {t}_immutable BEFORE UPDATE OR DELETE ON {t} FOR EACH ROW EXECUTE FUNCTION pos_immutable();",
        f"DROP TRIGGER {t}_immutable ON {t};") for t in ("pos_storecreditentry", "pos_cashmovement")]
