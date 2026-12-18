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

## New helper
`backend/apps/core/files.py`: `sniff()`, `validate_upload()`, `secure_file_response()`.

## Deferred / owner action (not code-changed this pass)
- N4 Flutter secure storage (mobile build unverifiable here).
- N5 CI security gates + branch protection + Dependabot (workflow provided at `docs/security/ci/security.yml`).
- Refund & coupon/package concurrency `select_for_update` hardening (money path — needs owner review + gateway test).
- N6 pre-existing `tsc` type errors (optional typing fix).
- RLS as a future additional isolation layer.
- Base-image digest pinning; container `cap_drop`/`read_only`.

See `RESIDUAL_RISK_REGISTER.md` for owners/expiry.
