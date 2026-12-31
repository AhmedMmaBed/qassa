"""A branch that has worked stays in its legal entity. Its entries, invoices and stock belong to that entity's books: moved to
another one, neither set of books would agree with its documents. A branch that has recorded nothing can still move."""
from django.db import migrations

# FOR UPDATE waits for whoever is recording the branch's first document (a new row holds the branch FOR KEY SHARE).
SQL = """
CREATE FUNCTION branch_keeps_its_company() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM 1 FROM tenancy_branch WHERE id = OLD.id FOR UPDATE;
  IF EXISTS (SELECT 1 FROM accounting_journalline WHERE branch_id = OLD.id)
     OR EXISTS (SELECT 1 FROM inventory_stockmove WHERE branch_id = OLD.id)
     OR EXISTS (SELECT 1 FROM pos_invoice WHERE branch_id = OLD.id)
     OR EXISTS (SELECT 1 FROM pos_cashsession WHERE branch_id = OLD.id)
     OR EXISTS (SELECT 1 FROM accounting_cashtransfer WHERE OLD.id IN (from_branch_id, to_branch_id)) THEN   -- also one waiting for approval
    RAISE EXCEPTION 'branch % has records in the books of its legal entity', OLD.id
      USING ERRCODE = 'check_violation', CONSTRAINT = 'branch_keeps_its_company';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER branch_keeps_its_company BEFORE UPDATE OF legal_entity_id ON tenancy_branch FOR EACH ROW
  WHEN (OLD.legal_entity_id IS DISTINCT FROM NEW.legal_entity_id) EXECUTE FUNCTION branch_keeps_its_company();
"""


class Migration(migrations.Migration):

    dependencies = [("accounting", "0014_choose_bank"), ("inventory", "0023_unit_size"), ("pos", "0024_bad_debts_integrity"), ("tenancy", "0026_commission_correct")]

    operations = [migrations.RunSQL(SQL, "DROP TRIGGER branch_keeps_its_company ON tenancy_branch; DROP FUNCTION branch_keeps_its_company();")]
