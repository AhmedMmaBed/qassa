# Test plan

## Where the tests are
| Layer | Command | Covers |
|---|---|---|
| Server | `cd backend && pytest` | rules, permissions, isolation, money, stock, races on a real PostgreSQL |
| Dashboard | `cd frontend && npm test` | till cart, offline till, hardware bytes, reports |
| Types and build | `npx tsc -b`, `npm run build`, `npm run build:blog` | — |
| Addresses | `python3 deploy/test_nginx.py` | every page and app address |
| Phones and tablets | `flutter test` in `mobile`, `pos_tablet`, `pda` | — |
| Bridge | `cd bridge && go test ./...` | — |
| Contract | `python manage.py spectacular --validate --fail-on-warn` | `docs/openapi.yaml` |
| Schema | `python manage.py makemigrations --check` | — |

All of them run in CI for the pull request. Set `PARITY_OUT=../frontend/src/offline/parity.json` with `tests/test_retail_offline.py` whenever pricing changes on the server:
it writes the carts that the offline till must price the same way.

## Salon regression
No existing test was removed or skipped. One existing test was changed: the example of a regulated feature now switches it on first, because it is off by default.

| Area | Tests |
|---|---|
| Setup, services, staff, schedules, appointments | `test_phase2_setup`, `test_phase3_operations`, `test_after_midnight` |
| Customers, children, packages, commissions | `test_phase3_operations`, `test_phase4`, `test_phase5`, `test_loyalty_engine`, `test_loyalty_pos` |
| Salon till, payments, installments | `test_pos_pin`, `test_till_purchases`, `test_installments`, `test_klickpay`, `test_concurrency`, `test_security_concurrency_r3` |
| Loyalty and points | `test_loyalty_*` |
| Accounting and reports | `test_accounting*`, `test_accountant_daily_use`, `test_financial_integrity`, `test_payables`, `test_xbrl`, `test_reports_settings` |
| Offline till | `test_offline`, `engine.test.ts` |
| Subscriptions, domains, platform | `test_platform_console`, `test_domains`, `test_training` |
| Permissions, isolation, security | `test_permissions_control`, `test_tenancy_isolation`, `test_security_*` |
| Customer app and its API | `mobile/test`, `test_customer_app`, `test_public_salon` |

## Acceptance scenarios (`tests/test_retail_acceptance.py`)
| Shop | Steps | Result |
|---|---|---|
| Supermarket | import, two barcodes, pieces, cartons and weight, two offers on one product, split payment, what the receipt prints, part returned, stock and books | passes with 400 products in CI and 20,000 with `QASSA_IMPORT_ROWS=20000` |
| Fashion | sizes and colours, receiving, a sale by barcode, exchange for a dearer size, the difference paid | passes |
| Electronics | IMEI, a sale by number, warranty, replacement, its return, the same number sold twice, two tills at once | passes |
| Cosmetics | batches, nearest expiry first, expired blocked, expiry reports | passes |
| Wholesale | cartons, price by quantity, credit, part payment, limit, balance | passes |
| Chain | central purchase, transfers to two branches, one short, four tills at once, profit by branch | passes |
| Offline | snapshot, scan, sales, sent twice, altered receipt refused, stock and books | passes; the browser part (closing and opening it again) was clicked through in phase 8 |
| Three trades | salon, supermarket and phones side by side, own features, no way into each other | passes |

| The same step twice | approval, receiving, sending, a count, a sale and a payment pressed at two desks in the same moment | each happens once |

Each ends by comparing the stock ledger and every document with the books.

## By hand, before a shop starts
1. The table of devices in HARDWARE_INTEGRATION, on the shop's own models.
2. A full day with the shop's own products: open, sell, return, exchange, close, compare with the drawer.
3. Pull the network cable during a sale, restart the computer, sell again, connect, and look at the review list.
4. One stocktake with two handhelds.
5. An accountant reads one day's entries against ACCOUNTING_RULES.
