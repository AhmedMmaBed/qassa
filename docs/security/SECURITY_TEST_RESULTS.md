# Qassa POS — Security Test Results (actually executed)

Environment: local PostgreSQL 16 cluster + Redis + project venv (Django 5.2.20, Pillow 13.0.0). Frontend under Node 22. Commands and real outputs below.

## Backend test suite
- **Baseline (before changes), commit `62df97b`:** `231 passed` (0 failed). `makemigrations --check` → *No changes detected*.
- **After dependency upgrade (Django 5.2.20, Pillow 13.0.0):** `231 passed`.
- **After Phase 8 file hardening + new tests:** `239 passed`.
- **After Phase 2 IDOR tests:** **`241 passed`**, `makemigrations --check` → *No changes detected*.

New security tests added (all passing):
- `tests/test_security_file_hardening.py` — 8 tests (magic-byte validation, disguised-upload rejection end-to-end, private download headers, officer-link TTL, image bomb/non-image rejection, pixel cap).
- `tests/test_security_cross_tenant_idor.py` — 2 tests (cross-tenant object read/write denial sweep; export scoping).

Pre-existing security-relevant tests re-run and passing: `test_tenancy_isolation.py`, `test_klickpay.py`, `test_offline.py`, `test_pos_pin.py`, `test_permissions_control.py`, `test_security_review.py`, `test_api_permissions_idempotency.py`, `test_staff_second_factor.py`.

## Dependency scans
- `pip-audit -r backend/requirements.txt` → **No known vulnerabilities found** (was 53 across Django+Pillow).
- `npm audit` (frontend) → **found 0 vulnerabilities** (was 1 critical + 2 high).

## Static analysis
- **Semgrep** (`--config auto`, backend): 6 warnings, no errors — reviewed (urllib host is config-derived = SSRF-safe; `@csrf_exempt` is the HMAC-verified webhook; unvalidated-password sites are internal seed/e2e commands). No code change required.
- **Bandit**: 3 medium (B310 urllib audit on the same reviewed integration calls), rest low. No true positive.

## Frontend
- `npx vite build` → success. `npx vitest run` → **9 passed**.
- `npx tsc -b` → **pre-existing** type errors in `installments.tsx` / `pages/Installments.tsx` (N6), present at base commit, not introduced here; build still succeeds.

## Git-history secret scan
- Pickaxe/regex scan over full history → **no hard-coded secrets**.

## Could NOT be executed (recorded, not skipped silently)
- OWASP ZAP DAST (no Docker daemon; and live target prohibited).
- Trivy container scan (no Docker daemon).
- Flutter `analyze`/build/instrumented tests (no SDK).
- Backup restore test (no access/backup artifact).
