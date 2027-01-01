"""Actual cost per piece (docs/accounting/ACTUAL_COST_DESIGN.md). A product on it is costed by layers in every company, whatever the company's method."""
from importlib import import_module

import django.db.models.deletion
from django.db import migrations, models

from apps.core.db import composite_tenant_fk

BEFORE = import_module("apps.inventory.migrations.0026_stock_layers_integrity")
OF_FIFO = ["tenant_id", "level_id", "root_id", "entered_id", "restored_id", "came_qty", "came_value", "came_written_down", "stands_for_id"]


def was(sql):
    """The function of 0026 as it was, without its trigger."""
    return sql.split("CREATE TRIGGER")[0].replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION")


def frozen(columns):
    args = ", ".join(f"'{c}'" for c in columns)
    return ("DROP TRIGGER stocklayer_frozen ON inventory_stocklayer; CREATE TRIGGER stocklayer_frozen BEFORE UPDATE OR DELETE ON inventory_stocklayer "
            f"FOR EACH ROW EXECUTE FUNCTION accounting_frozen_columns({args});")


# FOR SHARE also of the product: a new level waits for somebody choosing the product's method, and they wait for it.
LEVEL = """
CREATE OR REPLACE FUNCTION inventory_level_method() RETURNS trigger AS $$
BEGIN
  SELECT e.stock_method = 'fifo' OR p.actual_cost INTO NEW.layered
    FROM tenancy_branch b JOIN tenancy_legalentity e ON e.id = b.legal_entity_id JOIN inventory_product p ON p.id = NEW.product_id
    WHERE b.id = NEW.branch_id FOR SHARE OF b, e, p;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
"""
METHOD = """
CREATE OR REPLACE FUNCTION inventory_method_locked() RETURNS trigger AS $$
BEGIN
  UPDATE inventory_stocklevel l SET layered = (NEW.stock_method = 'fifo' OR p.actual_cost) FROM tenancy_branch b, inventory_product p
    WHERE b.id = l.branch_id AND b.legal_entity_id = NEW.id AND p.id = l.product_id;
  IF EXISTS (SELECT 1 FROM inventory_stockmove m JOIN tenancy_branch b ON b.id = m.branch_id WHERE b.legal_entity_id = NEW.id) THEN
    RAISE EXCEPTION 'legal entity % has stock movements: its costing method cannot change', NEW.id USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
"""
BRANCH = """
CREATE OR REPLACE FUNCTION inventory_branch_method() RETURNS trigger AS $$
DECLARE fifo boolean;
BEGIN
  SELECT stock_method = 'fifo' INTO fifo FROM tenancy_legalentity WHERE id = NEW.legal_entity_id FOR SHARE;
  UPDATE inventory_stocklevel l SET layered = fifo FROM inventory_product p WHERE p.id = l.product_id AND NOT p.actual_cost AND l.branch_id = NEW.id AND l.layered <> fifo;
  IF FOUND AND EXISTS (SELECT 1 FROM inventory_stockmove WHERE branch_id = NEW.id) THEN
    RAISE EXCEPTION 'branch % has stock movements: it cannot go to a legal entity with another costing method', NEW.id USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
"""
# Like the company's method: the levels first, so that a first receipt in progress is waited for and then seen.
PRODUCT = """
CREATE FUNCTION inventory_product_method() RETURNS trigger AS $$
BEGIN
  UPDATE inventory_stocklevel l SET layered = (e.stock_method = 'fifo' OR NEW.actual_cost) FROM tenancy_branch b JOIN tenancy_legalentity e ON e.id = b.legal_entity_id
    WHERE b.id = l.branch_id AND l.product_id = NEW.id;
  IF EXISTS (SELECT 1 FROM inventory_stockmove WHERE product_id = NEW.id) THEN
    RAISE EXCEPTION 'product % has stock movements: its costing method cannot change', NEW.id USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER product_actual_cost_locked BEFORE UPDATE ON inventory_product
  FOR EACH ROW WHEN (OLD.actual_cost IS DISTINCT FROM NEW.actual_cost) EXECUTE FUNCTION inventory_product_method();
"""


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0028_serial_bought_back"),
        ("tenancy", "0033_defaults_in_database"),
    ]

    operations = [
        migrations.AddField(
            model_name="product",
            name="actual_cost",
            field=models.BooleanField(db_default=False, default=False),
        ),
        migrations.AddField(
            model_name="stocklayer",
            name="late",
            field=models.DecimalField(
                db_default=0, decimal_places=3, default=0, max_digits=18
            ),
        ),
        migrations.AddField(
            model_name="stocklayer",
            name="serial",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="layers",
                to="inventory.serial",
            ),
        ),
        migrations.AddConstraint(
            model_name="product",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("actual_cost", False), ("track_serial", True), _connector="OR"
                ),
                name="product_actual_cost_needs_serial",
            ),
        ),
        migrations.AddConstraint(
            model_name="stocklayer",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("late", 0), ("serial__isnull", True)),
                    models.Q(("came_qty", 1), ("serial__isnull", False)),
                    _connector="OR",
                ),
                name="stocklayer_serial_is_one_piece",
            ),
        ),
        migrations.AddConstraint(
            model_name="stocklayer",
            constraint=models.UniqueConstraint(
                condition=models.Q(("qty__gt", 0)),
                fields=("serial",),
                name="uniq_stocklayer_open_serial",
            ),
        ),
        composite_tenant_fk("inventory_stocklayer", "serial_id", "inventory_serial"),
        migrations.RunSQL(frozen([*OF_FIFO, "serial_id"]), frozen(OF_FIFO)),
        migrations.RunSQL(LEVEL, was(BEFORE.LEVEL)),
        migrations.RunSQL(METHOD, was(BEFORE.METHOD)),
        migrations.RunSQL(BRANCH, was(BEFORE.BRANCH)),
        migrations.RunSQL(PRODUCT, "DROP TRIGGER product_actual_cost_locked ON inventory_product; DROP FUNCTION inventory_product_method();"),
    ]
