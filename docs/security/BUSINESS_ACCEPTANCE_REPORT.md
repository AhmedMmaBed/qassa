# Qassa POS — End-to-End Business Acceptance (Phase 8)

**Status: PARTIAL.** Full UI-driven E2E on a running staging stack is **BLOCKED** (no deployed staging in
this environment). However, each business workflow below is already exercised by the automated backend
suite (257 tests, exit 0) against real PostgreSQL + Redis, which is strong evidence for the server-side
behaviour. UI/UX and provider-reconciliation steps still need a staging run.

| Workflow | Automated coverage (executed, PASS) | Still needs staging E2E |
|---|---|---|
| Tenant onboarding, branches, employees, permissions, device register | `test_phase2_setup`, `test_pos_pin`, onboarding service (also used in the backup test) | UI onboarding, invite email |
| Disabled employee loses access | RBAC/membership tests | UI confirmation |
| POS: open shift, sale, authorized discount, cash + electronic pay, receipt, close shift | `test_phase3_operations`, `test_phase4`, `test_klickpay` | receipt rendering/printing, UI |
| Sales reports, inventory movements, accounting entries | `test_reports_settings`, accounting tests | report UI |
| Refund: full / partial / multiple partial / unauthorized reject / concurrent / duplicate | `test_security_refund_concurrency` (6 full + 8 partial threads), `test_klickpay` | provider reconciliation on staging |
| Inventory: receive / transfer / sell / adjust / return / concurrent sales / balances | inventory tests, `test_security_concurrency_r3` (oversell) | UI + multi-branch transfer |
| Offline POS: create offline, device restart, reconnect, sync, retry, no duplication | `test_offline` | device-level E2E (see Flutter report) |
| Subscription: activate, feature/branch/device limits, expiry, grace, history access | `test_security_concurrency_r3` (branch-limit race), platform tests | UI + billing provider |
| KYC: upload, reviewer access, expiry, revocation, unauthorized reject, audit, cache prevention | `test_security_f5_kyc_access` (4), `test_klickpay` officer flow | officer WhatsApp link on staging |

## Executable staging E2E checklist (owner)
Deploy staging, then walk each workflow in the UI with synthetic tenants A and B, recording expected vs
actual. Priorities: (1) cross-tenant isolation in the real UI (A cannot see B), (2) a real electronic
payment against the KlickPay **sandbox** (never production), (3) an offline sale on a tablet synced back
with no duplication, (4) a KYC officer link opening via the confirmation page and expiring/revoking.

No business workflow is marked fully accepted until its staging E2E run is recorded here.
