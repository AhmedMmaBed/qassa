from django.db import migrations

from apps.core.db import composite_tenant_fk

FKS = [("customers_customer", "referred_by_id", "customers_customer"),
       ("customers_customer", "merged_into_id", "customers_customer"),
       ("customers_customeraddress", "customer_id", "customers_customer"),
       ("customers_consentevent", "customer_id", "customers_customer")]


class Migration(migrations.Migration):
    dependencies = [("customers", "0008_promotions_and_crm"), ("pos", "0013_retail_till_integrity")]
    operations = [composite_tenant_fk(t, c, r) for t, c, r in FKS]
