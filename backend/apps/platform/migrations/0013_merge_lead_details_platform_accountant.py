from django.db import migrations


class Migration(migrations.Migration):
    """Two branches each added a 0012; they touch different models."""

    dependencies = [
        ("platform", "0012_lead_details"),
        ("platform", "0012_platform_accountant"),
    ]

    operations = []
