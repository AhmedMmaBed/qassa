from django.db import migrations

from apps.core.db import composite_tenant_fk

FKS = [("inventory_pricelist", "customer_id", "customers_customer")]


class Migration(migrations.Migration):
    dependencies = [("inventory", "0012_promotions_and_crm"), ("customers", "0008_promotions_and_crm")]
    operations = [composite_tenant_fk(t, c, r) for t, c, r in FKS]
