from django.db import migrations

from apps.core.db import composite_tenant_fk

P, U, C = "inventory_product", "inventory_productunit", "inventory_productcategory"
FKS = [(C, "parent_id", C), (P, "parent_id", P), (P, "category_id", C), (P, "brand_id", "inventory_brand"),
       (P, "base_unit_id", "inventory_unit"), (P, "default_supplier_id", "inventory_supplier"),
       (U, "product_id", P), (U, "unit_id", "inventory_unit"),
       ("inventory_barcode", "product_id", P), ("inventory_barcode", "product_unit_id", U),
       ("inventory_bundleitem", "bundle_id", P), ("inventory_bundleitem", "component_id", P),
       ("inventory_supplieritem", "supplier_id", "inventory_supplier"), ("inventory_supplieritem", "product_id", P),
       ("inventory_pricelist", "branch_id", "tenancy_branch"), ("inventory_pricelist", "customer_group_id", "customers_customergroup"),
       ("inventory_pricelistitem", "price_list_id", "inventory_pricelist"), ("inventory_pricelistitem", "product_id", P),
       ("inventory_pricelistitem", "category_id", C), ("inventory_pricelistitem", "product_unit_id", U),
       ("inventory_pricechange", "product_id", P)]


class Migration(migrations.Migration):
    dependencies = [("inventory", "0005_retail_products"), ("customers", "0007_retail_integrity"), ("pos", "0002_integrity")]
    operations = [composite_tenant_fk(t, c, r) for t, c, r in FKS] + [migrations.RunSQL(
        "CREATE TRIGGER inventory_pricechange_immutable BEFORE UPDATE OR DELETE ON inventory_pricechange FOR EACH ROW EXECUTE FUNCTION pos_immutable();",
        "DROP TRIGGER inventory_pricechange_immutable ON inventory_pricechange;")]
