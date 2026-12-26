# Qassa Loyalty & Rewards — Implementation Status

Living status of the phased build. Updated as phases land.

## Phase 1 — Foundation ✅ DONE (this change)
| Item | Status | Evidence |
|---|---|---|
| Repository analysis + architecture | ✅ | `LOYALTY_ARCHITECTURE.md` |
| Database models (program, version, membership, ledger) | ✅ | `apps/loyalty/models.py`, migration `0004` |
| Tenant isolation (composite FKs) | ✅ | migration `0005_loyalty_integrity` |
| Permissions | ✅ | `apps/tenancy/permissions_catalog.py` (`loyalty.*`) |
| Feature flag (per tenant) | ✅ | `LoyaltySettings.rewards_enabled` |
| Rewards Engine (earn/redeem/reserve/release/reconcile, versioned rules) | ✅ | `apps/loyalty/services/engine.py` |
| Append-only ledger + idempotency + concurrency | ✅ | `LoyaltyLedger` + `test_loyalty_engine.py` (6 tests incl. 2 real-thread PG) |
| Error-code translations (AR/EN) | ✅ | `frontend/src/i18n/{en,ar}.json` |

Verification: backend **265 passing** (6 new), `makemigrations --check` clean, OpenAPI `--fail-on-warn` clean.

## Phase 2 — Merchant management 🟦 IN PROGRESS (backend done)
| Item | Status | Evidence |
|---|---|---|
| Programs API (list/create/update/**publish**) | ✅ | `apps/loyalty/api/rewards.py`, `GET/POST /api/v1/loyalty/programs`, `/programs/{id}`, `/programs/{id}/publish` |
| Membership management (list/enrol/detail) | ✅ | `/api/v1/loyalty/memberships[/{id}]`; reuses an existing customer by phone, dup-safe |
| Public enrollment (restricted schema) | ✅ | `GET /api/v1/public/loyalty/{merchant}/{program}` (preview, no PII), `POST …/code` (WhatsApp code), `POST …/join` (code + accept-terms, no data leak) |
| Web wallet card (no wallet creds needed) | ✅ | `GET /api/v1/public/loyalty/card/{token}` — card state only, opaque token, no PII |
| Feature-flag gating + rate-limited public endpoints | ✅ | `_require_flag`, `ScopedRateThrottle` |
| Tests | ✅ | `tests/test_loyalty_api.py` (4): create/publish/enrol + dedupe, public enrol + web card + 404s, flag-off hides public |
| Dashboard UI (programs page: list/create/publish + copy enrolment link) | ✅ | `frontend/src/pages/LoyaltyPrograms.tsx`, nav + route in `App.tsx` |
| Switch per salon | ✅ | `rewards_enabled` in `/api/v1/loyalty/settings` (`marketing.manage`), off state in the page |
| Customer pages: join + web card | ✅ | `/loyalty/join/<salon>/<program>`, `/loyalty/card/<token>` (`LoyaltyPublic.tsx`). Needs the salon's WhatsApp connected; otherwise staff add the member |
| Members screen (search, add, stamp, give reward, correct) | ✅ | `LoyaltyPrograms.tsx` |
| One points system per sale | ✅ | `engine.check_one_points_system()` |
| Visual card designer | ⬜ Phase 2b | — |
| Enrollment QR image | ✅ PNG | SVG/PDF not done |

Verification (backend): 265 → **269 passing**; `makemigrations --check` clean; OpenAPI `--fail-on-warn` clean.

## Phase 3 — POS integration 🟦 IN PROGRESS (backend done)

| Area | Status | Evidence |
|------|--------|----------|
| Automatic earning on finalized **paid** sale | ✅ | `engine.earn_for_invoice()` called from `sales.checkout()` and `sales.collect()` (credit sale earns once settled). Idempotent by `earn:{invoice.number}`; savepoint-isolated so a loyalty fault never rolls back or blocks the sale; only when `rewards_enabled` + a published POINTS program + an active membership exists (else silent no-op). |
| No earn on failed/credit/no-membership | ✅ | credit sale earns nothing until paid; no membership → no ledger, sale still 201 (`test_loyalty_pos.py`) |
| Proportional reversal on return/credit note | ✅ | `engine.reverse_for_return()` from `sales.credit_note()`; idempotent by `reverse:{cn.number}`, capped at earned and at current balance (spent points not clawed negative; `uncovered` recorded in metadata) |
| Staff scanner API | ✅ | `POST /api/v1/loyalty/scan` (read-only identify), `/loyalty/earn`, `/loyalty/redeem`, `/loyalty/adjust` — permissioned, audited, idempotent by `reference` |
| Permissions | ✅ | cashier/branch_manager earn+redeem (+adjust for branch_manager); adjust/reverse/manage elevated. Catalog + sync migration `tenancy/0014` |
| Concurrency / double-spend | ✅ | engine `select_for_update` on membership + unique idempotency key (Phase-1 PG tests) |
| Redemption **in the checkout money flow** (discount applied to invoice) | ⬜ Phase 3b | reserve→apply→finalize across the cart; manual `/redeem` endpoint covers staff-driven redemption today |
| Staff scanner **UI** (PWA) | ⬜ Phase 3b | staff find a member by name, phone or card number; no camera scan. Stamps are added by hand, not by the sale |
| Offline earning queue | ⬜ Phase 3b | reuse existing offline sync; earn events keyed by invoice are already idempotent |

Tests: `tests/test_loyalty_pos.py` (8, real PostgreSQL) — earn-once, no-block-without-membership, credit-sale-on-settle, proportional reversal, scan+earn+redeem+adjust, fail-closed on insufficient, elevated-permission gate, cross-tenant 404.

## Phase 4 — Digital wallets ⬜ TODO — BLOCKED on external credentials
Apple Wallet (.pkpass signing: Pass Type ID + signing cert + WWDR + APNs) and Google Wallet (Issuer +
Service Account + **publishing approval**). Asynchronous updates via the existing outbox; POS checkout must
never block on wallet sync. **Pending external configuration — cannot be production-verified here.**

## Phase 5 — Advanced ⬜ TODO
Tiers, coupons (extend existing `Coupon`), promotional cashback (kept separate from money), campaigns,
segmentation, notifications (reuse WhatsApp/existing infra), analytics, subscription entitlements.

## Phase 6 — Production readiness ⬜ TODO
E2E tests, security review, performance tests, real-device wallet testing, docs completion.

## Known limitations / pending external approvals
- Apple/Google Wallet require the merchant's developer accounts, signing certificates and (Google) issuer
  publishing approval. Until configured, the module runs in **web-card mode**.
- No real credentials or certificates are committed to Git.
