# Migration plan

All schema changes are additive except one type change. No row is deleted and no id changes.

## Invoice quantity: `smallint` → `numeric(12,3)`

| | Before | After |
|---|---|---|
| `pos_invoiceline.qty` | smallint, `>= 1` | numeric(12,3), `> 0` |
| `pos_creditnoteline.restock_qty` | smallint | numeric(12,3), `>= 0` |
| check `invline_math` | `line_total = qty*unit_price - discount` | `line_total = round(qty*unit_price, 3) - discount` |

* **Same result for history:** a whole quantity times a three-decimal price has three decimals, so `round` changes nothing.
* **Immutability:** `ALTER COLUMN TYPE` rewrites the table without firing row triggers. The triggers are not dropped.
* **Lock:** exclusive on `pos_invoiceline` for the rewrite and the check. Measured time is in `PERFORMANCE_REPORT.md`. Run it when the shops are closed.
* **Offline receipts:** the signature covers the payload as received, so old integer payloads verify as before. Fractions travel as text, never as JSON floats.
* **Old tablets:** the API still returns `qty` as a number.
* **Rollback:** possible while every quantity is whole. Once a fractional sale exists, going back would lose data: restore from backup or fix forward.

## Before release
1. Back up, restore the backup to a staging database, run the migrations there and time them.
2. Compare counts and sums of invoices, lines, payments, stock and journal before and after.
3. Release with every retail feature off, then grant one pilot tenant.
