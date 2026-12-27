from django.db import migrations

from apps.core.db import composite_tenant_fk

FKS = [("pos_giftcard", "legal_entity_id", "tenancy_legalentity"),
       ("pos_giftcard", "customer_id", "customers_customer"),
       ("pos_giftcard", "sold_on_line_id", "pos_invoiceline"),
       ("pos_giftcard", "replaces_id", "pos_giftcard"),
       ("pos_giftcardentry", "card_id", "pos_giftcard"),
       ("pos_giftcardentry", "payment_id", "pos_payment")]


class Migration(migrations.Migration):
    dependencies = [("pos", "0015_promotions_and_crm")]
    operations = [composite_tenant_fk(t, c, r) for t, c, r in FKS] + [migrations.RunSQL(
        f"CREATE TRIGGER {t}_immutable BEFORE UPDATE OR DELETE ON {t} FOR EACH ROW EXECUTE FUNCTION pos_immutable();",
        f"DROP TRIGGER {t}_immutable ON {t};") for t in ("pos_giftcardentry",)]
