from django.db import migrations

from apps.core.db import composite_tenant_fk


class Migration(migrations.Migration):
    dependencies = [("staff", "0009_commission_corrections")]
    operations = [composite_tenant_fk("staff_commissionentry", "cancels_id", "staff_commissionentry")]
