from django.db import migrations

from apps.core.db import composite_tenant_fk

FKS = [("branch_id", "tenancy_branch"), ("warehouse_id", "inventory_warehouse"), ("assigned_to_id", "tenancy_membership"), ("count_id", "inventory_stockcount"),
       ("order_id", "inventory_purchaseorder"), ("transfer_id", "inventory_stocktransfer")]


class Migration(migrations.Migration):
    dependencies = [("inventory", "0015_stock_tasks"), ("tenancy", "0021_member_places")]
    operations = [composite_tenant_fk("inventory_stocktask", c, r) for c, r in FKS]
