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

## Rehearsal on a copy of the real data
`scripts/rehearse_upgrade.sh <live db container> <live backend container> [branch]`, run on the server. It only reads the live database
(`pg_dump`), upgrades a copy on a network with no way out, compares every table's rows, the ledger, invoices, payments, triggers and
`check_books` before and after, and deletes the copy at the end. Real data never leaves the server and is never put on a public address.
Tried with made-up data: a clean upgrade passes with the source unchanged, one extra row is reported, a failed upgrade stops and cleans up.
Building the image from the branch happens on the server and was not tried from the development container.

Without a shell on the server, `deploy/docker-compose.rehearsal.yml` does the same through Coolify. Done on 26 December 2026 with a fresh copy
of the live database, from main `68f388a` to this branch: 48 migrations, 90 seconds, 95 tables and 32 triggers compared. Rows, content, ledger,
invoice and payment totals were the same, except the permissions the migrations add to roles; every company's books agreed. The copy was deleted.

Done again on 27 December 2026 from the live version `4e9d427` to main `4284456`, now with a sale and the way back: 59 migrations in 92 seconds, 96 tables
and 39 triggers compared, no difference except the role permissions. A salon sale was made with the new version, the upgrade was undone in 183 seconds without
losing it, and another sale was made with the old version. Both balanced. The drawer difference that `check_books` shows for salons that opened with a float
before the treasury version was there before the upgrade and did not change. The copy was deleted. Going back this way is only for before any shop feature is used.
Repeated on 28 December 2026 with main `01ad77d`: 61 migrations in 93 seconds, the same comparison and the same result, 56 migrations undone in 183 seconds.
Restoring the dump took 2 seconds.

The public test address runs `deploy/docker-compose.staging.yml` with made-up companies only. `seed_shop` adds a grocery with goods, stock and every retail feature,
and one shop on each smaller shop plan. Its passwords have no defaults any more,
and it shows login codes on screen, which is one more reason never to load real customers there.

## Shop plans
`python manage.py shop_plans` adds the three shop plans (`apps/platform/services/shop_plans.py`): 15, 29 and 69 KWD a month, approved by the owner on
27 December 2026. They are on the test copy only until the merge and the deploy are approved. No migration adds them, because a visible plan is a public price. Without `--show` they stay hidden. The command never changes a plan that exists,
so prices and lines are edited in the console. 
On top of a shop plan a company can buy extra branches (8), tills (4) and handhelds (5 KWD a month each) and pay for a year at the price of ten months.
All four numbers are on the plan and edited in the console; salon plans have none, so their invoices are as before. Rules (`apps/platform/services/billing.py`):
- Something added before the period ends is invoiced at once for the days left; nothing is given back for what is taken away. A trial pays nothing until its first invoice.
- Yearly payment starts with the next invoice and covers the add-ons too. In a paid year a dearer plan is invoiced at once for the days left; in a month, from the next invoice.
- Extra branches and tills raise the company's limit. Handhelds switch the feature on, but devices are not registered, so their number is not enforced.
- Shop Chains has unlimited tills and includes handhelds, so neither is sold with it.
