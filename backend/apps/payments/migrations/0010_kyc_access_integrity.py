"""Database-level tenant integrity for KYC access links (F5 defence-in-depth):
a KycAccessLink's (tenant_id, doc_id) must reference a KycDocument of the SAME tenant.
Requires UNIQUE(tenant_id, id) on payments_kycdocument first (trivially satisfied: id is the PK)."""
from django.db import migrations

from apps.core.db import composite_tenant_fk


class Migration(migrations.Migration):
    dependencies = [("payments", "0009_kycaccesslink")]

    operations = [
        migrations.RunSQL(
            sql='CREATE UNIQUE INDEX IF NOT EXISTS "uniq_kycdocument_tenant_id" '
                'ON "payments_kycdocument" ("tenant_id", "id");',
            reverse_sql='DROP INDEX IF EXISTS "uniq_kycdocument_tenant_id";',
        ),
        composite_tenant_fk("payments_kycaccesslink", "doc_id", "payments_kycdocument"),
    ]
