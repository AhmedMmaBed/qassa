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
- ☐ Add `docs/security/ci/security.yml` (pip-audit, npm audit, semgrep, secret scan, SBOM).
- ☐ Set workflow `permissions: contents: read`; SHA-pin third-party actions.
- ☐ Enable Dependabot/Renovate; branch protection requiring CI + security + tests on `main`.

## Logging / monitoring
- ✅ Audit trail for login failures, permission/role changes, device reg, KYC access, refunds, invoice cancellations, adjustments, exports, impersonation.
- ☐ Ensure audit records are not user/tenant-deletable (append-only storage/retention).
- ☐ Alerting: abnormal auth failures, repeated tenant-access violations, suspicious refunds, webhook error spikes, repeated offline-sync failures, privileged changes, unusual exports.
- ☐ Define retention + access control for audit logs.

## Backups / DR
- ☐ Automated encrypted Postgres backups + object-storage (media) backups; offsite; restricted credentials; PITR.
- ☐ **Test a restore** into an isolated environment; verify tenant isolation + financial integrity post-restore. Define RPO/RTO (suggested RPO ≤ 24h, RTO ≤ 4h; tune to business).

## Mobile
- ☐ Move customer token + tablet device secret to `flutter_secure_storage`.
- ☐ Enable `dart pub audit` + `flutter analyze` in CI; exclude secrets from Android backup.

## Post-deploy verification
- ☐ `https://kuw1.com/api/v1/version` shows the deployed commit.
- ☐ Smoke-test login/MFA, a sale, a refund, a KYC upload/download (download headers), an offline sync.
