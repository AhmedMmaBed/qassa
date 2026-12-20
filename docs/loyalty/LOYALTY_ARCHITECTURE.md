# Qassa Loyalty & Rewards — Architecture (الولاء والمكافآت)

Status: **Phase 1 (foundation) implemented.** This module extends the existing `apps/loyalty` (points,
coupons, packages) rather than duplicating it, reuses tenant isolation, auth, RBAC and the background/outbox
infrastructure, and is gated by a per-tenant feature flag. It is **not wired into checkout yet** (Phase 3).

## Design principles
- **The Rewards Engine + LoyaltyLedger are the single source of truth** for balances. A customer's digital
  card is never trusted as input; a client-supplied balance is never accepted.
- **Append-only ledger.** Every balance change writes a `LoyaltyLedger` row in the same DB transaction as the
  balance update, under a row lock on the membership. Balances reconcile against the ledger.
- **Idempotent + concurrency-safe.** A repeated event with the same `idempotency_key` is applied once
  (unique ledger constraint + pre-check); parallel POS terminals cannot double-earn or overspend
  (`SELECT … FOR UPDATE` on the membership).
- **Versioned rules.** Publishing a program snapshots its rules into an immutable `LoyaltyProgramVersion`
  and bumps `rule_version`; each ledger entry records the version it ran under, so changing a program later
  never rewrites history.
- **Tenant isolation at the DB.** New cross-model references carry composite `(tenant_id, fk)` foreign keys
  (migration `loyalty/0005`), so a row can only ever reference another row of the same tenant.

## Phase-1 data model (`apps/loyalty/models.py`)
- **LoyaltyProgram** — kind (points/stamp/cashback/tier), name, slug, status (draft/published/archived),
  `rules` (JSON), `rule_version`, branding (JSON). Unique `(tenant, slug)` and `(tenant, id)`.
- **LoyaltyProgramVersion** — immutable snapshot of `rules` at publish time; unique `(tenant, program, version)`.
- **LoyaltyMembership** — a customer's enrolment in a program; cached `points_balance`, `reserved_points`,
  `stamps_balance`, `tier`; opaque rotatable `token` for the QR/web card (Phase 2). Unique
  `(tenant, program, customer)` (no duplicate membership) and a non-negative-balance check constraint.
- **LoyaltyLedger** — append-only entries: type (EARN/REDEEM/EXPIRE/REFUND/REVERSAL/ADJUSTMENT/
  WELCOME_BONUS/BIRTHDAY_BONUS/REFERRAL_BONUS/PROMOTIONAL_BONUS/RESERVATION/RELEASE_RESERVATION),
  points/stamps delta, balance-after, invoice/branch/employee refs, `rule_version`, `idempotency_key`,
  reason, metadata. Partial-unique `(tenant, program, membership, idempotency_key)` blocks double-processing.
- **LoyaltySettings.rewards_enabled** — the Phase-1 per-tenant feature flag (separate from the legacy
  points `enabled`, so existing points behaviour is untouched).

## Rewards Engine (`apps/loyalty/services/engine.py`)
`publish(program)`, `points_for_amount(program, payable)` (from versioned rules, never hardcoded),
`earn(...)`, `redeem(...)`, `reserve(...)`, `release(...)`, `reconcile(membership)`, `rewards_enabled()`.
All mutations are atomic, row-locked and idempotent; redeem/reserve fail closed on insufficient balance.

## Permissions (RBAC)
`loyalty.view`, `loyalty.manage_programs`, `loyalty.earn_rewards`, `loyalty.redeem_rewards`,
`loyalty.adjust_balance`, `loyalty.reverse_transaction`. Sensitive actions (manual adjust, reversal) require
elevated permissions and will be audited at the API layer (Phase 2+).

## What is intentionally NOT in Phase 1
REST API, dashboard UI, enrollment page, card designer, POS/checkout wiring, Apple/Google Wallet,
notifications, campaigns, segmentation. These are Phases 2–5. Apple/Google Wallet additionally require
external credentials and (Google) publishing approval — tracked as pending external configuration.

## Backward compatibility
Purely additive: new tables + one new nullable flag + new permission codes + new error-code translations.
No change to checkout, inventory, accounting, payments, or the legacy points/coupons/packages flows.
Full backend suite: 265 passing. Migrations consistent. OpenAPI schema unchanged (no new endpoints yet).
