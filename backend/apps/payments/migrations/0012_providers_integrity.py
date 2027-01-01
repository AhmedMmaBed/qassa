"""A payment's account is an account of the same company, held by the database."""
from django.db import migrations

from apps.core.db import composite_tenant_fk


class Migration(migrations.Migration):
    dependencies = [("payments", "0011_providers")]
    operations = [composite_tenant_fk("payments_onlinepayment", "account_id", "payments_gatewayaccount")]
