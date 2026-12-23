from django.db import migrations

from apps.core.db import composite_tenant_fk

I, B, W, P, S = "inventory_", "tenancy_branch", "inventory_warehouse", "inventory_product", "inventory_supplier"
FKS = [("goodsreceipt", "order_id", I + "purchaseorder"), ("goodsreceiptline", "order_line_id", I + "purchaseorderline"),
       ("supplierbill", "supplier_id", S), ("supplierbill", "branch_id", B), ("supplierpayment", "supplier_return_id", I + "supplierreturn"),
       ("purchaserequest", "branch_id", B), ("purchaserequestline", "request_id", I + "purchaserequest"), ("purchaserequestline", "product_id", P),
       ("rfq", "branch_id", B), ("rfq", "request_id", I + "purchaserequest"), ("rfqline", "rfq_id", I + "rfq"), ("rfqline", "product_id", P),
       ("supplierquote", "rfq_id", I + "rfq"), ("supplierquote", "supplier_id", S),
       ("supplierquoteline", "quote_id", I + "supplierquote"), ("supplierquoteline", "line_id", I + "rfqline"),
       ("purchaseorder", "branch_id", B), ("purchaseorder", "warehouse_id", W), ("purchaseorder", "supplier_id", S),
       ("purchaseorder", "request_id", I + "purchaserequest"), ("purchaseorder", "rfq_id", I + "rfq"),
       ("purchaseorderline", "order_id", I + "purchaseorder"), ("purchaseorderline", "product_id", P),
       ("landedcost", "bill_id", I + "supplierbill"), ("landedcostline", "landed_cost_id", I + "landedcost"),
       ("landedcostline", "receipt_line_id", I + "goodsreceiptline"),
       ("supplierreturn", "receipt_id", I + "goodsreceipt"), ("supplierreturn", "warehouse_id", W),
       ("supplierreturnline", "supplier_return_id", I + "supplierreturn"), ("supplierreturnline", "receipt_line_id", I + "goodsreceiptline"),
       ("supplierrefund", "supplier_return_id", I + "supplierreturn")]
IMMUTABLE = [I + t for t in ("landedcost", "landedcostline", "supplierreturn", "supplierreturnline", "supplierrefund")]


class Migration(migrations.Migration):
    dependencies = [("inventory", "0010_procurement"), ("pos", "0014_warehouses")]
    operations = [
        *[composite_tenant_fk(I + t, c, r) for t, c, r in FKS],
        *[migrations.RunSQL(f"CREATE TRIGGER {t}_immutable BEFORE UPDATE OR DELETE ON {t} FOR EACH ROW EXECUTE FUNCTION pos_immutable();",
                            f"DROP TRIGGER {t}_immutable ON {t};") for t in IMMUTABLE]]
