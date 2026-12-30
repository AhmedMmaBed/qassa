#!/usr/bin/env bash
# Does check.py see a wrong book? Each fault is planted in the isolated copy by force (past the database's own refusals), must be reported, and the copy
# is put back from the seeded data at the end. Usage: loadtest/plant.sh RUN_FOLDER (a finished run whose sales are still in the database)
set -euo pipefail
cd "$(dirname "$0")"; export LT_DIR=${LT_DIR:-/tmp/lt/run}; RUN=$1; FAKE=$(mktemp -d); missed=0
sq() { ./stack.sh sql -c "set session_replication_role=replica" -c "$1"; }
expect() {  # name, what the report must name, run folder
  if ./stack.sh app python ../loadtest/check.py "$3" > "$FAKE/out" 2>&1; then echo "MISSED  $1"; missed=1
  elif grep -q "$2" "$FAKE/out"; then echo "caught  $1  ($(grep -oE '"check": "[a-z_A-Z:]+"' "$FAKE/out" | sort -u | cut -d'"' -f4 | paste -sd,))"; else echo "MISSED  $1: something else was reported"; tail -5 "$FAKE/out"; missed=1; fi; }
cp "$RUN/sales.jsonl" "$FAKE/"; ./stack.sh app python ../loadtest/check.py "$FAKE" > "$FAKE/out" 2>&1 && echo "clean before" || { echo "not clean to begin with"; tail -20 "$FAKE/out"; exit 1; }
one="(select max(id) from pos_invoice where note like 'lt:%')"
sq "update inventory_stocklevel set qty=qty+1 where id=(select min(id) from inventory_stocklevel)"; expect "a shelf with one piece too many" stock_ "$FAKE"; sq "update inventory_stocklevel set qty=qty-1 where id=(select min(id) from inventory_stocklevel)"
sq "update pos_invoice set total=total+1, subtotal=subtotal+1 where id=$one"; expect "an invoice whose lines do not add up" "" "$FAKE"; sq "update pos_invoice set total=total-1, subtotal=subtotal-1 where id=$one"
sq "update accounting_journalline set debit=debit+1 where id=(select max(id) from accounting_journalline where debit>0)"; expect "an entry that does not balance" "" "$FAKE"; sq "update accounting_journalline set debit=debit-1 where id=(select max(id) from accounting_journalline where debit>0)"
sq "update pos_invoiceline set tenant_id=(select min(t.id) from tenancy_tenant t where t.id<>pos_invoiceline.tenant_id) where id=(select min(id) from pos_invoiceline)"; expect "a line that belongs to another company" "" "$FAKE"; sq "update pos_invoiceline l set tenant_id=i.tenant_id from pos_invoice i where i.id=l.invoice_id and l.id=(select min(id) from pos_invoiceline)"
echo '{"how":"till","mark":"lt:doesnotexist","tenant":1,"total":"1.000","id":999999,"ok":true}' >> "$FAKE/sales.jsonl"; expect "a sale the till was told of and the books do not have" sale_lost "$FAKE"; cp "$RUN/sales.jsonl" "$FAKE/"
sq "update pos_invoice set note=(select min(note) from pos_invoice where note like 'lt:%') where id=$one"; expect "one sale written twice" "" "$FAKE"
./stack.sh restore 2>/dev/null; rm -rf "$FAKE"; [ $missed = 0 ] && echo "every planted fault was seen"
