# Qassa POS — Production Acceptance Matrix

Status values: **PASS**, **FAIL**, **NOT TESTED**, **BLOCKED** (needs infra not in this env),
**REQUIRES OWNER APPROVAL/ACTION**, **N/A**. Nothing unexecuted is marked PASS.

| ID | Requirement | Procedure | Expected | Actual | Evidence | Status | Owner | Remaining action |
|---|---|---|---|---|---|---|---|---|
| A1 | Bundle checksum matches | `sha256sum` | `40ef5e0d…db50` | identical | §P1 report | PASS | Sec | — |
| A2 | Bundle integrity | `git bundle verify` | okay | okay | §P1 | PASS | Sec | — |
| A3 | 15 commits import on baseline | fetch into clean `62df97b` clone | 15 commits, tip `a19ef78` | 15, tip matches | §P1 | PASS | Sec | — |
| A4 | No secrets/artifacts committed | grep diff + name scan | none | none | §P1 | PASS | Sec | — |
| A5 | Push branch / open PR | `git push` + PR | branch on remote | — | read-only clone | BLOCKED | Owner | transfer repo, then push (bundle provided) |
| B1 | Staging stack defined | compose + env | deployable | file created | `docker-compose.staging.yml` | PREPARED | Sec | owner deploys to Coolify |
| B2 | Staging isolated (no prod secrets/data) | review | isolated vols/env, mocks | yes | staging compose | PASS (config) | Sec | verify on deploy |
| C1 | Dockerfiles build | `docker build` | success | — | no daemon | BLOCKED | Owner/CI | run CI `container-scan` |
| C2 | Compose valid | `docker compose config` | valid | valid (both) | §P3 | PASS | Sec | — |
| C3 | Non-root, cap_drop, no-new-privileges, read-only | rendered config inspect | applied | applied | §P3 | PASS (config) | Sec | runtime confirm in CI |
| C4 | Migrations run in container | container start | applied | — | no daemon (verified via venv: exit 0) | PARTIAL | Owner/CI | confirm in staging |
| C5 | Static/media serve; worker; healthchecks; graceful shutdown; restart persistence | run stack | healthy | — | no daemon | BLOCKED | Owner/CI | staging/CI |
| C6 | db/redis ports not exposed; no docker socket | config inspect | internal only | internal-only net, no ports | §P3 | PASS (config) | Sec | runtime confirm |
| D1 | Trivy image scan | `trivy image` | reviewed | — | no Trivy/daemon | BLOCKED | Owner/CI | CI `container-scan` |
| D2 | Python deps audit | `pip-audit` | clean | clean | §P14 | PASS | Sec | — |
| D3 | JS deps audit | `npm audit` | 0 high | 0 | §P14 | PASS | Sec | — |
| D4 | SBOM | CycloneDX | present | from manifests (not built images) | `SBOM*.json` | PARTIAL | Sec | regenerate from built image in CI |
| E1 | CI security workflow correct | static review + YAML validate | valid, least-priv | valid | `.github/workflows/security.yml` | PASS (static) | Sec | activate on push |
| E2 | Renovate configured | review | valid | valid | `renovate.json` | PASS (static) | Owner | enable Renovate app |
| E3 | Branch protection on main | repo settings | enforced | — | no admin | REQUIRES OWNER | Owner | apply checklist |
| F1 | Flutter analyze/test/build | flutter CLI | pass | — | no SDK | BLOCKED | Owner/CI | run in CI (ci.yml `mobile`) |
| F2 | Secure-storage code correct + migration | static review | correct | correct | §F report | PASS (static) | Sec | device runtime confirm |
| F3 | Offline queue preserved across upgrade | static review + plan | preserved | preserved (design) | §F report | PASS (static) | Owner | device test plan |
| G1 | OWASP ZAP authed scan | ZAP on staging | reviewed | — | no ZAP/staging | BLOCKED | Owner | run plan §DAST |
| G2 | Security headers / cookies / CSRF / CORS | code review | secure | secure (settings) | `SECURITY_AUDIT_REPORT.md` | PASS (static) | Sec | confirm via ZAP |
| H1 | Tenant/account/RBAC workflows | automated tests | pass | pass | backend suite | PASS | Sec | staging E2E for UX |
| H2 | POS sale/shift/receipt/reports | automated tests | pass | pass | `test_phase3/4` | PASS | Sec | staging E2E |
| H3 | Refund (full/partial/concurrent/dup) | automated tests | pass | pass | `test_security_refund_concurrency`, `test_klickpay` | PASS | Sec | provider reconciliation on staging |
| H4 | Inventory (concurrent, balances) | automated tests | pass | pass | `test_security_concurrency_r3`, inventory tests | PASS | Sec | staging E2E |
| H5 | Offline POS (sync, no dup) | automated tests | pass | pass | `test_offline` | PASS | Sec | device E2E |
| H6 | Subscription limits/expiry | automated tests | pass | pass | `test_security_concurrency_r3`, platform tests | PASS | Sec | staging E2E |
| H7 | KYC upload/access/expiry/revoke/audit | automated tests | pass | pass | `test_security_f5_kyc_access` | PASS | Sec | staging E2E |
| I1 | Load/perf baseline | k6 on staging | measured | — | no staging/k6 | BLOCKED | Owner | run `perf/k6-staging.js` |
| J1 | Backup → restore integrity | pg_dump/pg_restore | counts+migrations match | match | §P10 | PASS | DBRE | encrypt+offsite+schedule (owner) |
| J2 | Backup encryption/offsite/retention | procedure | defined | defined | `BACKUP_AND_DISASTER_RECOVERY.md` | REQUIRES OWNER | Owner | configure in infra |
| K1 | Old Coolify token revoked | Coolify | 401 | — | no access | REQUIRES OWNER | Owner | revoke + verify 401 |
| K2 | E2E/SEED/DEBUG/OTP_ECHO off in prod | Coolify env | off | documented | checklist | REQUIRES OWNER | Owner | set env |
| K3 | SMTP + reset/invite email | authorized test | works | — | no SMTP | REQUIRES OWNER | Owner | configure + test |
| L1 | Cloudflare TLS/WAF/rate/cache rules | Cloudflare | set | — | no access | REQUIRES OWNER | Owner | apply checklist |
| M1 | Monitoring + alerts | infra | configured | plan only | `INCIDENT_RESPONSE_PLAYBOOK.md` | REQUIRES OWNER | Owner | wire alerts |
| N1 | Full regression | see §P14 | pass | pass (exit 0) | §P14 | PASS | Sec | — |
| N2 | Deployment + rollback runbook | doc | complete | complete | `PRODUCTION_DEPLOYMENT_RUNBOOK.md` | PASS | Sec | — |
