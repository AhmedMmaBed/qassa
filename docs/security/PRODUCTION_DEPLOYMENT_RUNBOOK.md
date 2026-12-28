# Qassa POS — Production Deployment Runbook

Deploying `security/comprehensive-hardening` (or its merge into `main`) to the Coolify stack
(`docker-compose.prod.yml`). Written for the owner/operator. No secrets appear here — all come from
Coolify's environment/secret manager.

> This stack has **no separate migration/worker downtime window**: the backend runs migrations on start,
> and the reverse proxy keeps serving the old container until the new one is healthy. Expect **near-zero
> downtime** for additive releases like this one. A migration that rewrites large tables is the exception
> (none in this release — migrations `0008`–`0010` are additive).

## 0. Pre-deployment backup (do this first, every time)
1. Once the backup application is installed (`BACKUP_AND_DISASTER_RECOVERY.md`): run `qassa-backup predeploy` in its container. It must end without
   `FAILED`. It covers the database and the files, encrypted and off the server.
2. Until then: `pg_dump -U qassa -d qassa -Fc` in the db container and a `tar` of the `media` volume, stored off the host, encrypted.
3. Record the **currently deployed commit** (Coolify shows it; or `GET /api/v1/version`) so rollback has a target.
4. Confirm the backup restores into a throwaway database before proceeding (see `BACKUP_AND_DISASTER_RECOVERY.md`).

## 1. Required environment variables (names only — set in Coolify, never in files)
Required (deploy fails fast if missing): `DJANGO_SECRET_KEY`, `POSTGRES_PASSWORD`, `DJANGO_ALLOWED_HOSTS`,
`DJANGO_CSRF_TRUSTED_ORIGINS`, `QASSA_TENANT_BASE_DOMAIN`, `QASSA_PUBLIC_ADMIN_URL`, `PLATFORM_HOST`.
Production-correct values: `QASSA_ENV=production`, `DJANGO_DEBUG` unset, `QASSA_OTP_ECHO=0`,
`DJANGO_BEHIND_TLS_PROXY=1`, `TRUSTED_PROXY_COUNT=2`.
Must be **removed/empty in production**: `E2E_PASSWORD`, `SEED_PASSWORD`.
Optional integrations: `KLICKPAY_PRODUCTION_URL` (only once KlickPay confirms in writing), `COOLIFY_API_*`,
`QASSA_WHATSAPP_*`, `QASSA_PLATFORM_WA_INSTANCE`.

## 2. Credential rotation (before first production deploy)
- **Revoke the old Coolify API token** and issue a new one; confirm the old one returns 401. Set the new value in `COOLIFY_API_TOKEN`.
- Rotate `DJANGO_SECRET_KEY` and `POSTGRES_PASSWORD` if either was ever shared in chat/logs.
- Rotate the KlickPay merchant/webhook secrets if applicable. Never paste secrets into files or chat.

## 3. Container deployment order
Coolify/compose resolves this automatically via `depends_on` + health, but the intended order is:
1. `db` (wait `pg_isready`) → 2. `redis` (wait `ping`) → 3. `backend` (runs `migrate`, then gunicorn; healthcheck on `/api/v1/version`) → 4. `worker` (starts after backend healthy) → 5. `web` (nginx; after backend healthy).
The reverse proxy cuts over to `web` only once backend is healthy.

## 4. Database migration procedure
- Migrations run automatically in the backend container start command (`manage.py migrate --noinput`).
- This release adds `payments/0008` (refund idempotency key + partial unique index), `0009` (`KycAccessLink`),
  `0010` (KYC access composite FK + `uniq_kycdocument_tenant_id`). All additive; no data rewrite; safe online.
- If running migrations manually instead: `docker compose -f docker-compose.prod.yml exec backend python manage.py migrate`.

## 5. Post-deployment smoke tests
- `GET https://<platform-host>/api/v1/version` → returns the new commit.
- Log in (password + MFA where set); open the dashboard.
- Create a test sale and a refund on a test tenant; confirm the refund cannot exceed the payment.
- Upload a KYC document, then open it via a freshly sent officer link: the link shows the confirmation page,
  the document downloads on confirm (`Cache-Control: no-store`, `Content-Disposition: attachment`), and a
  re-send invalidates the previous link.
- Offline sale on the tablet → reconnect → sync; no duplicate invoice.
- Confirm a tenant subdomain and the platform host both resolve correctly; a suspended salon's service image 404s on the platform host.

## 6. Monitoring requirements
- Container health: all five services `healthy`; watch backend restart loops.
- Alert on: spikes in auth failures, repeated cross-tenant access violations, refund anomalies, payment
  webhook error spikes, repeated offline-sync failures, privileged-account changes, unusual export volume
  (see `SECURITY_AUDIT_REPORT.md` §logging).
- Bound log growth is configured (json-file, 10m×3 per container); ship logs off-host for retention.
- Resource limits are set (`mem_limit`, `pids_limit`); alert on OOM kills and tune limits to the host.

## 7. Rollback

