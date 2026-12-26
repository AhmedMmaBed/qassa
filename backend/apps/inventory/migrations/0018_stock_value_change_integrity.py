from django.db import migrations

from apps.core.db import composite_tenant_fk

T = "inventory_stockvaluechange"


class Migration(migrations.Migration):
    dependencies = [("inventory", "0017_stock_value_change")]
    operations = [
        *[composite_tenant_fk(T, c, r) for c, r in (("branch_id", "tenancy_branch"), ("warehouse_id", "inventory_warehouse"), ("product_id", "inventory_product"))],
        migrations.RunSQL(f"CREATE TRIGGER {T}_immutable BEFORE UPDATE OR DELETE ON {T} FOR EACH ROW EXECUTE FUNCTION pos_immutable();",
                          f"DROP TRIGGER {T}_immutable ON {T};")]
