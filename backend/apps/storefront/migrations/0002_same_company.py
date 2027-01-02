"""The database itself refuses a shop, a listing or a photo that points at another company's branch or product."""
from django.db import migrations

from apps.core.db import composite_tenant_fk


class Migration(migrations.Migration):
    dependencies = [("storefront", "0001_initial"), ("inventory", "0006_retail_integrity"), ("tenancy", "0002_same_tenant_fks")]
    operations = [composite_tenant_fk("storefront_shop", "branch_id", "tenancy_branch"), composite_tenant_fk("storefront_listing", "product_id", "inventory_product"),
                  composite_tenant_fk("storefront_photo", "product_id", "inventory_product")]
