# Qassa POS — Container Runtime Verification (Phase 3)

**Status: PARTIAL.** No Docker daemon is available in the audit environment, so images could not be built
or started here. Static/compose verification was executed; runtime checks are **BLOCKED** and must run in
CI (`.github/workflows/security.yml` → `container-scan`) or on a host with Docker.

## Executed here
| Check | Result |
|---|---|
| `docker compose -f docker-compose.yml config` | **valid** |
| `docker compose -f docker-compose.prod.yml config` (dummy required env) | **valid** |
| `docker compose -f docker-compose.staging.yml config` | to run in CI (same schema as prod) |
| Rendered prod config inspection | `read_only`, `no-new-privileges`, `cap_drop: ALL` + minimal caps, `pids_limit`, `mem_limit`, internal-only db/redis network — all present |
| Base-image digests are 64-hex and resolved from Docker Hub | ✅ (python/node/nginx/postgres/redis) |
| Migrations run (via venv, same code path as the container start command) | **exit 0** |
| db/redis publish no host ports; no `/var/run/docker.sock` mount anywhere | ✅ (grep) |
| Production image excludes dev deps/secrets (multi-stage + `.dockerignore`) | by construction; confirm with Trivy/`docker history` in CI |

## BLOCKED (run in CI or on a Docker host) — executable checklist
Build and start the production-equivalent stack, then verify:
- [ ] `docker build` of `deploy/backend.Dockerfile` and `deploy/web.Dockerfile` succeeds.
- [ ] Pinned digests pull for the **target architecture** (CI runs linux/amd64; the Coolify host may be arm64 — confirm the digests resolve there, or pin per-arch).
- [ ] Containers run as non-root (`docker exec … id` → not uid 0 for backend/worker).
- [ ] `cap_drop: ALL` does not break startup (postgres initdb, redis, nginx worker drop, gunicorn).
- [ ] Read-only roots work with the tmpfs mounts (backend `/tmp`, worker `/tmp` beat schedule, redis `/data`, nginx caches/conf).
- [ ] Health: all five services report `healthy`; `/api/v1/version` returns the commit.
- [ ] Static files served; a media upload + authenticated download round-trips (KYC headers present).
- [ ] Worker starts and processes a task; beat schedule writes to `/tmp`.
- [ ] Reverse proxy → web → backend path works; a tenant subdomain resolves.
- [ ] Graceful shutdown: `docker stop` lets in-flight gunicorn requests finish (SIGTERM, 30s grace).
- [ ] Persistence across restart: `pgdata` and `media` survive `docker compose down && up` (no data loss).
- [ ] Fault tests: kill backend → restarts healthy; stop db → backend unhealthy then recovers when db returns; stop redis → recovers; restart worker → resumes.

Record each result with its command and exit code in this file before flipping Phase 3 to PASS.
