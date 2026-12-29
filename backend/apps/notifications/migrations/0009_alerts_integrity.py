from django.db import migrations

from apps.core.db import composite_tenant_fk


class Migration(migrations.Migration):
    dependencies = [("notifications", "0008_alerts")]
    operations = [
        composite_tenant_fk("notifications_alert", "branch_id", "tenancy_branch"),
        composite_tenant_fk("notifications_alert", "member_id", "tenancy_membership"),
        composite_tenant_fk("notifications_alertread", "alert_id", "notifications_alert"),
    ]
