from django.db import migrations

from apps.core.db import composite_tenant_fk

I = "inventory_"
FKS = [("purchaseinvoice", "branch_id", "tenancy_branch"), ("purchaseinvoice", "warehouse_id", I + "warehouse"), ("purchaseinvoice", "supplier_id", I + "supplier"),
       ("purchaseinvoice", "order_id", I + "purchaseorder"), ("purchaseinvoiceline", "invoice_id", I + "purchaseinvoice"), ("purchaseinvoiceline", "product_id", I + "product"),
       ("purchaseinvoiceline", "order_line_id", I + "purchaseorderline"), ("invoicereceipt", "invoice_id", I + "purchaseinvoice"),
       ("invoicereceipt", "receipt_id", I + "goodsreceipt"), ("invoicereceiptline", "receipt_line_id", I + "goodsreceiptline"),
       ("invoicereceiptline", "invoice_line_id", I + "purchaseinvoiceline"), ("supplierbill", "invoice_id", I + "purchaseinvoice"),
       ("invoicereplacement", "invoice_id", I + "purchaseinvoice"), ("invoicereplacement", "supplier_return_id", I + "supplierreturn")]


class Migration(migrations.Migration):
    dependencies = [("inventory", "0030_purchase_invoice"), ("tenancy", "0035_bill_approve_permission")]
    operations = [composite_tenant_fk(I + t, c, r) for t, c, r in FKS]
