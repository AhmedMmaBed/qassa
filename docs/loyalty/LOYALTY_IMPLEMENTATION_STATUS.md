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

## Phase 2 — Merchant management ⬜ TODO
Programs CRUD API + dashboard; card designer; customer enrollment page (`/loyalty/join/...`) with restricted
public schema; membership management; enrollment QR; **web wallet card** (works with no wallet credentials).

## Phase 3 — POS integration ⬜ TODO
Customer scan/lookup on checkout; automated earning on finalized paid sales (not on failed/cancelled/refunded);
redemption with reservation→apply→finalize; refund/cancel reversal; manual staff scanner. Reuse offline queue.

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
