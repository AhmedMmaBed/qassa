# Qassa POS — Residual Risk Register

| ID | Risk | Severity | Likelihood | Owner | Compensating control today | Target action | Review by |
|---|---|---|---|---|---|---|---|
| R1 | Flutter token/device secret in SharedPreferences (N4) | Low/Med | Low (needs device compromise) | Mobile dev | per-salon token revocable; server re-prices receipts; device revocable | move to `flutter_secure_storage` | next mobile release |
| R2 | Refund concurrency race (no row lock) | Low/Med | Low (needs privileged dup requests + gateway timing) | Backend | gateway rejects over-refund; refund permission + audit | `select_for_update` on payment + concurrency test | next backend release |
| R3 | Coupon/package last-unit concurrency | Low | Low | Backend | transactional decrement | add race tests + lock if needed | next backend release |
| R4 | CI has no security gates (N5) | Low | Medium | DevOps | manual scans this pass | add `security.yml` + branch protection + Dependabot | before go-live |
| R5 | Base images not digest-pinned; containers not hardened | Low | Low | DevOps | non-root app user | digest pin + cap_drop/no-new-privileges | before go-live |
| R6 | Officer KYC link not single-use | Low | Low | Backend/Product | 48h TTL + no-store + audit of opens | optional authenticated confirmation step | if KlickPay flow expands |
| R7 | KYC/KYC-officer public file reachable with signed token | Low | Low | Backend | unforgeable signed token; 48h; audited | monitor open audit; consider OTP step | ongoing |
| R8 | `api/docs` exposure in production | Low | Low | DevOps | — | restrict/auth-gate | before go-live |
| R9 | Audit-log tamper resistance not enforced | Low/Med | Low | Backend/DevOps | audit writes present | append-only storage + retention policy | before go-live |
| R10 | RLS not implemented (defence-in-depth) | Low | Low | Backend | composite FK + fail-closed manager | evaluate RLS behind tests | future |
| R11 | Backups unverified | Med | — | DevOps | — | configure + restore test | before go-live |
| R12 | Pre-existing `tsc` errors (N6) | Info | — | Frontend | build works via vite | fix lang typing; gate tsc in CI | housekeeping |

Any accepted exception must record: justification, owner, compensating control, expiry, and review date. No open **Confirmed Critical/High application** risks.
