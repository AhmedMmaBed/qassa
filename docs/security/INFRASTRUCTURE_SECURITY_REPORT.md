# Qassa POS — Infrastructure & DevOps Security Report

Reviewed from config only (no production access; nothing changed in Coolify/Cloudflare). Sources: `backend/Dockerfile`, `deploy/*.Dockerfile`, `docker-compose.prod.yml`, `.github/workflows/*`, `backend/qassa/settings.py`.

## Docker (reviewed)
- **Backend image** runs as non-root (`useradd app; USER app`), `--no-cache-dir`, gunicorn 3 workers. Good.
- **Frontend image** multi-stage → static assets served by `nginx:1.27-alpine`. Good (no dev server in prod).
- **Compose (prod):** secrets injected from the platform env (`${VAR:?}` = required); Postgres/Redis have healthchecks; KYC media on a named volume; TLS-proxy headers configured (`DJANGO_BEHIND_TLS_PROXY=1`, `TRUSTED_PROXY_COUNT=2`).
- **Recommendations:** pin base images by digest; add `read_only: true` + `cap_drop: [ALL]` + `security_opt: [no-new-privileges]` where feasible; set container memory/CPU limits; ensure Postgres/Redis are **not** published to the host/public network (internal compose network only); do not expose `api/docs` publicly in production.

## Operational safety switches (verified in code)
- `OTP_ECHO` is forced off in production (`settings.py`: `... and ENVIRONMENT != "production"`).
- `DEBUG` from env (defaults off outside development).
- `e2e_users` **deactivates** the test accounts when `E2E_PASSWORD` is unset, and only deactivates (never creates) in production. `seed_dev` runs only when `SEED_PASSWORD` is set.
- `SECRET_KEY` and `POSTGRES_PASSWORD` **refuse to boot** without a value outside dev/test.

## GitHub Actions (reviewed) — N5
- Workflows: `ci.yml` (backend pytest with real Postgres+Redis, frontend build, Flutter), plus mobile/tablet/PWA/salon build + `release.yml`.
- **No `pull_request_target`** (good — no untrusted-PR secret exposure).
- Android signing secrets used only in build jobs.
- **Gaps:** no explicit `permissions:` block (defaults too broad → set `permissions: contents: read`); actions pinned to tags not SHAs; no security scanning (pip-audit/npm audit/semgrep/secret-scan/SBOM); no Dependabot/Renovate.
- **Remedy:** add `docs/security/ci/security.yml` (provided) and enable branch protection requiring it.

## Coolify (owner checklist — cannot verify from here)
- Revoke the **old API token** (confirm a request with it returns 401).
- Rotate secrets; confirm env vars are not printed in deploy logs.
- Protect SSH keys / deployment permissions; enable admin MFA.
- Add company domains on the **`web`** service (adding on `backend` fails TLS — known).

## PostgreSQL / Redis (owner checklist)
- Postgres: not publicly reachable; TLS in transit; least-privilege app role (the app does not need SUPERUSER in production — provision a role with only needed grants); backups with restricted credentials; connection limits/timeouts.
- Redis: internal-only, `requirepass`/ACL, memory limit + eviction policy, disable dangerous commands; it holds throttle/session/lock data — treat as sensitive.

## Cloudflare (owner checklist)
- Full (strict) TLS to origin; Authenticated Origin Pulls or restrict origin to Cloudflare IPs; hide origin IP.
- WAF + rate limiting + bot/DDoS protection on `/api/v1/auth/*`, `/app/otp/*`, `/public/leads`, webhooks.
- **Cache:** never cache authenticated responses or KYC/document endpoints (they now send `Cache-Control: no-store`); ensure no per-tenant response is cached across hosts.

## Not tested
Container image scanning (Trivy — no Docker daemon), live infra posture, Cloudflare/Coolify settings.
