from django.db import migrations

from apps.core.db import composite_tenant_fk


class Migration(migrations.Migration):
    dependencies = [("inventory", "0021_supplier_code_unique"), ("pos", "0013_retail_till_integrity")]
    operations = [composite_tenant_fk(t, "cash_session_id", "pos_cashsession") for t in ("inventory_supplierpayment", "inventory_supplierrefund")]
