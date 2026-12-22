# Qassa POS — Residual Risk Register

| ID | Risk | Severity | Likelihood | Owner | Compensating control today | Target action | Review by |
|---|---|---|---|---|---|---|---|
| R1 | Flutter token/device secret in SharedPreferences (N4) | Low/Med | Low (needs device compromise) | Mobile dev | **RESOLVED in code** (`c40f6d6`): moved to `flutter_secure_storage` with migration | runtime verify on device (`flutter analyze`/`test`) | next mobile release |
| R2 | Refund concurrency race (no row lock) | Low/Med | Low | Backend | **RESOLVED** (`6806caf`): `select_for_update` + idempotency key; 3 PG concurrency tests | — | closed |
| R3 | Coupon/package/points/limit concurrency | Low/Med | Low | Backend | **RESOLVED** (`19f9dae`): points + subscription-limit row locks; coupon/package/stock proven locked; 5 PG tests | — | closed |
| R4 | CI has no security gates (N5) | Low | Medium | DevOps | **RESOLVED in repo** (`.github/workflows/security.yml`): deps/secrets/SAST/SBOM/container/regression gates | enable branch protection + Dependabot (owner) | before go-live |
| R5 | Base images not digest-pinned; containers not hardened | Low | Low | DevOps | **RESOLVED in repo** (this round): digest-pinned bases, `cap_drop: ALL`+minimal, `no-new-privileges`, read-only roots+tmpfs, pids/mem limits, internal net for db/redis, `.dockerignore`, Renovate | image build + Trivy scan in CI; verify on the Coolify host | before go-live |
| R6 | Officer KYC link not revocable / not single-use | Low | Low | Backend/Product | **RESOLVED** (`b4689eb`): revocable `KycAccessLink` grant, superseded on resend, preview-safe confirmation, audited | — | closed |
| R7 | KYC-officer public file reachable with signed token | Low | Low | Backend | **MITIGATED** (`b4689eb`): opaque revocable token, 48h, confirmation POST, per-open audit | monitor open audit | ongoing |
| R8 | `api/docs` exposure in production | Low | Low | DevOps | — | restrict/auth-gate | before go-live |
| R9 | Audit-log tamper resistance not enforced | Low/Med | Low | Backend/DevOps | audit writes present | append-only storage + retention policy | before go-live |
| R10 | RLS not implemented (defence-in-depth) | Low | Low | Backend | composite FK + fail-closed manager | evaluate RLS behind tests | future |
| R11 | Backups unverified | Med | — | DevOps | **MECHANICALLY VERIFIED** (Phase 10): real pg_dump→restore into an independent DB, integrity + 113 migrations + tenant→branch intact, restored DB `migrate --check` exit 0 | encrypt + offsite + schedule + failure alert; re-run on a production-sized copy | before go-live |
| R12 | Pre-existing `tsc` errors (N6) | Info | — | Frontend | **RESOLVED** (this round): narrowed `i18n.language` to `'ar'\|'en'` in the two installments files; `npm run build` (tsc+vite) passes | — | closed |

Any accepted exception must record: justification, owner, compensating control, expiry, and review date. No open **Confirmed Critical/High application** risks.

## DEP-PILLOW-2026-12 — Pillow ImageMath divide/modulo crash (accepted, time-limited)

| Field | Value |
|---|---|
| Advisory | GHSA-rr9w-vmjp-9cg9 / CVE-2026-137940 |
| Package | Pillow 13.0.0 (latest release on 2026-12-22; no fixed version published) |
| Issue | `ImageMath` integer `/` and `%` with `INT32_MIN` and `-1` trigger a hardware divide exception (process crash) |
| Reachability in Qassa | Not reachable: `grep ImageMath backend/` finds no use. Uploads are decoded and re-encoded, never passed to `ImageMath`. |
| Impact if reached | Denial of service of one gunicorn worker (restarted automatically); no data exposure |
| Compensating controls | Upload size/dimension limits and decompression-bomb guard already in place |
| CI handling | `pip-audit --ignore-vuln GHSA-rr9w-vmjp-9cg9` in `.github/workflows/security.yml` |
| Owner | Project owner |
| Review / expiry | 2027-01-15 — upgrade Pillow as soon as a fixed release exists, then remove the ignore |
