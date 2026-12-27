from django.db import migrations

from apps.core.db import composite_tenant_fk

I, B, W, P = "inventory_", "tenancy_branch", "inventory_warehouse", "inventory_product"
FKS = [(I + "warehouse", "branch_id", B), (I + "stocklocation", "branch_id", B), (I + "stocklocation", "warehouse_id", W),
       (I + "productlocation", "location_id", I + "stocklocation"), (I + "productlocation", "product_id", P),
       (I + "stocklevel", "warehouse_id", W), (I + "stockmove", "warehouse_id", W), (I + "goodsreceipt", "warehouse_id", W),
       (I + "batch", "product_id", P), (I + "batch", "supplier_id", I + "supplier"),
       (I + "batchlevel", "batch_id", I + "batch"),
       (I + "stockmovebatch", "move_id", I + "stockmove"), (I + "stockmovebatch", "batch_id", I + "batch"),
       (I + "serial", "product_id", P), (I + "serial", "branch_id", B), (I + "serial", "warehouse_id", W), (I + "serial", "sold_line_id", "pos_invoiceline"),
       (I + "stockmoveserial", "move_id", I + "stockmove"), (I + "stockmoveserial", "serial_id", I + "serial"),
       (I + "warrantyclaim", "branch_id", B), (I + "warrantyclaim", "serial_id", I + "serial"), (I + "warrantyclaim", "replacement_id", I + "serial"),
       (I + "warrantyevent", "claim_id", I + "warrantyclaim"),
       (I + "stocktransfer", "from_branch_id", B), (I + "stocktransfer", "to_branch_id", B),
       (I + "stocktransfer", "from_warehouse_id", W), (I + "stocktransfer", "to_warehouse_id", W),
       (I + "stocktransferline", "transfer_id", I + "stocktransfer"), (I + "stocktransferline", "product_id", P),
       (I + "stockcount", "branch_id", B), (I + "stockcount", "warehouse_id", W),
       (I + "stockcountmember", "count_id", I + "stockcount"), (I + "stockcountmember", "membership_id", "tenancy_membership"),
       (I + "stockcountline", "count_id", I + "stockcount"), (I + "stockcountline", "product_id", P), (I + "stockcountline", "batch_id", I + "batch"),
       (I + "stockcountentry", "line_id", I + "stockcountline"), (I + "stockcountentry", "serial_id", I + "serial")]
IMMUTABLE = [I + t for t in ("stockmovebatch", "stockmoveserial", "stockcountentry", "warrantyevent")]


class Migration(migrations.Migration):
    dependencies = [("inventory", "0008_warehouses"), ("pos", "0014_warehouses"), ("tenancy", "0017_alter_branch_business_type_and_more")]
    operations = [
        # batch levels point at a level of the same company
        migrations.RunSQL("ALTER TABLE inventory_stocklevel ADD CONSTRAINT uniq_stocklevel_tenant_id UNIQUE (tenant_id, id);",
                          "ALTER TABLE inventory_stocklevel DROP CONSTRAINT uniq_stocklevel_tenant_id;"),
        composite_tenant_fk(I + "batchlevel", "level_id", I + "stocklevel"),
        *[composite_tenant_fk(t, c, r) for t, c, r in FKS],
        *[migrations.RunSQL(f"CREATE TRIGGER {t}_immutable BEFORE UPDATE OR DELETE ON {t} FOR EACH ROW EXECUTE FUNCTION pos_immutable();",
                            f"DROP TRIGGER {t}_immutable ON {t};") for t in IMMUTABLE]]
