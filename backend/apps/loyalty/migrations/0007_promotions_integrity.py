from django.db import migrations

from apps.core.db import composite_tenant_fk

FKS = [("loyalty_coupon", "promotion_id", "loyalty_promotion"),
       ("loyalty_coupon", "customer_id", "customers_customer"),
       ("loyalty_promotionitem", "promotion_id", "loyalty_promotion"),
       ("loyalty_promotionitem", "product_id", "inventory_product"),
       ("loyalty_promotionitem", "category_id", "inventory_productcategory"),
       ("loyalty_promotionitem", "brand_id", "inventory_brand"),
       ("loyalty_earnrule", "product_id", "inventory_product"),
       ("loyalty_earnrule", "category_id", "inventory_productcategory"),
       ("loyalty_earnrule", "brand_id", "inventory_brand"),
       ("loyalty_promotionuse", "promotion_id", "loyalty_promotion"),
       ("loyalty_promotionuse", "invoice_id", "pos_invoice"),
       ("loyalty_promotionuse", "credit_note_id", "pos_creditnote"),
       ("loyalty_promotionuse", "customer_id", "customers_customer")]


class Migration(migrations.Migration):
    dependencies = [("loyalty", "0006_promotions_and_crm"), ("pos", "0013_retail_till_integrity"), ("inventory", "0006_retail_integrity")]
    operations = [composite_tenant_fk(t, c, r) for t, c, r in FKS] + [migrations.RunSQL(
        f"CREATE TRIGGER {t}_immutable BEFORE UPDATE OR DELETE ON {t} FOR EACH ROW EXECUTE FUNCTION pos_immutable();",
        f"DROP TRIGGER {t}_immutable ON {t};") for t in ("loyalty_promotionuse",)]