### Triggers
- Backend fails its healthcheck / restart loop after deploy.
- `/api/v1/version` does not advance, or smoke tests fail.
- Error rate, 5xx, or payment/refund failures spike after cutover.
- A migration error (should not occur — additive release).

### Application rollback
- In Coolify, redeploy the previous commit/image (the proxy keeps the last healthy container until the rollback is healthy).
- Or via git: `git revert <merge-commit>` (or reset `main` to the pre-deploy commit) and redeploy.

### Database rollback / recovery
- The schema changes are additive, so an app rollback alone needs **no** DB downgrade — the older code simply
  ignores the new `idempotency_key` column, `KycAccessLink` table and the extra constraints.
- Only if you must reverse the schema: `python manage.py migrate payments 0007` (drops the new objects).
  Do this **only** with a current backup, as it discards KYC access-grant rows.
- For data corruption, restore the pre-deploy dump into a fresh db volume and re-point the stack.

### Estimated downtime
- Normal release: **near-zero** (health-gated cutover). Full restore-from-backup: dominated by dump size — target RTO ≤ 4h, RPO ≤ 24h (tune to business; see `BACKUP_AND_DISASTER_RECOVERY.md`).

## 8. Base-image update & rollback (digest pinning — R5)
Base images are pinned by digest (`image:tag@sha256:…`) in the Dockerfiles and compose files, so builds are
reproducible and a silently-republished tag cannot change what ships.

**Update (keep security patches flowing):**
- Preferred: enable the **Renovate** GitHub App (`renovate.json` is committed). It reads the visible tag,
  finds the new digest, and opens a PR bumping only the `@sha256` — CI then rebuilds and Trivy-scans it.
- Manual: `docker buildx imagetools inspect <image>:<tag>` to read the current digest, then replace the
  `@sha256:` value in `deploy/backend.Dockerfile`, `deploy/web.Dockerfile`, `backend/Dockerfile`,
  `frontend/Dockerfile`, `docker-compose.yml` and `docker-compose.prod.yml`.

**Rollback a base-image bump:** revert the one-line digest change (git revert the Renovate PR or restore the
previous `@sha256`) and redeploy. Because only the digest changed, rollback is exact and isolated.

## 8b. Staging deployment (Phase 2 — do this before every production release)
Staging is a **separate** Coolify resource, never alongside production.
1. Coolify → new resource → Docker Compose → `deploy/docker-compose.staging.yml`.
2. Set staging env (names in `deploy/docker-compose.staging.yml`): a **staging-only** `DJANGO_SECRET_KEY`
   (never the production key), a staging `POSTGRES_PASSWORD`, staging domain in `DJANGO_ALLOWED_HOSTS` /
   `PLATFORM_HOST` / `QASSA_TENANT_BASE_DOMAIN` / `QASSA_PUBLIC_ADMIN_URL`. Leave WhatsApp disabled and
   KlickPay on its sandbox URL. `SEED_PASSWORD`/`E2E_PASSWORD` may be set **on staging only** for synthetic data.
3. Attach a staging domain + TLS; deploy. The backend seeds synthetic tenants on first boot.
4. Run the acceptance suites against staging: container runtime checklist, ZAP, k6, business E2E.
5. Staging uses independent volumes (`pgdata_staging`, `media_staging`) — it never touches production data.

## 9b. Production deployment sequence (Phase 15 — owner-gated)
1. Review and approve the PR. 2. Verify staging acceptance recorded. 3. Verify CI checks green.
4. Confirm a fresh backup completed. 5. Confirm backup **restores** (re-run on a production-sized copy).
6. Record the current production version (`/api/v1/version`). 7. Record current container image refs/digests.
8. Review migration requirements (this release: additive `0008`–`0010`). 9. **Obtain explicit deploy approval.**
10. Deploy the approved release. 11. Apply migrations (auto on backend start; `migrate --noinput`).
12. Verify all five containers `healthy`. 13. Run post-deployment smoke tests (§5). 14. Watch errors/latency.
15. Confirm business-transaction integrity (a sale, a refund, an offline sync, a KYC open). 16. Approve, or roll back.

### Rollback triggers (any one → roll back)
Authentication failures · tenant-isolation failures · incorrect payment behaviour · refund inconsistencies ·
inventory inconsistencies · lost offline transactions · migration failure · significant API error-rate rise ·
container restart loops · serious performance regression.

Application rollback and database recovery are **separate** (see §7): roll the app back first (health-gated,
near-zero downtime); only touch the DB if data integrity is affected, and never assume a migration reverses
safely without a backup.

## 9. Network & privilege posture (reference)
- `db` and `redis` sit on an **internal-only** Docker network: no internet route, not reachable by the proxy, no published ports.
- Every service: `cap_drop: ALL` (minimal caps added back), `no-new-privileges`, non-root app processes,
  read-only root filesystem where compatible (backend, worker, redis, web) with tmpfs for writable paths.
- To disable network isolation if it ever conflicts with the Coolify proxy: remove the two `networks:` blocks
  and the per-service `networks:` keys from `docker-compose.prod.yml` (db/redis still publish no ports).
