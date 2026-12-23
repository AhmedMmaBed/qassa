# Qassa POS — Final Go-Live Checklist (authoritative)

**Repo:** AhmedMmaBed/qassa · **PR:** #1 · **Branch:** `security/comprehensive-hardening` · **Base:** `62df97b`
**Latest commit:** `4125f65` · **CI:** 10/10 green · **Decision:** **CONDITIONALLY READY**

Status values: PASS · FAIL · BLOCKED (infra not in the audit env) · NOT TESTED · N/A · REQUIRES OWNER APPROVAL/ACTION.
No unexecuted test is marked PASS. This file is the single source of truth; per-area detail lives in the
named reports.

## A. Release gates
| # | Requirement | Expected | Actual | Evidence | Status | Owner | Next action |
|---|---|---|---|---|---|---|---|
| A1 | All 10 GitHub CI checks pass | green | backend/frontend/mobile/python-deps/js-deps/secrets/sbom/sast/container-scan/security-regression all success on `4125f65` | PR #1 checks | **PASS** | — | — |
| A2 | Branch protection on `main` | required PR + 10 checks + no force-push/delete + conversation resolution | not applied — **session proxy forbids repo-settings writes** | HTTP 403 "Write access to this GitHub API path is not permitted through this proxy" | **REQUIRES OWNER ACTION** | Owner | run the command in `PRODUCTION_OWNER_ACTIONS.md §1` (ready, verified payload) |
| A3 | CI security exceptions reviewed | each justified, time-boxed | reviewed — see §B | **PASS** | Sec | — |
| A4 | No unresolved release-blocking vulns | none | none confirmed | audit report | **PASS** | Sec | — |
| A5 | Docker runtime verified (build+health) | containers healthy | compose validates; build/health not run (no daemon) | `CONTAINER_RUNTIME_VERIFICATION.md` | **BLOCKED** | Owner/CI | run on a Docker host / staging |
| A6 | Flutter secure storage verified on device | analyze+test+build+device flows | code + static review done; runtime not run (no SDK) | `FLUTTER_RUNTIME_TEST_REPORT.md` | **BLOCKED** | Owner/CI | ci.yml `mobile` runs analyze+test; device plan pending |
| A7 | Offline POS upgrade + sync verified | no lost/duplicate sales | covered by `test_offline`; device upgrade path static-reviewed | `BUSINESS_ACCEPTANCE_REPORT.md` | **PARTIAL** | Owner | device E2E |
| A8 | Dynamic staging security (ZAP) | completed | not run (no ZAP/staging) | `DYNAMIC_SECURITY_TEST_REPORT.md` | **BLOCKED** | Owner | deploy staging + run plan |
| A9 | Business acceptance (staging E2E) | all workflows pass | server-side covered by 257 tests; UI E2E pending | `BUSINESS_ACCEPTANCE_REPORT.md` | **PARTIAL** | Owner | staging walkthrough |
| A10 | Load testing to agreed targets | measured capacity | not run (no staging/k6); script provided | `PERFORMANCE_ACCEPTANCE_REPORT.md`, `perf/k6-staging.js` | **BLOCKED** | Owner | run on staging |
| A11 | Backup restoration verified | restore succeeds | **real pg_dump→restore**: counts + 113 migrations + tenant→branch intact; restored DB `migrate --check` exit 0 | `BACKUP_RESTORE_TEST_REPORT.md` | **PASS (mechanical)** | DBRE | encrypt+offsite+schedule on prod-sized copy |
| A12 | Coolify production config | verified | checklist prepared; no access | `PRODUCTION_OWNER_ACTIONS.md §2–3` | **REQUIRES OWNER** | Owner | apply + verify |
| A13 | Cloudflare production config | verified | checklist prepared; no access | `PRODUCTION_OWNER_ACTIONS.md §4` | **REQUIRES OWNER** | Owner | apply + verify |
| A14 | Obsolete credentials revoked | old Coolify token 401; E2E/SEED removed | not verifiable here | — | **REQUIRES OWNER** | Owner | revoke + confirm 401 |
| A15 | Monitoring prepared | alerts defined | defined | `INCIDENT_RESPONSE_PLAYBOOK.md`, §D below | **PREPARED** | Owner | wire to infra |
| A16 | Deployment + rollback approved | runbook + triggers | complete | `PRODUCTION_DEPLOYMENT_RUNBOOK.md` | **PASS (doc)** | Owner | approve at release |

