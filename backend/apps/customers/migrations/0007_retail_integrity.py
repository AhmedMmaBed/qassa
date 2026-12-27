from django.db import migrations

from apps.core.db import composite_tenant_fk


class Migration(migrations.Migration):
    dependencies = [("customers", "0006_retail_products")]
    operations = [composite_tenant_fk("customers_customer", "group_id", "customers_customergroup")]
