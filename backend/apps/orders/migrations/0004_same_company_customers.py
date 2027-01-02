"""The database itself refuses an order, a price request or a trade link that points at another company's customer or branch."""
from django.db import migrations

from apps.core.db import composite_tenant_fk


class Migration(migrations.Migration):
    dependencies = [("orders", "0003_shop_families"), ("customers", "0001_initial")]
    operations = [composite_tenant_fk("orders_order", "customer_id", "customers_customer"), composite_tenant_fk("orders_quoterequest", "customer_id", "customers_customer"),
                  composite_tenant_fk("orders_quoterequest", "branch_id", "tenancy_branch"), composite_tenant_fk("orders_tradekey", "customer_id", "customers_customer")]
