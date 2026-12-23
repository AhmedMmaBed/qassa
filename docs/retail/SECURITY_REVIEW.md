# Security review of the retail branch

Scope: everything this branch adds or changes. Reviewed by reading the code, by two separate review passes, and by tests that attack it.
It is not an outside penetration test, and the production server was not touched. Findings were fixed before this page was written; **no open finding of
critical or high severity is known in the new code.**

## Protections that were there and still are
* Tenant isolation: `TenantScopedModel` fails closed, composite foreign keys include the tenant, `X-Tenant` is checked against the membership.
* Posted invoices, payments, credit notes, stock moves and journal entries are protected by database triggers. No migration drops or weakens one:
  a restored and migrated copy has the same triggers.
* PIN sessions, roles, throttles, audit log, idempotency keys, signed offline receipts.

## What was checked
| Area | How it is held | Tests |
|---|---|---|
| Another company's data | every new table is tenant scoped; ids of others give 403, 404 or `branch_unknown` | `test_retail_acceptance` (three companies), isolation tests of each phase |
| Features that are off | refused on the server (403 `feature_disabled`), whatever the screen shows | `test_features`, each phase |
| Branch and place | `branch_for`, `my_places` / `may_use` on reads and writes | `test_retail_handheld`, `test_retail_hardening` |
| Costs and margins | shown to `report.view.cost_profit`; purchase documents to those who buy | `test_retail_hardening`, `test_retail_reports` |
| Prices | the server prices every sale; a price, floor or discount beyond the cashier's limit needs a manager; price fields need `catalog.price.change` in every way in, including the older screen and the import | `test_retail_till`, `test_retail_hardening` |
| Manager approval | one permission, one branch, one cashier, one use, five minutes, signed | `test_retail_till` |
| Separation of duties | the writer of an order, request, count or transfer cannot approve it unless nobody else can | phases 4 and 5 |
| Gift card codes | stored as a hash, shown once, never in an idempotent answer, checks limited to 30 a minute | `test_retail_promotions` |
| Offline receipts | signed for each device, refused when altered, posted once, limits checked again at sync | `test_retail_offline`, `test_retail_acceptance` |
| Customer's screen | a random key kept as a hash; the server accepts only lines, prices and totals, never a name or phone | `test_retail_offline` |
| Files | type, size, row and cell limits; formulas are neutralised in exports; an import cannot post opening stock without the accounting permission | `test_retail_products`, `test_retail_reports` |
| Local bridge | loopback only, host name and origin checked, key required, prints only on listed printers | `bridge/main_test.go` |
| Numbers | money and quantities are decimals end to end; whole fils in the offline till | parity test of 60 carts |

## Concurrency
| Case | Result |
|---|---|
| The last piece at two tills, one serial number at two tills | one sale, the other refused |
| One gift card, points balance, coupon or offer budget spent twice at once | never beyond the balance or limit |
| The same request repeated (payment, receipt, refund) | one document |
| Two refunds of the same line | never more than was paid |
| Offline receipts sent twice | one invoice each |
| Order approval and receiving, transfer steps, count approval, a payment on account: pressed at two desks at once | each happens once |
| Counts, exchanges and returns to suppliers while others sell or pay | stock and ledger agree afterwards |

Locks are taken in one order (see ARCHITECTURE). A deadlock that still happens is retried up to three times, then answered with 409 `busy_try_again`; nothing is half saved.

## Kinds of faults found by the review and fixed on this branch
Rounding that could leave a share below zero; the same line listed twice in one return; lists that gave more to a user of one branch than the user may see; price fields
reachable through an older screen; an offline refusal that did not reach the review list; a replaced serial number that could not come back; a payment date in the future.
Each has a regression test, most in `test_retail_hardening.py`.

## Accepted for now
* The offline snapshot (customers, prices) is stored in the browser without encryption of its own. Use disk encryption and a locked account on each till.
* A page can reach the local bridge only after Chrome's own question; the program is not signed yet.
* A manual "count" adjustment made while a stocktake of the same product waits for approval is not merged with it; two stocktakes are.
* Pharmacy workflows, online channels and delivery are switched off for everyone and have no code to attack.

## Before release
1. An outside penetration test of a staging copy, with the retail features on.
2. The checks of `security.yml` (dependencies, secrets, static analysis, container) green on the final commit.
3. A signed installer for the bridge.
