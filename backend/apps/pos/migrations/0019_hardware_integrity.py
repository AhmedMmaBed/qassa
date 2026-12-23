from django.db import migrations

from apps.core.db import composite_tenant_fk

FKS = [("pos_posdisplay", "branch_id", "tenancy_branch"), ("pos_posdisplay", "register_id", "pos_register"),
       ("pos_hardwaredevice", "branch_id", "tenancy_branch"), ("pos_hardwaredevice", "register_id", "pos_register"),
       ("pos_deviceevent", "device_id", "pos_hardwaredevice")]


class Migration(migrations.Migration):
    """Rows point only inside their company."""
    dependencies = [("pos", "0018_hardware_display")]
    operations = [composite_tenant_fk(t, c, r) for t, c, r in FKS]
