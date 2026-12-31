"""The database itself refuses an order that points at another company's branch, product or invoice."""
from django.db import migrations

from apps.core.db import composite_tenant_fk


class Migration(migrations.Migration):
    dependencies = [("orders", "0001_initial"), ("inventory", "0006_retail_integrity"), ("tenancy", "0002_same_tenant_fks"), ("pos", "0002_integrity")]
    operations = [composite_tenant_fk("orders_order", "branch_id", "tenancy_branch"), composite_tenant_fk("orders_order", "invoice_id", "pos_invoice"),
                  composite_tenant_fk("orders_orderline", "order_id", "orders_order"), composite_tenant_fk("orders_orderline", "product_id", "inventory_product")]
