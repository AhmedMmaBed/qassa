"""The database itself refuses a listing that points at another company's size chart."""
from django.db import migrations

from apps.core.db import composite_tenant_fk


class Migration(migrations.Migration):
    dependencies = [("storefront", "0005_shop_families")]
    operations = [composite_tenant_fk("storefront_listing", "size_chart_id", "storefront_sizechart")]
