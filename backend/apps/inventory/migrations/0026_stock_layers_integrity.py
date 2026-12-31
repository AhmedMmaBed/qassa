"""The database's own guards for first-in-first-out costing (docs/accounting/FIFO_COSTING_DESIGN.md). No existing row is changed."""
from django.db import migrations

from apps.core.db import composite_tenant_fk

LAYER, USE, MOVE = "inventory_stocklayer", "inventory_layeruse", "inventory_stockmove"
FKS = [(LAYER, "level_id", "inventory_stocklevel"), (LAYER, "root_id", MOVE), (LAYER, "entered_id", MOVE), (LAYER, "restored_id", USE),
       (USE, "move_id", MOVE), (USE, "layer_id", LAYER), (USE, "exchange_id", MOVE), (USE, "undoes_id", USE), ("inventory_goodsreceiptline", "move_id", MOVE)]
FROZEN = ["tenant_id", "level_id", "root_id", "entered_id", "restored_id", "came_qty", "came_value", "came_written_down"]

# A new level takes the method of its legal entity. FOR SHARE: it waits for somebody choosing the method or moving the branch, and they wait for it.
LEVEL = """
CREATE FUNCTION inventory_level_method() RETURNS trigger AS $$
BEGIN
  SELECT e.stock_method = 'fifo' INTO NEW.layered FROM tenancy_branch b JOIN tenancy_legalentity e ON e.id = b.legal_entity_id
    WHERE b.id = NEW.branch_id FOR SHARE OF b, e;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER stocklevel_method BEFORE INSERT ON inventory_stocklevel FOR EACH ROW EXECUTE FUNCTION inventory_level_method();
"""

# The levels are changed before looking for movements: a first receipt in progress holds one of them, so it is waited for and then seen.
METHOD = """
CREATE FUNCTION inventory_method_locked() RETURNS trigger AS $$
BEGIN
  UPDATE inventory_stocklevel l SET layered = (NEW.stock_method = 'fifo') FROM tenancy_branch b WHERE b.id = l.branch_id AND b.legal_entity_id = NEW.id;
  IF EXISTS (SELECT 1 FROM inventory_stockmove m JOIN tenancy_branch b ON b.id = m.branch_id WHERE b.legal_entity_id = NEW.id) THEN
    RAISE EXCEPTION 'legal entity % has stock movements: its costing method cannot change', NEW.id USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER legalentity_method_locked BEFORE UPDATE ON tenancy_legalentity
  FOR EACH ROW WHEN (OLD.stock_method IS DISTINCT FROM NEW.stock_method) EXECUTE FUNCTION inventory_method_locked();
"""

# A branch that goes to an entity with the other method takes that method, as long as nothing was costed yet.
BRANCH = """
CREATE FUNCTION inventory_branch_method() RETURNS trigger AS $$
DECLARE fifo boolean;
BEGIN
  SELECT stock_method = 'fifo' INTO fifo FROM tenancy_legalentity WHERE id = NEW.legal_entity_id FOR SHARE;
  UPDATE inventory_stocklevel SET layered = fifo WHERE branch_id = NEW.id AND layered <> fifo;
  IF FOUND AND EXISTS (SELECT 1 FROM inventory_stockmove WHERE branch_id = NEW.id) THEN
    RAISE EXCEPTION 'branch % has stock movements: it cannot go to a legal entity with another costing method', NEW.id USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER branch_stock_method BEFORE UPDATE ON tenancy_branch
  FOR EACH ROW WHEN (OLD.legal_entity_id IS DISTINCT FROM NEW.legal_entity_id) EXECUTE FUNCTION inventory_branch_method();
"""


class Migration(migrations.Migration):
    dependencies = [("inventory", "0025_stock_layers"), ("accounting", "0010_integrity_guards"), ("tenancy", "0028_stock_method")]
    operations = [
        *[composite_tenant_fk(t, c, r) for t, c, r in FKS],
        migrations.RunSQL(f"CREATE TRIGGER {USE}_immutable BEFORE UPDATE OR DELETE ON {USE} FOR EACH ROW EXECUTE FUNCTION pos_immutable();",
                          f"DROP TRIGGER {USE}_immutable ON {USE};"),
        migrations.RunSQL(f"CREATE TRIGGER stocklayer_frozen BEFORE UPDATE OR DELETE ON {LAYER} FOR EACH ROW EXECUTE FUNCTION accounting_frozen_columns("
                          + ", ".join(f"'{c}'" for c in FROZEN) + ");", f"DROP TRIGGER stocklayer_frozen ON {LAYER};"),
        migrations.RunSQL(LEVEL, "DROP TRIGGER stocklevel_method ON inventory_stocklevel; DROP FUNCTION inventory_level_method();"),
        migrations.RunSQL(METHOD, "DROP TRIGGER legalentity_method_locked ON tenancy_legalentity; DROP FUNCTION inventory_method_locked();"),
        migrations.RunSQL(BRANCH, "DROP TRIGGER branch_stock_method ON tenancy_branch; DROP FUNCTION inventory_branch_method();"),
    ]
