"""Closes the gaps left around the immutable ledger (docs/accounting/FINANCIAL_AUDIT_REGISTER.md, F-01 … F-04).
Triggers and one empty column only: no existing row is read or changed."""
from django.db import migrations, models

# Going live erases a company's training work: the only delete that is let through. Kept on rollback, as the ledger function uses it.
TRAINING = """
CREATE OR REPLACE FUNCTION accounting_training_reset(company bigint) RETURNS boolean AS $$
  SELECT COALESCE(current_setting('qassa.training_reset', true) = company::text, false)
     AND EXISTS (SELECT 1 FROM tenancy_tenant WHERE id = company AND training)
$$ LANGUAGE sql STABLE;
"""

# %s: the entries a changed line belongs to. Before, only the new one was checked, so a line could be moved out of a posted entry.
LEDGER = """
CREATE OR REPLACE FUNCTION accounting_posted_immutable() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' AND accounting_training_reset(OLD.tenant_id) THEN
    RETURN OLD;
  END IF;
  IF TG_TABLE_NAME = 'accounting_journalentry' THEN
    IF OLD.status = 'posted' THEN
      RAISE EXCEPTION 'posted journal entry %% is immutable; reverse it instead', OLD.id USING ERRCODE = 'restrict_violation';
    END IF;
  ELSIF EXISTS (SELECT 1 FROM accounting_journalentry WHERE status = 'posted' AND id IN (%s)) THEN
    RAISE EXCEPTION 'lines of a posted journal entry are immutable' USING ERRCODE = 'restrict_violation';
  END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
"""

# An entry can be posted only into an open period of its own company that covers its date, on accounts of that company.
POST_GUARD = """
CREATE FUNCTION accounting_post_guard() RETURNS trigger AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM accounting_fiscalperiod p WHERE p.id = NEW.period_id AND p.legal_entity_id = NEW.legal_entity_id
                 AND p.status = 'open' AND NEW.entry_date BETWEEN p.start_date AND p.end_date) THEN
    RAISE EXCEPTION 'journal entry % is not in an open period of its company', NEW.id USING ERRCODE = 'check_violation';
  END IF;
  IF EXISTS (SELECT 1 FROM accounting_journalline l JOIN accounting_account a ON a.id = l.account_id
             WHERE l.entry_id = NEW.id AND a.legal_entity_id <> NEW.legal_entity_id) THEN
    RAISE EXCEPTION 'journal entry % uses an account of another company', NEW.id USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER je_post_guard BEFORE INSERT OR UPDATE ON accounting_journalentry
  FOR EACH ROW WHEN (NEW.status = 'posted') EXECUTE FUNCTION accounting_post_guard();
"""

# Rows that must stay as recorded except for a few working columns: the frozen columns are the trigger's arguments.
FROZEN = """
CREATE FUNCTION accounting_frozen_columns() RETURNS trigger AS $$
DECLARE col text;
BEGIN
  IF TG_OP = 'DELETE' AND accounting_training_reset(OLD.tenant_id) THEN
    RETURN OLD;
  END IF;
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION '% rows are financial records and cannot be deleted', TG_TABLE_NAME USING ERRCODE = 'restrict_violation';
  END IF;
  FOREACH col IN ARRAY TG_ARGV LOOP
    IF to_jsonb(OLD) -> col IS DISTINCT FROM to_jsonb(NEW) -> col THEN
      RAISE EXCEPTION '%.% cannot change once recorded', TG_TABLE_NAME, col USING ERRCODE = 'restrict_violation';
    END IF;
  END LOOP;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
"""

PACKAGE = """
CREATE FUNCTION loyalty_package_one_way() RETURNS trigger AS $$
BEGIN
  IF NEW.sessions_left > OLD.sessions_left OR (OLD.voided AND NOT NEW.voided) THEN
    RAISE EXCEPTION 'used or returned package sessions do not come back (package %)', OLD.id USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER customerpackage_one_way BEFORE UPDATE ON loyalty_customerpackage FOR EACH ROW EXECUTE FUNCTION loyalty_package_one_way();
"""

OPENED = ["tenant_id", "branch_id", "opened_by_id", "opening_float"]
CLOSED = ["status", "opened_at", "closed_by_id", "closed_at", "expected_cash", "counted_cash", "denominations", "variance"]
GUARDS = [   # (trigger, table, events, condition, frozen columns)
    ("expense_frozen", "accounting_expense", "UPDATE OR DELETE", "",
     ["tenant_id", "legal_entity_id", "branch_id", "expense_date", "account_id", "amount", "paid_from", "cash_session_id", "created_by_id"]),
    ("expense_paid_once", "accounting_expense", "UPDATE", "WHEN (OLD.paid_on IS NOT NULL)", ["paid_on", "paid_reference"]),
    ("fixedasset_frozen", "accounting_fixedasset", "UPDATE OR DELETE", "",
     ["tenant_id", "legal_entity_id", "branch_id", "acquired_on", "in_service_on", "cost", "residual_value", "life_months", "paid_from"]),
    ("customerpackage_frozen", "loyalty_customerpackage", "UPDATE OR DELETE", "",
     ["tenant_id", "customer_id", "plan_id", "service_id", "sold_on_line_id", "sessions_total", "session_value"]),
    ("tippayout_frozen", "staff_tippayout", "UPDATE OR DELETE", "",
     ["tenant_id", "staff_id", "branch_id", "amount", "method", "cash_session_id", "reference", "created_by_id", "created_at"]),
    ("cashsession_frozen", "pos_cashsession", "UPDATE OR DELETE", "", OPENED),
    ("cashsession_closed", "pos_cashsession", "UPDATE", "WHEN (OLD.status = 'closed')", CLOSED),
    ("cashsession_settled", "pos_cashsession", "UPDATE", "WHEN (OLD.status = 'closed' AND OLD.variance_status <> 'pending')",
     ["variance_status", "variance_approved_by_id"]),
]


def guard(name, table, events, when, columns):
    args = ", ".join(f"'{c}'" for c in columns)
    return migrations.RunSQL(f"CREATE TRIGGER {name} BEFORE {events} ON {table} FOR EACH ROW {when} EXECUTE FUNCTION accounting_frozen_columns({args});",
                             f"DROP TRIGGER {name} ON {table};")


class Migration(migrations.Migration):
    dependencies = [("accounting", "0009_expense_cash_session"), ("tenancy", "0015_training_mode"), ("loyalty", "0005_loyalty_integrity"),
                    ("staff", "0006_tip_payout_integrity"), ("pos", "0010_installments")]
    operations = [
        migrations.AddField("journalentry", "policy_version", models.CharField(blank=True, default="", max_length=20), preserve_default=False),
        migrations.RunSQL(TRAINING, migrations.RunSQL.noop),
        migrations.RunSQL(LEDGER % "OLD.entry_id, NEW.entry_id", LEDGER % "COALESCE(NEW.entry_id, OLD.entry_id)"),
        migrations.RunSQL(POST_GUARD, "DROP TRIGGER je_post_guard ON accounting_journalentry; DROP FUNCTION accounting_post_guard();"),
        migrations.RunSQL(FROZEN, "DROP FUNCTION accounting_frozen_columns();"),
        *[guard(*g) for g in GUARDS],
        migrations.RunSQL(PACKAGE, "DROP TRIGGER customerpackage_one_way ON loyalty_customerpackage; DROP FUNCTION loyalty_package_one_way();"),
    ]