## B. CI exception review (Task 2)
### Trivy (`.trivyignore`) — all entries time-boxed, review 2027-03-01
| CVE | Package | Installed→Fix | Runtime presence | Reachability | Decision |
|---|---|---|---|---|---|
| CVE-2026-124709 | openssl (base OS) | — | TLS lib present | QUIC not served (gunicorn HTTP/1.1 behind nginx/CF) → not reachable | accept, time-boxed |
| CVE-2026-150246 | shadow-utils/passwd | 1:4.17.5 | present | needs local interactive account; app unprivileged, no untrusted shell | accept, time-boxed |
| CVE-2025-47273 | setuptools | 70.3.0→78.1.1 | build tool in image | build-time only; not invoked at runtime | accept; option: strip from runtime venv (future) |
| CVE-2026-97687 / 97689 | urllib3 (pip-vendored) | 2.7.0→2.8.0 | inside pip | app HTTP uses stdlib urllib + gateway client, not urllib3 as a client | accept, time-boxed |
| CVE-2026-114613 / GHSA-6v7p-g79w-8964 | msgpack (pip-vendored) | 1.1.2→1.2.3 | inside pip | not imported by the app | accept, time-boxed |
Reviewer note: exceptions are justified by **deployment context and runtime reachability**, not merely "app
doesn't call it." Residual risk Low. Future hardening: upgrade base again when debian/pip publish fixes
(Renovate tracks), and consider removing pip/setuptools from the final venv.

### Semgrep / Bandit — risk-based blocking policy
- **Bandit (`-ll`, medium+ severity)** is the deterministic, pinned Python SAST gate; it must be clean (it is).
- **Semgrep `--config auto --severity ERROR`** blocks on high-confidence ERROR findings; advisory (audit,
  WARNING) rules are reported but non-gating because `auto` is nondeterministic across rule updates and
  audit rules need human triage. This is the documented risk-based policy — a meaningful Python issue is
  still caught by Bandit even if semgrep rates it WARNING.
- **Suppressions** (`# nosec B310` + `# nosemgrep`) on 3 `urlopen` calls (Coolify, WhatsApp, KlickPay):
  URLs come from trusted settings/DB, never user input → not SSRF. The `@csrf_exempt` on the KlickPay
  webhook is HMAC-verified (reviewed). Each suppression carries an inline justification.
- **Suppression** (`# nosemgrep` sqlalchemy-execute-raw-query) on the training-mode reset (`tenancy/services/training.py`):
  table names come from a constant list and are quoted with psycopg `Identifier`; the tenant id is a bound parameter.

### GitHub Actions
- Least-privilege: workflow `permissions: contents: read`; `secrets` job adds only `pull-requests: read`.
- Gitleaks uses only `secrets.GITHUB_TOKEN`; no custom/production secrets are exposed to PR builds.
- **Third-party actions NOT SHA-pinned** (`gitleaks/gitleaks-action@v2`, `aquasecurity/trivy-action@master`)
  — resolving the SHAs needs API access to those repos, which this session's proxy blocks. **Owner action:**
  pin both to reviewed commit SHAs (see `PRODUCTION_OWNER_ACTIONS.md §1`). Severity: supply-chain, Medium.

## C. Flutter secure storage acceptance (Task 3, static)
PASS (static): tokens/device-secret in `flutter_secure_storage` (v11, Keystore/Keychain); `write()` never
falls back to plaintext; `read()` only falls back to reading a legacy prefs token (no new exposure);
pos_tablet migrates a legacy secret into secure storage and strips it from prefs; offline queue preserved;
no token/secret logging (`grep` clean). Runtime/device matrix (14 scenarios) pending — `FLUTTER_RUNTIME_TEST_REPORT.md`.

## D. Monitoring (Task 11) — to wire into existing infra
Availability/API error rate/latency; PG health + connections + **lock waits**; Redis memory; worker queue
depth + failed jobs; container health + restarts; disk; backup-failure; TLS expiry. Security/financial:
repeated auth failures, cross-tenant access violations, suspicious/duplicate refunds, payment-reconciliation
failures, offline-sync failures, device revocations, privileged-role changes, abnormal KYC access. Alerts
must carry no financial/PII payload. Thresholds/owners/escalation: `INCIDENT_RESPONSE_PLAYBOOK.md`.

## E. Repository note
The repository is currently **public**. If the source is meant to stay private, the owner should set it
private in GitHub settings (not changed here). This is a visibility decision, separate from branch protection.
