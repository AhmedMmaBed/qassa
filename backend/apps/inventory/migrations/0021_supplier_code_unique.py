from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0020_supplier_code")]
    operations = [migrations.AddConstraint(model_name="supplier", constraint=models.UniqueConstraint(
        fields=["tenant", "code"], condition=~models.Q(code=""), name="uniq_supplier_code"))]
