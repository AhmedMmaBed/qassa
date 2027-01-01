"""Online payments become something a company subscribes to: in no plan, so off until the platform grants it.
A company that already started opening its account with the payment company keeps it, as a free add-on."""
from django.db import migrations
from django.utils import timezone

from apps.features import catalogue


def seed(apps, schema_editor):
    get = lambda name: apps.get_model("features", name)      # noqa: E731
    catalogue.sync(get)
    feature = get("Feature").objects.get(code="online_payments")
    Account = apps.get_model("payments", "GatewayAccount")
    for tenant_id in Account._base_manager.exclude(status="not_started").values_list("tenant_id", flat=True).distinct():
        if not get("FeatureGrant").objects.filter(tenant_id=tenant_id, feature=feature, ended_at__isnull=True).exists():
            get("FeatureGrant").objects.create(tenant_id=tenant_id, feature=feature, source="addon", starts_at=timezone.now(),
                                               note="had online payments before they became a subscription")
        get("TenantFeature").objects.update_or_create(tenant_id=tenant_id, feature=feature, defaults={"enabled": True})


class Migration(migrations.Migration):
    dependencies = [("features", "0012_accounting_policies"), ("payments", "0010_kyc_access_integrity")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
