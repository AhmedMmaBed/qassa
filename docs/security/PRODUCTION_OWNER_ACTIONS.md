# Qassa POS — Production Owner Actions

The single checklist of everything that must be done by the owner (needs credentials, infrastructure
access, or a repository/production change) before Qassa can move from **CONDITIONALLY READY** to full
production approval. Nothing here could be executed from the read-only audit environment.

## 1. Repository (GitHub)
- [ ] Transfer `ammarnabileg/qassa` to your account (or grant push access), then import the security
  branch from the bundle and push it:
  ```
  git bundle verify qassa-security-hardening.bundle
  git fetch qassa-security-hardening.bundle security/comprehensive-hardening:security/comprehensive-hardening
  git switch security/comprehensive-hardening
  git push -u origin security/comprehensive-hardening
  ```
- [ ] Open a PR into `main` using `docs/security/PULL_REQUEST.md`. **Do not merge** until staging acceptance + CI pass.
- [ ] Enable the Renovate GitHub App (config: `renovate.json`).
- [ ] **Branch protection on `main`:** require PR + ≥1 review; require status checks `CI / backend|frontend|mobile`
  and `Security / python-deps|js-deps|sast|secrets|container-scan|security-regression`; require up-to-date
  branches + conversation resolution; block force-push and deletion; apply to admins.
- [ ] Pin the third-party actions (`gitleaks/gitleaks-action`, `aquasecurity/trivy-action`) to reviewed commit SHAs.

## 2. Secrets & credentials (Coolify)
- [ ] **Revoke the old Coolify API token**; confirm it returns 401; set a new `COOLIFY_API_TOKEN`.
- [ ] Remove `E2E_PASSWORD` and `SEED_PASSWORD` from production env.
- [ ] Ensure `QASSA_ENV=production`, `DJANGO_DEBUG` unset, `QASSA_OTP_ECHO=0`.
- [ ] Confirm `DJANGO_SECRET_KEY`, `POSTGRES_PASSWORD`, KlickPay secrets are set and were never shared in chat/logs (rotate if in doubt — see the rotation note below).
- [ ] Provision a least-privilege Postgres role for the app (not SUPERUSER).

## 3. Coolify production configuration (Phase 11)
- [ ] Health checks enabled on backend; persistent volumes for `pgdata` and `media`.
- [ ] Resource limits applied; deployment access restricted; **admin MFA** enabled.
- [ ] Deployment logs do not expose secrets.
- [ ] **SMTP** configured; test password-reset and invitation delivery with an authorized test account.
- [ ] Automated **encrypted** DB + media backups scheduled, offsite, with failure alerting (see `BACKUP_RESTORE_TEST_REPORT.md`).

### Credential-rotation note (do not rotate blindly)
Rotating `DJANGO_SECRET_KEY` invalidates existing sessions and **signed links** (password-reset,
invitations, customer tokens). Rotating device secrets logs out tablets and breaks **unsynced offline
sales** until re-registered. Rotating KlickPay secrets affects **webhooks**. Plan a window, warn users,
and sync offline tills first. Require explicit approval before live rotation.

## 4. Cloudflare (Phase 12)
- [ ] Full (strict) TLS; valid origin cert; HTTPS redirect.
- [ ] WAF + rate limiting + DDoS + bot protection — **without** blocking registered devices, payment
  callbacks (KlickPay webhook), or legitimate customers (test on staging first).
- [ ] Hide origin IP; allow origin only from Cloudflare (Authenticated Origin Pulls / IP allowlist).
- [ ] Cache: **never** cache authenticated responses, KYC documents, or financial data; keep per-tenant
  responses from being cached across domains.
- [ ] Confirm trusted-proxy chain matches `TRUSTED_PROXY_COUNT=2`.

## 5. Runtime verification to run in CI / on a host (Phases 3, 4, 6, 7, 9)
- [ ] CI `container-scan`: build both images, Trivy image + config + secret scan, SBOM from the built image.
- [ ] Flutter: `flutter analyze` + `flutter test` (ci.yml `mobile`), then the device plan in `FLUTTER_RUNTIME_TEST_REPORT.md`.
- [ ] Deploy staging (`deploy/docker-compose.staging.yml`); run the container runtime checklist (`CONTAINER_RUNTIME_VERIFICATION.md`).
- [ ] OWASP ZAP authenticated scan on staging (`DYNAMIC_SECURITY_TEST_REPORT.md`).
- [ ] k6 load test on staging (`perf/k6-staging.js`); record capacity.

## 6. Monitoring & incident response (Phase 13)
- [ ] Wire alerts: availability, API error rate, latency, PG/Redis health, worker queue, disk, backup
  failures, TLS expiry, auth-failure spikes, cross-tenant access attempts, excessive refunds, payment
  reconciliation failures, offline-sync failures, privileged-account changes, KYC access anomalies.
- [ ] Confirm alerts never carry financial/personal data. Review `INCIDENT_RESPONSE_PLAYBOOK.md`.

## 7. Go-live
- [ ] All of the above done; staging acceptance recorded; CI green; backup restore re-verified on a
  production-sized copy; then follow `PRODUCTION_DEPLOYMENT_RUNBOOK.md` and give explicit deploy approval.
