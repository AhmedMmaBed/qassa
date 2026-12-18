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

## Round 2 — 2026-12-18 (concurrency, KYC access, device storage, CI)

### Fixed (verified with tests)
- **R2 refund concurrency:** online refunds now take a `select_for_update` lock on the payment and recompute the refundable balance under it, with a durable idempotency key; sum of non-failed refunds can never exceed the payment. External gateway call made outside the lock. [`6806caf`]
- **R3 concurrency:** points redemption serialised per customer (row lock) so points can't be double-spent; subscription branch/staff limit TOCTOU closed with a Subscription row lock + count under the lock; coupon/package/stock proven already row-locked. [`19f9dae`]
- **F6 (real fix):** public service-image endpoint is fail-closed — a company host serves only its own salon's image, and a suspended salon's image is hidden on the platform host (matching the storefront). Device PIN auth shown non-exploitable by design (secret-bound, session pinned to the device's tenant). [`18845d6`]
- **F5 (full remediation):** KYC officer links replaced by a revocable server-side grant (`KycAccessLink`): opaque token, 48h expiry, superseded when documents are re-sent, preview-safe (GET renders a confirmation page and consumes nothing; POST streams the file), every opening audited, DB composite FK binds a grant to its own salon's document. [`b4689eb`]
- **N4:** Flutter customer token and tablet device HMAC secret moved to `flutter_secure_storage` with safe migration; offline queue preserved; logout clears the customer token. Code + static review (no Flutter SDK to run `analyze`). [`c40f6d6`]
- **N5:** `.github/workflows/security.yml` added — least-privilege token; deps (pip-audit/npm audit), secret scan (gitleaks), SAST (semgrep/bandit), CycloneDX SBOM, Trivy container scan, and a named security-regression suite (isolation/payment/refund/offline/concurrency/file). Branch-protection recommendations in `PRODUCTION_HARDENING_CHECKLIST.md`.

### Added
- `backend/apps/payments/models.py::KycAccessLink` + migrations `0008` (refund idempotency), `0009`/`0010` (KYC access + tenant-integrity FK).
- Tests: `test_security_refund_concurrency.py` (3), `test_security_concurrency_r3.py` (5), `test_security_f6_tenant_host.py` (4), `test_security_f5_kyc_access.py` (4) — all real-thread/two-tenant where relevant.

### Tests (round 2)
- Backend: 241 → **257 passing**; `makemigrations --check` clean; no SQLite used for lock tests (real PostgreSQL + `transaction=True`).

### Preserving this work without push access
This session is a read-only clone, so the branch is exported as a verifiable, compact git bundle
(`qassa-security-hardening.bundle`, ~129 KB — the 9 security commits only; it requires the base commit
`62df97b`, which your repo already has). Import it into a normal clone of `ammarnabileg/qassa`:
```
git bundle verify qassa-security-hardening.bundle             # integrity check (reports base 62df97b required)
git fetch qassa-security-hardening.bundle security/comprehensive-hardening:security/comprehensive-hardening
git switch security/comprehensive-hardening                   # the branch is now local
```
Then push it to the (transferred) GitHub repo and open a PR into `main`.

### Known / deferred (owner)
- Flutter runtime verification (`flutter analyze`/`test` on a device); enable branch protection + Dependabot; backup restore test; base-image digest pinning; audit-log append-only storage. See `RESIDUAL_RISK_REGISTER.md`.
