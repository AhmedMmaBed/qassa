# Qassa POS — Security Remediation Log

Branch `security/comprehensive-hardening`, from `62df97b`.

| ID | Change | Files | Commit | Verified |
|---|---|---|---|---|
| F1 | Django 5.2.18 → 5.2.20 | `backend/requirements.txt` | `738d72b` | pip-audit clean; 241 tests |
| F2 | Pillow 12.3.0 → 13.0.0 | `backend/requirements.txt` | `738d72b` | pip-audit clean; image tests |
| F3 | vite → 8.4.4 | `frontend/package.json`, lock | `738d72b` | npm audit 0; build+vitest |
| F4 | react-router-dom → 7.18.8 | `frontend/package.json`, lock | `738d72b` | npm audit 0 |
| N1 | Magic-byte upload validation | `backend/apps/core/files.py`, `apps/payments/services/kyc.py` | `738d72b` | `test_security_file_hardening` |
| N2 | Private download headers for sensitive docs | `backend/apps/core/files.py`, `apps/payments/api/views.py` | `738d72b` | `test_security_file_hardening` |
| F5 | Officer KYC link 7d → 48h | `backend/apps/payments/api/views.py`, `services/kyc.py` | `738d72b` | `test_security_file_hardening` |
| N3 | Decompression-bomb pixel cap | `backend/apps/catalog/services/images.py` | `738d72b` | `test_security_file_hardening` |
| F6 | nosniff + noindex on public images | `backend/apps/catalog/api/views.py` | `f6d70f0` | full suite |
| P2 | Cross-tenant IDOR regression sweep | `backend/tests/test_security_cross_tenant_idor.py` | `f6d70f0` | 241 tests |

## Round 2 — concurrency, KYC access, device storage, CI (fixed & verified)
| ID | Change | Files | Commit | Verified |
|---|---|---|---|---|
| R2 | Online refund made concurrency-safe: `select_for_update` on the payment + durable idempotency key; refundable recomputed under the lock | `backend/apps/payments/services/refunds.py`, `models.py`, `api/views.py`, migration `0008` | `6806caf` | `test_security_refund_concurrency` (3 real-thread PG tests) |
| R3a | Points redemption serialised per customer (row lock) — no double-spend | `backend/apps/pos/services/sales.py` | `19f9dae` | `test_security_concurrency_r3::points` |
| R3b | Subscription branch/staff limit TOCTOU closed: Subscription row lock + count under the lock | `backend/apps/platform/services/limits.py`, `tenancy/api/views.py`, `staff/api/views.py` | `19f9dae` | `test_security_concurrency_r3::branch_limit` |
| R3c | Coupon / package / stock concurrency proven already-locked | `backend/tests/test_security_concurrency_r3.py` | `19f9dae` | 3 real-thread PG tests |
| F6✓ | **Real** tenant resolution on public service image: fail-closed; suspended salon hidden on platform host; company-host isolation | `backend/apps/catalog/api/views.py` | `18845d6` | `test_security_f6_tenant_host` (4 tests) |
| F5✓ | **Full** KYC officer access: revocable server-side grant (`KycAccessLink`), opaque token, 48h, superseded on resend, preview-safe GET page + POST-to-view, audited, DB composite FK | `backend/apps/payments/models.py`, `services/kyc.py`, `api/views.py`, migrations `0009`/`0010` | `b4689eb` | `test_security_f5_kyc_access` (4), `test_klickpay` |
| N4 | Flutter token + tablet device secret → `flutter_secure_storage`, with migration | `mobile/lib/secure.dart`, `mobile/lib/main.dart`, `pos_tablet/lib/secure.dart`, `pos_tablet/lib/offline.dart`, both `pubspec.yaml` | `c40f6d6` | static review only (no Flutter SDK) |
| N5 | CI security workflow with named release gates (deps, secrets, SAST, SBOM, container scan, security-regression) | `.github/workflows/security.yml` | `ce6344b` | YAML validated; gates mirror local runs |
| R5 | Container hardening: digest-pinned base images, multi-stage backend (no build tools in prod), `cap_drop: ALL` + minimal caps, `no-new-privileges`, read-only roots + tmpfs, pids/mem limits, bounded logs, graceful gunicorn, `.dockerignore`, db/redis on an internal-only network | `deploy/backend.Dockerfile`, `deploy/web.Dockerfile`, `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.prod.yml`, `docker-compose.yml`, `.dockerignore`, `backend/.dockerignore`, `frontend/.dockerignore`, `renovate.json` | (this round) | `docker compose config` validates both stacks; image build + Trivy scan run in CI (`container-scan`) — no daemon/scanner here |

## New models / helpers
- `backend/apps/core/files.py`: `sniff()`, `validate_upload()`, `secure_file_response()`.
- `backend/apps/payments/models.py`: `KycAccessLink` (revocable KYC access grant).

## Deferred / owner action (not code-changed this pass)
- N4 runtime verification on a physical device (`flutter analyze`/`flutter test`) — code + static review done; device run pending.
- N6 pre-existing `tsc` type errors (optional typing fix).
- RLS as a future additional isolation layer.
- Base-image digest pinning; container `cap_drop`/`read_only`.
- Backup restore test; audit-log append-only storage.

See `RESIDUAL_RISK_REGISTER.md` for owners/expiry.
