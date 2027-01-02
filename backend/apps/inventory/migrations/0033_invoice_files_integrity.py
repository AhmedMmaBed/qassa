from django.db import migrations

from apps.core.db import composite_tenant_fk

I = "inventory_"
FKS = [("purchaseinvoicefile", "invoice_id", I + "purchaseinvoice"), ("supplierpayment", "part_of_id", I + "supplierpayment")]


class Migration(migrations.Migration):
    dependencies = [("inventory", "0032_invoice_files")]
    operations = [composite_tenant_fk(I + t, c, r) for t, c, r in FKS]
