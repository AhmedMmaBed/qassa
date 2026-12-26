"""New fiscal years and periods may not overlap those on file. Checked when a row is added or its dates change: existing
rows are not read, changed or refused."""
from django.db import migrations

SQL = """
CREATE FUNCTION accounting_no_overlap() RETURNS trigger AS $$
DECLARE clash boolean;
BEGIN
  -- one at a time per company, so that two requests cannot add overlapping rows together
  PERFORM pg_advisory_xact_lock(hashtext(TG_TABLE_NAME), NEW.legal_entity_id::int);
  EXECUTE format('SELECT EXISTS (SELECT 1 FROM %I WHERE legal_entity_id = $1 AND id <> $2 AND start_date <= $4 AND end_date >= $3)', TG_TABLE_NAME)
    INTO clash USING NEW.legal_entity_id, NEW.id, NEW.start_date, NEW.end_date;
  IF clash OR NEW.end_date < NEW.start_date THEN
    RAISE EXCEPTION '% % to % overlaps another one of this company', TG_TABLE_NAME, NEW.start_date, NEW.end_date USING ERRCODE = 'exclusion_violation';
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER fiscalyear_no_overlap BEFORE INSERT OR UPDATE OF start_date, end_date, legal_entity_id ON accounting_fiscalyear
  FOR EACH ROW EXECUTE FUNCTION accounting_no_overlap();
CREATE TRIGGER fiscalperiod_no_overlap BEFORE INSERT OR UPDATE OF start_date, end_date, legal_entity_id ON accounting_fiscalperiod
  FOR EACH ROW EXECUTE FUNCTION accounting_no_overlap();
"""
BACK = """
DROP TRIGGER fiscalyear_no_overlap ON accounting_fiscalyear;
DROP TRIGGER fiscalperiod_no_overlap ON accounting_fiscalperiod;
DROP FUNCTION accounting_no_overlap();
"""


class Migration(migrations.Migration):
    dependencies = [("accounting", "0010_integrity_guards")]
    operations = [migrations.RunSQL(SQL, BACK)]
