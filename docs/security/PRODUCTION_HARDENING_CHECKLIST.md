# Qassa POS — Production Hardening Checklist

Tick before/at go-live. ☐ = owner action, ✅ = already enforced in code.

## Application config (verify env in Coolify)
- ✅ `SECRET_KEY`, `POSTGRES_PASSWORD` required (boot fails if missing).
- ☐ `QASSA_ENV=production`, `DJANGO_DEBUG` unset/false.
- ✅ `QASSA_OTP_ECHO` ignored in production (code-enforced) — still set to `0`.
- ☐ Remove `E2E_PASSWORD` and `SEED_PASSWORD` (test accounts auto-deactivate).
- ☐ `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `QASSA_TENANT_BASE_DOMAIN`, `QASSA_PUBLIC_ADMIN_URL` set correctly.
- ✅ `DJANGO_BEHIND_TLS_PROXY=1`, `TRUSTED_PROXY_COUNT=2`.
- ☐ Restrict `/api/docs/` and `/api/schema/` in production (or auth-gate them).

## Secrets / credentials
- ☐ **Revoke the old Coolify API token**; confirm it returns 401.
- ☐ Rotate any secret ever shared in chat/logs.
- ☐ Provision a **least-privilege** Postgres role for the app (not SUPERUSER).
- ✅ Gateway secrets stored encrypted; webhook secret shown once.

## Network / edge (Cloudflare + compose)
- ☐ Full (strict) TLS; Authenticated Origin Pulls or Cloudflare-IP-only origin; hide origin IP.
- ☐ WAF + rate limiting + bot/DDoS on auth/OTP/leads/webhooks.
- ☐ Never cache authenticated or KYC/document responses (code sends `no-store`).
- ☐ Postgres/Redis internal-only (not published); Redis `requirepass`/ACL + memory limit.

## Containers
- ✅ Backend runs as non-root.
- ☐ Pin base images by digest; add `cap_drop: [ALL]`, `no-new-privileges`, resource limits; `read_only` where feasible.

## CI/CD & supply chain
- ✅ `.github/workflows/security.yml` committed (pip-audit, npm audit, semgrep, bandit, gitleaks, CycloneDX SBOM, Trivy container scan, named security-regression gates).
- ✅ Workflow uses `permissions: contents: read`.
- ☐ SHA-pin the third-party actions (`gitleaks/gitleaks-action`, `aquasecurity/trivy-action`) to verified commits before relying on them.
- ☐ Enable Dependabot/Renovate (dependency + GitHub-Actions ecosystems).
- ☐ **Branch protection on `main`** (owner, repo Settings → Branches):
  - Require a pull request before merging; require ≥1 review; dismiss stale approvals.
  - Require status checks to pass: `CI / backend`, `CI / frontend`, `CI / mobile`, and `Security / python-deps`, `js-deps`, `sast`, `secrets`, `container-scan`, `security-regression`.
  - Require branches up to date before merge; require conversation resolution.
  - Restrict force-pushes and deletions; apply to administrators.
  - Policy: a new confirmed reachable High/Critical blocks merge; any exception needs a justification, owner, compensating control, and expiry recorded in `RESIDUAL_RISK_REGISTER.md`.

## Logging / monitoring
- ✅ Audit trail for login failures, permission/role changes, device reg, KYC access, refunds, invoice cancellations, adjustments, exports, impersonation.
- ☐ Ensure audit records are not user/tenant-deletable (append-only storage/retention).
- ☐ Alerting: abnormal auth failures, repeated tenant-access violations, suspicious refunds, webhook error spikes, repeated offline-sync failures, privileged changes, unusual exports.
- ☐ Define retention + access control for audit logs.

## Backups / DR
- ☐ Automated encrypted Postgres backups + object-storage (media) backups; offsite; restricted credentials; PITR.
- ☐ **Test a restore** into an isolated environment; verify tenant isolation + financial integrity post-restore. Define RPO/RTO (suggested RPO ≤ 24h, RTO ≤ 4h; tune to business).

## Mobile
- ✅ Customer token + tablet device secret moved to `flutter_secure_storage` with migration (N4, code).
- ☐ Verify on a device/emulator: `flutter analyze` + `flutter test` for `mobile/` and `pos_tablet/` (no SDK in the audit env).
- ☐ Confirm Android `dataExtractionRules`/`fullBackupContent` exclude the secure-storage prefs file from cleartext backup (Keystore-encrypted already, so defence-in-depth).

## Post-deploy verification
- ☐ `https://kuw1.com/api/v1/version` shows the deployed commit.
- ☐ Smoke-test login/MFA, a sale, a refund, a KYC upload/download (download headers), an offline sync.
