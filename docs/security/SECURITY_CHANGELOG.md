# Security Changelog

## [security/comprehensive-hardening] — 2026-12-18 (from 62df97b)

### Fixed (verified with tests)
- **Dependencies:** Django 5.2.18→5.2.20, Pillow 12.3.0→13.0.0 (pip-audit now clean); vite→8.4.4, react-router-dom→7.18.8 (npm audit now clean). [F1–F4]
- **KYC/file handling:** uploads validated by content magic bytes, not just extension [N1]; KYC documents and signed contracts served as private downloads (`Cache-Control: no-store`, `Content-Disposition: attachment`, `X-Robots-Tag: noindex`, `nosniff`) [N2]; officer KYC links 7 days→48 hours [F5]; decompression-bomb pixel cap on service-image processing [N3].
- **Isolation hardening:** public service images marked `nosniff`+`noindex` on the shared platform host [F6].

### Added
- `backend/apps/core/files.py` — `sniff`, `validate_upload`, `secure_file_response`.
- `backend/tests/test_security_file_hardening.py` (8 tests).
- `backend/tests/test_security_cross_tenant_idor.py` (2 tests).
- `docs/security/` — full audit report set, SBOMs, CI security workflow template.

### Tests
- Backend: 231 → **241 passing**; `makemigrations --check` clean.
- Frontend: `vite build` + `vitest` (9) pass.

### Known / deferred (owner)
- Flutter secure storage for token + device secret; CI security gates + branch protection + Dependabot; refund/coupon concurrency locks; backup restore test; base-image digest pinning. See `RESIDUAL_RISK_REGISTER.md`.
