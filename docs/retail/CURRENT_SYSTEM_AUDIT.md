# Current system audit (Phase 0)

Base: `main` @ `2c543b6`. Branch: `feature/multi-industry-retail`. Read from the source, not from older documents.
This file is the source of truth for what is reused, extended or built. Progress is tracked in `IMPLEMENTATION_STATUS.md`.

**Classes** — 1: complete, reuse · 2: exists, extend · 3: partial · 4: missing · 5: needs an external account, hardware or approval.

## 1. Installed stack (from the manifests)

| Part | Version | File |
|---|---|---|
| Python / Django / DRF | 3.13 / 5.2.20 / 3.18.3 | `backend/requirements.txt` |
| PostgreSQL / Redis | 16 / 7 | `.github/workflows/ci.yml`, `docker-compose*.yml` |
| Celery | 5.6.3 | `backend/requirements.txt` |
| React / Vite / TypeScript | 19.3 / 8.4 / 6.0 | `frontend/package.json` |
| Flutter | 3.47.8 | `.github/workflows/ci.yml` |

## 2. Branches and open work

| Branch | State against `main` | Effect on this work |
|---|---|---|
| `security/comprehensive-hardening`, `hotfix/*`, `fix/*`, `feat/*` | merged (0 ahead) | hardening is already in the base |
| `claude/store-readiness` (PR #11) | 3 ahead | owns `mobile/`, `pos_tablet/` and the app build files: not touched here |
| `exp/manager-dashboard` | 1 ahead | tablet experiment, waiting for the owner; Phase 9 should build on it |

## 3. Baseline test run

* Backend: 298 tests, 297 passed on the first run. `test_concurrent_bookings_for_the_same_slot_only_one_wins` failed once with
  a PostgreSQL `DeadlockDetected` in `POST booking/appointments`, then passed on four re-runs. It is an intermittent fault that
  exists on `main`: the losing request can get a server error instead of "slot taken". No double booking happens.
* Frontend: type check clean, 9 of 9 tests pass.
* Flutter: not run here (no Flutter SDK in this environment); CI runs it.

## 4. Core modules

| Module | Class | Where | What is there | What retail needs |
|---|---|---|---|---|
| Tenancy, isolation | 1 | `apps/tenancy/scoping.py`, `context.py`, `core/db.py` | scoped managers; composite `(tenant_id, id)` foreign keys in PostgreSQL | use `TenantScopedModel` + `composite_tenant_fk` for every new table |
| Roles and permissions | 2 | `tenancy/permissions_catalog.py`, `api/base.py` | code catalogue, role templates, per-person extras/denials, till-PIN ceiling `PIN_MANAGER_MAX` | new codes, granted to existing system roles by migration (pattern: `0016`) |
| Sign-in, MFA, PIN | 1 | `apps/identity`, `tenancy/api/pin.py` | TOTP, WhatsApp codes, trusted devices, till PIN | reuse |
| Legal entities, branches | 2 | `tenancy/models.py` | `Branch.business_type` `CharField(8)`: kids/men/women | business activity per tenant and branch |
| Plans, subscriptions | 2 | `platform/models.py`, `services/billing.py` | `max_branches`, `max_staff`, custom domain | features and limits per plan, overrides, add-ons |
| Onboarding | 2 | `platform/services/onboarding.py`, `frontend/src/pages/Platform.tsx` | entity, branches, roles, owner, chart, fiscal year, training mode | industry, features, warehouses, categories, units |
| Platform console | 2 | `platform/api/console.py`, `PlatformConsole.tsx` | tenants, billing, tickets, leads, read-only support access | industries, features, limits, health |
| Training mode | 1 | `tenancy/services/training.py` | erase practice data once; every tenant table is listed in `ERASED` or `KEPT` | register each new table |
| Audit log | 1 | `apps/audit` | append-only (trigger) | reuse |
| Outbox, idempotency, numbering | 1 | `core/services/infra.py` | transactional outbox, `Idempotency-Key`, locked sequences | reuse |

## 5. Commerce modules

| Module | Class | Where | What is there | What retail needs |
|---|---|---|---|---|
| Products | 3 | `inventory/models.py::Product` | sku, two names, `kind` retail/supply, free-text `unit`, one price, open price | categories, brands, barcodes, units, variants, types, policies |
| Stock | 2 | `inventory/services/stock.py` | branch/product level at weighted average cost; row locks; never negative; immutable moves | warehouses, reservations, batches, serials |
| Purchasing | 2 | `inventory/services/purchasing.py` | receipt → bill → payment with GL entries; price difference split; AP aging; one-step purchase | requests, RFQ, orders, partial receiving, returns, landed cost |
| Sales, returns | 2 | `pos/services/sales.py` | server-side prices, quote, split payment, credit sale, credit notes, cash-only refunds | fractional quantities, units, price rules, holds, quotations, exchanges |
| Invoice quantity | 2 | `pos/models.py` | `InvoiceLine.qty` small integer (`invline_qty_positive`, `invline_math`); `CreditNoteLine.restock_qty` small integer; API caps 50 | `numeric(12,3)`; see `MIGRATION_PLAN.md` |
| Cash sessions | 2 | `pos/models.py::CashSession` | one open session per branch, denomination count, variance approved by a second person, shift report | registers, paid-in/out, drops, X/Z |
| Instalments | 1 | `pos/services/installments.py` | dated plan on an unpaid invoice, reminders | reuse |
| Offline selling | 2 | `pos/services/offline.py`, `frontend/src/offline` | registered device, HMAC over canonical JSON, unique uuid and sequence, review/conflict states | barcodes, units, price lists, promotions in the snapshot |
| Payments | 1 / 5 | `apps/payments` | KlickPay links, deposits, refunds, webhook check, KYC | reuse; live use needs the provider account |
| Custom payment methods | 1 | `pos/models.py::PaymentMethod` | per-tenant methods with a clearing account | reuse |
| Coupons, points | 2 | `loyalty/services/points.py`, `sales.py::_apply_promotions` | percent/amount coupon, points redemption | rule-based promotions, stacking, budgets |
| Rewards programmes | 1 | `loyalty/services/engine.py` | points, stamps, cashback, tiers; append-only ledger; web card with QR | reuse |
| Gift cards, store credit | 4 | — | only the accounts `GIFT_CARDS` (2113) and `CUSTOMER_WALLET` (2112) exist | ledgers and tenders |
| Customers | 2 | `customers/models.py` | phone unique per tenant, consent flags, beneficiaries, import | groups, corporate fields, credit limit, addresses, merge |
| Accounting | 1 / 2 | `apps/accounting` | balanced immutable journal (triggers), periods, years, statements, XBRL, role mapping | new events through `post_entry`; no second engine |
| Reports | 2 | `pos/services/reports.py`, `shift_report.py` | sales, branches, profit summary, CSV/Excel | product/category/brand/hour/stock reports |
| Import | 2 | `core/api_import.py`, `core/services/tabular.py` | preview then commit for customers and services | products, barcodes, prices, opening stock |
| E-commerce channels | 4 | — | — | adapter interface |

## 6. Clients and devices

| Module | Class | Where | Notes |
|---|---|---|---|
| Web back office | 2 | `frontend/src` | Arabic and English, RTL/LTR; navigation is fixed in `App.tsx`; themes by business type |
| Salon till | 1 | `frontend/src/pages/POS.tsx`, `OfflinePOS.tsx` | stays as it is; retail gets its own screen |
| Android till | 2 / 5 | `pos_tablet/` | reads `qty` as a JSON **number** (`as num?`): a string there would crash receipts |
| Customer app | 1 | `mobile/` | not part of retail |
| Barcode scanner, label printer, scale, cash drawer, display | 4 / 5 | — | adapters can be written; each device model needs a real test |
| PDA app | 4 / 5 | — | separate Flutter app; needs devices |

## 7. Rules found in the code that new work must keep

1. Issued invoices, credit notes, payments, stock moves, receipts, bills and journal lines cannot be updated or deleted (triggers).
2. The server prices every line. A till price is accepted only for open-price items and signed offline receipts.
3. A sale needs an open cash session. Refunds are paid in cash from the open drawer only.
4. The person who ran a drawer cannot approve its variance.
5. The GL is written only through `post_entry`; accounts come from role mappings.
6. Every `DomainError` code must exist in both `ar.json` and `en.json` (`test_error_codes_translated.py`).
7. Money has three decimals. Currencies with another precision are not supported by the engine.

## 8. Main risks

| Risk | Treatment |
|---|---|
| `qty` type change on immutable tables | no row trigger fires on `ALTER TYPE`; same values, same check for whole numbers; short exclusive lock measured before release |
| Old tills reading fractional quantities | `qty` stays a JSON number (integer when whole); exact text in the new `quantity` field |
| Existing salons getting new behaviour | every new feature is off unless the plan or an override grants it; salons have no activity and keep the baseline set |
| Catalogue endpoints return everything | new paginated search for retail; the old list stays for the salon screens |
| New accounting events | posted through the existing engine, behind features that are off, and marked "needs accountant approval" |
