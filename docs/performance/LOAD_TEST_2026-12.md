# Load test, 29–30 December 2026

150 invented companies played by bots against an isolated copy of KUW1 (code: main `e199970`). **Measured on a test machine, not on the real server.**
Nothing was sent to kuw1.com or test.kuw1.com. How it is built and how to repeat it: [loadtest/README.md](../../loadtest/README.md).

## Answer in short
| Question | Measured on the isolated copy, 3 cores for the server |
|---|---|
| All 150 companies in a busy hour (359 branches, 482 tills, 1,236 people signed in) | Yes. 2.3 sales a second, checkout 0.13 s median, 0.35–0.7 s p95 |
| When does it get slow | About twice that pace: 3.8 sales a second, checkout 0.34 s median, 0.8 s p95 |
| Where is the ceiling | About 4 sales a second together with everything else people do. Past it nothing failed; everyone waited (1.3 s median at three times the pace) |
| What gives way first | The processor. Memory, disk, locks, Redis and the worker were never the limit |
| Were the books right | Yes, in every company after every run. No sale lost or doubled; no company saw another's data |

## The machine and the limits of these figures
* 4 cores (Intel Xeon 2.30 GHz, virtual), 16 GB. PostgreSQL 16, Redis, gunicorn, nginx and the worker shared cores 0–2; the bots and the monitor had core 3 (they used
  about a tenth of it, so they did not hold the server back). Repeated with the server on 2 cores.
* Production's own settings: 3 gunicorn workers, timeout 60 s, recycling after about 1,000 requests, one Celery worker with beat, PostgreSQL defaults, the repository's nginx file.
* **Not measured:** the real server; its outer proxy and TLS; internet distance; WhatsApp, payment gateway and mail (off, so their work is missing); photo upload; PDF and
  Excel files; the browser's own speed; a server shared with other applications.
* A month of history (54,450 sales, 349,000 stock moves, 340,000 ledger lines, 0.75 GB). After a year there is far more, see finding 1.
* The pace is an assumption: a shop till sells every 2.5 minutes, a salon's desk serves someone about every 4, **in all 150 companies at once**.
* The bots stood in for the outer proxy and named an invented address for each branch, so that the sign-in limit saw branches and not one machine. No limit was raised. Behind the
  real proxy this has no effect.

## What the bots did
Cashiers (shift, scan, price, cash/card/split, discount, held cart, return and exchange with the manager's card, drawer count, selling without internet), salon reception (bookings, arrival,
walk-ins, commission), storekeeper (purchases, orders, part deliveries, returns to supplier, counts, transfers), branch managers (approvals, day reports), accountants (expenses, entries,
settlements, statements, month end), owners (dashboards, long reports, approvals, commission payouts), visitors on salons' booking pages, and five owners who tried other companies' doors. Pages' own background requests are included.

## Rising load
Each step 80 s, after the people who had just come in were served. Times in ms, median / p95. "150 ×2" is all 150 companies selling twice as fast.

| | sales/s | requests/s | checkout | scan and price | cores used |
|---|---|---|---|---|---|
| **3 cores, 3 workers** (as production) | | | | | |
| 100 ×1 | 1.3 | 82 | 96 / 146 | 26 / 60 | 1.3 |
| 125 ×1 | 1.9 | 105 | 122 / 409 | 31 / 194 | 1.7 |
| 150 ×1 | 2.3 | 131 | 130 / 345 | 41 / 280 | 2.2 |
| 150 ×1.5 | 3.2 | 141 | 187 / 762 | 78 / 537 | 2.4 |
| 150 ×2 | 3.8 | 153 | 338 / 798 | 197 / 686 | 2.7 |
| 150 ×3 | 4.1 | 154 | 1,273 / 2,293 | 1,139 / 2,123 | 2.9 |
| **2 cores, 2 workers** | | | | | |
| 50 ×1 | 0.7 | 45 | 102 / 155 | 26 / 62 | 0.8 |
| 75 ×1 | 1.3 | 68 | 127 / 278 | 37 / 270 | 1.2 |
| 100 ×1 | 1.6 | 85 | 182 / 1,204 | 51 / 972 | 1.5 |
| 125 ×1 | 2.0 | 103 | 1,653 / 2,854 | 1,545 / 2,678 | 2.0 |
| 150 ×1 | 1.4 | 110 | 8,077 / 10,402 | 7,286 / 10,248 | 2.0, stopped by the stop rule |
| **3 cores, 6 workers** | | | | | |
| 150 ×1 | 2.3 | 132 | 164 / 687 | 51 / 513 | 2.3 |
| 150 ×2 | 3.7 | 147 | 502 / 1,317 | 321 / 1,221 | 2.9 |
| 150 ×3 | 3.7 | 146 | 1,729 / 3,484 | 1,469 / 3,027 | 3.0 |

