"""Database-level tenant integrity for the Phase-1 rewards models: every cross-model reference must point
at a row of the SAME tenant (composite FK on (tenant_id, <fk>)). Mirrors the pattern used elsewhere."""
from django.db import migrations

from apps.core.db import composite_tenant_fk


class Migration(migrations.Migration):
    dependencies = [
        ("loyalty", "0004_loyaltysettings_rewards_enabled_loyaltyprogram_and_more"),
        ("customers", "0001_initial"),
    ]

    operations = [
        composite_tenant_fk("loyalty_loyaltymembership", "program_id", "loyalty_loyaltyprogram"),
        composite_tenant_fk("loyalty_loyaltymembership", "customer_id", "customers_customer"),
        composite_tenant_fk("loyalty_loyaltyprogramversion", "program_id", "loyalty_loyaltyprogram"),
        composite_tenant_fk("loyalty_loyaltyledger", "program_id", "loyalty_loyaltyprogram"),
        composite_tenant_fk("loyalty_loyaltyledger", "membership_id", "loyalty_loyaltymembership"),
        composite_tenant_fk("loyalty_loyaltyledger", "customer_id", "customers_customer"),
    ]
