# Performance report

Measured in December 2026 on the development machine with invented data. **These are measurements of this code on that machine, not a promise of
capacity.** The production server was not tested. Repeat the checks on a staging copy before a shop of this size goes live.

## What was measured, and on what
* 4 cores, 16 GB, PostgreSQL 16, Redis, all on one machine; the load generator ran on the same 4 cores and took part of them.
* Requests in process (Django test client) for single figures; gunicorn with 3 workers, as in production, for concurrent tills.

| One company | Rows | Target in the brief |
|---|---|---|
| Products | 100,027 | 100,000 |
| Barcodes | 300,014 | 300,000 |
| Branches | 100 | 100+ |
| Stock levels | 592,000 | — |
| Customers | 50,000 | — |
| Invoices / lines | 700,333 / 2,100,558 | millions of lines |
| Stock moves | 2,100,000 | large history |
| Journal entries / lines | 701,000 / 2,800,000 | — |

Database size 3.4 GB.

## Till
Median of repeated requests, one at a time.

| Request | Time |
|---|---|
| Scan a barcode | 36 ms |
| Unknown barcode | 98 ms |
| Search by name | 156–250 ms |
| Exact SKU | 228 ms |
| Favourites | 64 ms |
| Price a cart of five lines | 39 ms |
| Checkout of five lines | 154 ms (153 queries) |

### Several tills at once
Every sale is five scans, one pricing and one checkout of five lines, with no pause between them. A cashier needs far longer.

| Tills | Scan median / p95 | Checkout median / p95 | Sales a second | Errors |
|---|---|---|---|---|
| 1 | 36 / 43 ms | 154 / 266 ms | 2.4 | 0 |
| 10, all in one branch | 124 / 293 ms | 378 / 739 ms | 7.0 | 0 |
| 30, each in its own branch | 355 / 1,721 ms | 1,496 / 2,414 ms | 6.4 | 0 |

* About 7 full sales a second is the limit of three workers on this machine: some 25,000 an hour. The processor sets it, not the locks; tills of one branch are not slower
  than tills of different branches.
* To go further: more workers and cores first. "Hundreds of devices" were **not** simulated; the figure above says what they could do together.

## Pages and reports
| Page | Time |
|---|---|
| Catalogue page, first or 500th | 62–111 ms |
| Stock of a branch / all / search | 182 / 255 / 679–843 ms |
| Alerts, reorder list | 0.5 s, 1.1 s |
| Invoices, invoice search, customers | 65, 148, 17–45 ms |
| Management summary, sales overview | 1.5 s, 1.4 s |
| Retail reports: one month / one year | 0.6–4.8 s / 2–9 s |
| Trial balance, income statement, balance sheet | 0.7, 0.9, 0.6 s |
| Account movements, cash flow | 0.9, 1.6 s |
| Books check (every document against its entry) | 6.4 s |

## What was changed because of these measurements
| Before → after | Why it was slow |
|---|---|
| Scan 49 → 36 ms, checkout of 10 tills in one branch 511 → 378 ms | the usable features were worked out up to four times a request; now once, and again after any change to them |
| Offline snapshot 54 s → 9 s | one query per product group instead of one per table |
| Insights 34 s → 19 s the first time, then 17 ms for 15 minutes | figures shared between alerts; a slow answer is kept and shows its time |
| Branch comparison 2.5 s (1,205 queries) → 0.16 s (17) | one query per branch |
| Net profit of 100 branches 20.8 s → 1.0 s a month, 2.3 s a year | the same |
| Cost check 56 s → 1.1 s | read every stock level into memory |
| Older product list 27 s → 0.9 s | built objects it did not need |
| Older inventory page | drew 100,000 rows (1.4 million page elements); now shows 300 and searches |
| Stock ageing 7.3 → 4.2 s, moves by kind 5.5 → 3.2 s, turnover 6.5 → 4.9 s | lists of 100,000 ids sent to the database |

## Import and offline
* 20,000 products in one file, checked and saved: 80 s in the background; with a carton and a second barcode for each, 128 s with the rest of the supermarket scenario.
* Offline snapshot for 100,000 products: 43 MB, **3.6 MB as sent** (compressed). In JavaScript: 0.5 s to read, 0.3 s to index, 0.6 s to store; then a scan takes
  2 microseconds and a search 21 ms. Measured in Node on a computer, not on a tablet.
* 200 receipts sent after a disconnection, 20 at a time: 8.3 s (57 posted, 145 kept as conflicts because the invented stock ran out). Sent again: 0.8 s and nothing doubled.

## Migrations
On a copy of `main` with 2.8 million rows in 94 tables (638 MB):

| Step | Time | Check |
|---|---|---|
| 41 migrations forward | 65 s | every old column of every old table identical, except new permissions added to roles |
| All of them undone | 142 s | the same; `main` finds nothing to migrate afterwards |
| Backup (`pg_dump -Fc`) and restore into an empty database | 3 s and 8 s | 94 tables, 2,808,087 rows, 0 differences; all 30 triggers and 764 constraints present |

## Known limits
* The tablet app and the salon till page still load the whole product list (0.9 s and 28 MB before compression at 100,000 products). Large catalogues should use the retail till.
* The offline snapshot at 100,000 products takes 9 s of one worker. With many tills refreshing at the same moment they would queue.
* A yearly report over millions of lines takes seconds and holds a worker for that time. The request limit is 60 s.
* All rows sit in ordinary tables. Partitioning the largest ones was not needed at this size.
