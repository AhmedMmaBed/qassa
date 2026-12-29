from django.db import migrations

from apps.core.db import composite_tenant_fk


class Migration(migrations.Migration):
    dependencies = [("staff", "0007_commission_payout_method"), ("pos", "0007_alter_payment_method")]
    operations = [composite_tenant_fk("staff_commissionentry", "cash_session_id", "pos_cashsession")]
