"""Training mode: a new salon practises first, and going live erases what it practised with.

Issued documents stay undeletable. The one exception is a DELETE of a row whose company is still in training, in a
transaction that named that company (qassa.training_reset, set only by apps.tenancy.services.training). A company that
is live can never be put in training again, so the exception can never reach real books.
"""
from django.db import migrations, models

ALLOW = """
  IF TG_OP = 'DELETE' AND current_setting('qassa.training_reset', true) = OLD.tenant_id::text
     AND EXISTS (SELECT 1 FROM tenancy_tenant WHERE id = OLD.tenant_id AND training) THEN
    RETURN OLD;
  END IF;"""

POS = """
CREATE OR REPLACE FUNCTION pos_immutable() RETURNS trigger AS $$
BEGIN%s
  RAISE EXCEPTION 'pos documents are immutable (%% on %%)', TG_OP, TG_TABLE_NAME;
END $$ LANGUAGE plpgsql;
"""

LEDGER = """
CREATE OR REPLACE FUNCTION accounting_posted_immutable() RETURNS trigger AS $$
DECLARE st text;
BEGIN%s
  IF TG_TABLE_NAME = 'accounting_journalentry' THEN
    IF OLD.status = 'posted' THEN
      RAISE EXCEPTION 'posted journal entry %% is immutable; reverse it instead', OLD.id USING ERRCODE = 'restrict_violation';
    END IF;
  ELSE
    SELECT status INTO st FROM accounting_journalentry WHERE id = COALESCE(NEW.entry_id, OLD.entry_id);
    IF st = 'posted' THEN
      RAISE EXCEPTION 'lines of a posted journal entry are immutable' USING ERRCODE = 'restrict_violation';
    END IF;
  END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
"""

ONE_WAY = """
CREATE OR REPLACE FUNCTION tenancy_training_one_way() RETURNS trigger AS $$
BEGIN
  IF NEW.training AND NOT OLD.training THEN
    RAISE EXCEPTION 'company %% is live and cannot go back to training', OLD.id USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER tenant_training_one_way BEFORE UPDATE ON tenancy_tenant
FOR EACH ROW EXECUTE FUNCTION tenancy_training_one_way();
""".replace("%%", "%")


class Migration(migrations.Migration):
    dependencies = [("tenancy", "0014_sync_role_permissions_loyalty"), ("pos", "0010_installments"),
                    ("accounting", "0008_asset_in_service")]
    operations = [
        migrations.AddField("tenant", "training", models.BooleanField(default=False)),
        migrations.AddField("tenant", "live_at", models.DateTimeField(blank=True, null=True)),
        migrations.RunSQL(POS % ALLOW, POS % ""),
        migrations.RunSQL(LEDGER % ALLOW, LEDGER % ""),
        migrations.RunSQL(ONE_WAY, "DROP TRIGGER tenant_training_one_way ON tenancy_tenant; DROP FUNCTION tenancy_training_one_way();"),
    ]