* Cores decide. A third core moved the comfortable point from about 75–100 companies to 150. More workers on the same cores bought nothing.
* A first run without the pause after arrivals stopped at 150 companies, because the newcomers' queue was still being served. It showed the cost of signing in, not of selling.
* Memory for everything together stayed under 1.5 GB.

## Stages of a day
| stage (150 companies) | checkout median / p95 | everything p95 |
|---|---|---|
| Everyone opens within five minutes | 999 / 3,885 | 3,495 |
| Normal trade | 175 / 714 | 699 |
| Every accountant and owner opens the month-end reports together | 336 / 5,550 | 5,005 |
| After it | 135 / 545 | 498 |

At night all 482 drawers were counted and closed within 95 s; a close took 7 s in the middle of that queue.

## An hour without a pause
150 companies, normal pace, 62 minutes: 9,661 till sales, 129 requests a second, checkout 150 / 642 ms, **no failed request**. The median per ten minutes stayed between 138 and 164 ms.
No leak seen: gunicorn 300 MB, worker 388 MB, Redis 2 MB of data, PostgreSQL about 245 MB from the tenth minute to the last. No deadlock, no wait for a lock, 7 database connections at most.
The outbox never held more than 23 messages. The database grew by 140 MB, which includes the night's closing.

## Findings
Nothing in the application was changed. Changes for findings 1 and 2 were tried in a separate copy, with other small changes, to see what they are worth together.

1. **One ledger query reads every company's entries.** `cancelled()` in `apps/accounting/services/finance.py` looks for cancelled expenses. It names the company for the reversing entry but not
   for the entry that was reversed, so PostgreSQL reads the whole journal, with helper processes. It runs whenever a till's drawer is asked for. It was **66 % of all database query time**
   (9,330 calls, 113 of 170 s). Naming the company there lets an existing index answer: 13 ms became 0.05 ms. The cost grows with the size of the whole journal, so it is small today and
   grows every month. No change of data or of results.
2. **A third of the work is pages asking "anything new?".** By count × time at light load: the connection check every 20 s 17 %, held carts 8 %, alerts 5 %, today's bookings 5 %, the offline copy of the catalogue 4 %.
   The connection check alone can be answered by nginx.
3. **Features of the plan are read from the database on every request**: 14 % of the application's time in a profile taken during the morning opening. They change rarely and could be kept in memory.
4. **Everybody signing in within the same minutes makes a queue.** Passwords are checked slowly on purpose. Leave it as it is; more cores help.

The tried changes together (checkout ms, median / p95):

| | as it is | with the changes |
|---|---|---|
| Normal trade in the day | 175 / 714 | 132 / 390 |
| Month end | 336 / 5,550 | 131 / 2,504 |
| 150 ×2 | 338 / 798 | 146 / 508 |
| 150 ×3 | 1,273 / 2,293 at 4.1 sales/s | 383 / 1,273 at 4.9 sales/s |

## Correctness
`check.py` ran after every run on all 150 companies: every entry balances, ledger against documents (the application's own books check), each shelf against its moves, invoice lines against totals, numbers without
holes, open drawers, offline receipts once, nothing pointing at another company. The bots also kept their own list of what the server confirmed, and it was compared with the database.

| run | till sales confirmed | receipts sent by offline tills | lost or doubled | companies with a problem | tries at other companies' doors | leaks |
|---|---|---|---|---|---|---|
| rise-1 (first try) | 1,252 | 113 | 0 | 0 | 1,952 | 0 |
| rise-3w | 2,113 | 162 | 0 | 0 | 3,215 | 0 |
| rise-2c | 1,243 | 91 | 0 | 0 | 1,711 | 0 |
| rise-6w | 2,061 | 153 | 0 | 0 | 3,014 | 0 |
| day-1 | 2,274 | 1,881 | 0 | 0 | 3,487 | 0 |
| steady-1h | 9,661 | 610 | 0 | 0 | 15,099 | 0 |
| rise-fix (changes tried) | 2,601 | 178 | 0 | 0 | 3,880 | 0 |

`plant.sh` planted six faults by force (a shelf, an invoice, an entry, a line in another company, a lost sale, a doubled sale); the check reported all six.

## The real server
Not measured. The figures above are for a machine of its own; a server that runs other things has less to give, and another processor is faster or slower. What carries over is the order in which things give way, the
correctness, and the shares of the work. Cost here: about 2.2 cores for all 150 companies in a busy hour. **Estimate:** more cores with about one worker for each give more companies nearly in proportion
(2 cores: 75–100, 3 cores: 150); not measured beyond 3 cores.
