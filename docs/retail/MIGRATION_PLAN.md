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

## Tested
On a copy of `main` with 2.8 million invented rows (figures in PERFORMANCE_REPORT):

| | Result |
|---|---|
| Forward, 41 migrations | 65 s. Every value of every old column identical, except permissions added to roles |
| Back again, all 41 | 142 s. Identical, and `main` runs on it without a further migration |
| Backup and restore | identical, with every trigger and constraint |

The live database is far smaller, but its server is slower too: measure on a copy of it, not from this table.

## Before release
1. Back up. Restore the backup to a staging database, run the migrations there and time them.
2. Compare counts and sums of invoices, lines, payments, stock and journal before and after; run `check_books` on both.
3. Choose a time when the shops are closed: `pos_invoiceline` is locked while it is rewritten.
4. Release with every retail feature off, then grant one pilot company.

## If something goes wrong
| When | Do |
|---|---|
| A migration fails | each one runs in a transaction: fix and run again, or migrate back to the previous one |
| After release, before any shop used a retail feature | deploy the previous version after migrating back (`migrate <app> <last number on main>` for each app) |
| After a shop sold by weight, used batches or a new document | going back would lose real documents. Switch the feature off for everyone and fix forward |
| Data is damaged | restore the backup to a new database, compare, then switch over. Never over the live one |
