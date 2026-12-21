# Security: comprehensive hardening (tenant isolation, financial concurrency, KYC access, mobile secrets, containers, CI)

**Branch:** `security/comprehensive-hardening` → `main`
**Base:** `62df97b` · **16 commits** · backend tests **231 → 257 passing** · frontend `npm run build` passes (tsc + vite) · backup/restore verified

## Summary
End-to-end security audit and hardening on an isolated environment (PostgreSQL 16 + Redis, synthetic data only — no production access). No critical or high-severity holes were found in the application logic; the isolation, auth, payment and offline layers are sound. This PR updates vulnerable dependencies, closes a set of standard issues, and adds a permanent security regression suite plus a CI security workflow.

All findings, evidence and verification are under `docs/security/` (23 reports + SBOM). Risk-ranked; see `SECURITY_AUDIT_REPORT.md` and `RESIDUAL_RISK_REGISTER.md`.

## What changed

### Dependencies (F1–F4)
- Django `5.2.18 → 5.2.20`, Pillow `12.3.0 → 13.0.0` — `pip-audit` now clean.
- vite `→ 8.4.4`, react-router-dom `→ 7.18.8` — `npm audit` reports 0 vulnerabilities.

### Financial concurrency (R2, R3)
- **Refunds** take a `select_for_update` lock on the payment and recompute the refundable balance under it, with a durable idempotency key; the external gateway call is made outside the lock. Sum of non-failed refunds can never exceed the payment.
- **Loyalty points** redemption serialised per customer (row lock) — no double-spend.
- **Subscription branch/staff limits**: Subscription row locked and the usage counted under the lock, closing a count-then-create TOCTOU.
- Coupon / package / stock paths confirmed already row-locked, now covered by tests.

### KYC document access (F5)
- Replaced the stateless 7-day signed URL with a revocable server-side grant (`KycAccessLink`): opaque token, 48h expiry, superseded when documents are re-sent. `GET` renders a confirmation page only (safe for WhatsApp/scanner link previews — consumes nothing); the file streams on explicit `POST`, recorded and audited. DB composite FK binds a grant to its own salon's document.

### Tenant host resolution (F6)
- Public service-image endpoint is now fail-closed: a company host serves only its own salon's image, and a suspended salon's image is hidden on the platform host (matching the storefront's 404 policy). Device PIN auth documented as non-exploitable by design (secret-bound; session pinned to the device's own tenant).

### Mobile credential storage (N4)
- Customer login token and tablet device HMAC secret moved to `flutter_secure_storage` (Keychain / Keystore-backed), with safe migration from `SharedPreferences`. Offline sale queue preserved; logout clears the customer token.

### Upload / file hardening (N1–N3)
- Magic-byte content validation on uploads (not just extension); sensitive documents served as private downloads (`no-store`, `attachment`, `noindex`, `nosniff`); decompression-bomb pixel cap on image processing.

### Container hardening (R5)
- All base images digest-pinned (`image:tag@sha256:…`) in both Dockerfiles and compose files; production backend is multi-stage (no build tooling in prod) with graceful gunicorn shutdown.
- Every prod service: `cap_drop: ALL` + minimal caps, `no-new-privileges`, read-only root + tmpfs (backend/worker/redis/web), `pids_limit`, `mem_limit`, bounded logging.
- `db` and `redis` on an internal-only network (no internet, not reachable by the proxy, no published ports). `.dockerignore` added; `renovate.json` keeps digests/deps current.

### API authorization matrix
- `scripts/audit_endpoints.py` + `API_SECURITY_INVENTORY.md`: all **167 endpoints** classified — 110 tenant (membership + RBAC), 23 platform-staff, 18 public, 10 customer-app, 6 self-only. No authorization gaps; the 5 unauthenticated object-level routes are each keyed by an unguessable token/reference.

### Frontend typing (N6)
- Narrowed `i18n.language` to `'ar' | 'en'` in the two installments files so `tsc -b` is clean and `npm run build` passes end to end.

### CI security (N5)
- `.github/workflows/security.yml`: least-privilege token; pip-audit, npm audit, semgrep, bandit, gitleaks, CycloneDX SBOM, Trivy container scan, and a named security-regression suite (isolation / payment / refund / offline / concurrency / file) against real PostgreSQL + Redis. Branch-protection recommendations in `PRODUCTION_HARDENING_CHECKLIST.md`.

## Tests
- Backend **257 passing** (was 231); 24 new security tests, incl. 8 real-thread PostgreSQL concurrency tests (no SQLite for lock verification). `makemigrations --check` clean.
- `pip-audit` clean; `npm audit` 0; `vite build` succeeds.
- New: `test_security_refund_concurrency.py` (3), `test_security_concurrency_r3.py` (5), `test_security_f6_tenant_host.py` (4), `test_security_f5_kyc_access.py` (4), `test_security_file_hardening.py` (8), `test_security_cross_tenant_idor.py` (2).

## Migrations
- `payments/0008` (refund idempotency key + partial unique constraint)
- `payments/0009` (`KycAccessLink` model)
- `payments/0010` (KYC access tenant-integrity composite FK)

All additive and backward-compatible; no data migration, no destructive change.

## Not verified here (environment limits)
- Flutter runtime (`flutter analyze`/`test`) — no SDK; code + static review only. Runs in CI.
- Docker image builds, container startup/healthchecks, Trivy image scan — no daemon/scanner in the audit env; wired into the CI `container-scan` job. Compose files validate with `docker compose config`.
- Live DAST (OWASP ZAP) and backup restore test — require infra access; tracked as owner actions.

## Production acceptance (final)
A full acceptance pass was run. Executed with evidence: git-bundle integrity, a real PostgreSQL
backup→restore (integrity + migrations verified), and the full regression (257 backend + frontend + audits,
all exit 0). Prepared for owner execution: an isolated staging stack (`deploy/docker-compose.staging.yml`),
a k6 load script, and acceptance reports under `docs/security/` (`PRODUCTION_ACCEPTANCE_REPORT.md`,
`PRODUCTION_ACCEPTANCE_MATRIX.md`, container/scan/DAST/Flutter/business/performance/backup reports,
`PRODUCTION_OWNER_ACTIONS.md`). Blocked on infrastructure (owner/CI): Docker image build+runtime, Trivy,
Flutter runtime, ZAP, load test, Coolify/Cloudflare config, CI activation + branch protection. No
unexecuted test is marked PASS.

## Owner actions before unrestricted production approval
1. Revoke the old Coolify API token; remove `E2E_PASSWORD` / `SEED_PASSWORD` in production.
2. Enable the security workflow checks + branch protection on `main` + Dependabot.
3. Configure and test-restore backups.
4. Run Flutter analysis/tests in CI.

Readiness: **CONDITIONALLY READY** — code-level security verified; full approval pending the operational items above.

## Rollback
Revert the merge commit (or reset `main` to `62df97b`); migrations `0008`–`0010` are additive and safe to leave, or reverse with `migrate payments 0007`.
