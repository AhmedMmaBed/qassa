# Qassa POS — Comprehensive Security Audit Report

- **Repository:** `ammarnabileg/qassa`
- **Reviewed base commit:** `62df97b` (tip of `main` at engagement start)
- **Work branch:** `security/comprehensive-hardening`
- **Date:** 2026-12-18
- **Standards referenced:** OWASP ASVS v4.0.3 (targeting L2), OWASP Top 10 (2021), OWASP API Security Top 10 (2023), OWASP MASVS v2, CWE, CVSS v3.1.
- **Method:** Static analysis (Semgrep, Bandit), dependency/SCA (pip-audit, npm audit, CycloneDX SBOM), git-history secret scan, manual source review, and **executed** backend regression tests against a locally provisioned PostgreSQL 16 + Redis stack with synthetic data.

> This report records only what was actually executed. Findings are separated into *Confirmed / Fixed & verified / Suspected / Not tested / Requires owner action*. No claim of formal certification or regulatory compliance is made.

---

## 1. Scope and environment

In-scope: Django backend, React frontend, Flutter customer app (`mobile/`) and POS tablet (`pos_tablet/`), PostgreSQL schema, Docker/Coolify deployment config, GitHub Actions, and all payment/KYC/offline flows.

**Local test environment actually stood up:** PostgreSQL 16 (unprivileged local cluster) + Redis + Python venv with project dependencies. The full backend suite and the new security suite run here. Frontend builds/tests run under Node 22.

**Environmentally blocked (could NOT be executed here), recorded honestly:**
- Docker daemon unavailable → no container image scanning (Trivy) and no container-based OWASP ZAP DAST.
- Flutter/Dart SDK not installed → Flutter static review only; no `flutter analyze`/build/instrumented tests.
- No production access → no live DAST against `kuw1.com` (also prohibited by the engagement rules), no Coolify/Cloudflare changes, no backup restore test.

---

## 2. Summary of results

| Prior finding | Title | Severity (app-risk) | Status |
|---|---|---|---|
| F1 | Django 5.2.18 known CVEs | Medium | **Fixed & verified** (→5.2.20, pip-audit clean) |
| F2 | Pillow 12.3.0 image CVEs | Medium | **Fixed & verified** (→13.0.0, pip-audit clean) |
| F3 | Vite dev-server RCE CVE | Medium (dev only) | **Fixed & verified** (→8.4.4, npm audit clean) |
| F4 | React Router SSR CVEs | Low (SPA, not SSR) | **Fixed & verified** (→7.18.8, npm audit clean) |
| F5 | KYC officer link valid 7 days | Low | **Fixed & verified** (→48h + no-store/attachment/noindex) |
| F6 | Host check skipped on platform host | Low/Info | **Addressed** (noindex/nosniff; by-design access documented) |
| N1 | KYC upload validated by extension only | Medium | **Fixed & verified** (magic-byte validation) |
| N2 | Sensitive docs served inline, cacheable | Medium | **Fixed & verified** (attachment + no-store) |
| N3 | No decompression-bomb cap on images | Low | **Fixed & verified** (pixel cap) |
| N4 | Customer/token stored in SharedPreferences (Flutter) | Low/Medium | **Suspected** — recommend `flutter_secure_storage` (not changed; mobile build unverifiable here) |
| N5 | CI: no security scanning, broad token perms, unpinned actions | Low | **Requires owner action** — ready-to-add workflow provided |
| N6 | Pre-existing `tsc -b` type errors in installments screens | Info | **Confirmed pre-existing** (not security; not introduced here) |

**Confirmed critical/high application-logic vulnerabilities: 0.** The platform's core security design (tenant isolation, authentication, payment webhook, offline till integrity) was independently verified as strong — see the dedicated reports.

**Readiness decision: CONDITIONALLY READY.** All confirmed findings are fixed and verified in code with regression tests; remaining items are owner-operational (CI, secret/token rotation, Coolify/Cloudflare, backups) and one mobile hardening recommendation. See `SECURITY_RELEASE_GATE.md`.

---

## 3. Findings (detailed)

### F1 — Outdated Django with known CVEs
- **Severity:** Medium · **CWE-1035/1104** (use of vulnerable component)
- **Module/file:** `backend/requirements.txt`
- **Root cause:** Pinned `Django==5.2.18`; pip-audit reported 11 advisories on the 5.2 line.
- **Impact:** DoS and admin-surface issues depending on reachability.
- **Fix implemented:** `Django==5.2.20`.
- **Verification:** `pip-audit -r requirements.txt` → *No known vulnerabilities found*; full suite 231→(unchanged)→passed after upgrade.
- **Residual risk:** Track future 5.2.x advisories via Dependabot (N5).
- **Status:** Fixed & verified.

### F2 — Outdated Pillow with image-processing CVEs
- **Severity:** Medium · **CWE-787/416/400**
- **Module/file:** `backend/requirements.txt`; used by `apps/catalog/services/images.py` and KYC image handling.
- **Root cause:** `Pillow==12.3.0`; numerous memory-safety/DoS CVEs fixed in 13.0.0.
- **Impact:** User-uploaded images reach Pillow; malformed images could crash workers or worse.
- **Fix implemented:** `Pillow==13.0.0`. APIs used (`Image.open`, `ImageOps.exif_transpose`, `convert`, `thumbnail`, `save`) are unchanged in 13.x — verified no breakage.
- **Verification:** pip-audit clean; image tests pass.
- **Status:** Fixed & verified.

### F3 — Vite dev-server RCE advisory
- **Severity:** Medium (development only) · **CWE-1327**
- **Module/file:** `frontend/package.json` (devDependency).
- **Root cause:** `vite` in the 8.3.x range with a network-exposed dev-server RCE advisory.
- **Reachability:** Production serves static files via nginx; the dev server is never deployed. Risk is to developer machines running `vite dev --host`.
- **Fix implemented:** `vite@8.4.4`.
- **Verification:** `npm audit` → 0 vulnerabilities; `vite build` succeeds; `vitest` 9 passed.
- **Status:** Fixed & verified.

### F4 — React Router SSR advisories
- **Severity:** Low (app is a client-side SPA, no SSR) · **CWE-1321/400**
- **Fix implemented:** `react-router-dom@7.18.8`.
- **Verification:** npm audit clean; build + tests pass.
- **Status:** Fixed & verified.

### F5 — Long-lived unauthenticated KYC officer links
- **Severity:** Low · **CWE-200/613**
- **Module/file:** `backend/apps/payments/api/views.py` (`PublicOfficerFileView`, `SendToOfficerView`), `apps/payments/services/kyc.py`.
- **Root cause:** Django-signed links to identity documents were valid for 7 days; files served inline and cacheable.
- **Preconditions:** Attacker must obtain the signed URL (e.g. a forwarded WhatsApp message); the token itself is unforgeable without `SECRET_KEY`.
- **Impact:** Exposure of a salon's identity documents for the link's lifetime.
- **Fix implemented:** TTL 7 days → **48 hours**; all sensitive document responses now `Cache-Control: no-store`, `Content-Disposition: attachment`, `X-Robots-Tag: noindex`, `nosniff`, `Referrer-Policy: no-referrer` (new `apps/core/files.py::secure_file_response`). Officer WhatsApp message wording updated to 48h.
- **Verification:** `tests/test_security_file_hardening.py::test_officer_link_expires_in_hours_not_days` and `::test_kyc_file_served_as_private_download`.
- **Residual risk:** True single-use consumption deferred — link-preview crawlers in messaging apps would consume a one-time link before the officer opens it. Recommend a short-lived authenticated confirmation step if single-use is required.
- **Status:** Fixed & verified.

### F6 — Host validation skipped on the platform host (public image / device endpoints)
- **Severity:** Low/Informational · **CWE-639**
- **Module/file:** `backend/apps/catalog/api/views.py::PublicServiceImageView`, `backend/apps/tenancy/api/pin.py::_device`.
- **Analysis:** On a company subdomain the tenant is enforced. On the shared platform host (`request.domain_tenant_id is None`) the service-image endpoint serves any active service image by global id. These are **public marketing images** and the multi-salon store app legitimately needs cross-salon images by id, so locking would break product behaviour. The device endpoint’s real control is the HMAC device secret, not the host check.
- **Fix implemented:** Added `X-Content-Type-Options: nosniff` and `X-Robots-Tag: noindex` to public service images so tenant images aren’t search-indexed; behaviour preserved.
- **Status:** Addressed; residual accepted by design and documented. See `TENANT_ISOLATION_REPORT.md`.

### N1 — KYC upload validated by filename extension only
- **Severity:** Medium · **CWE-434** (unrestricted upload)
- **Module/file:** `backend/apps/payments/services/kyc.py::upload`.
- **Root cause:** Only the filename suffix was checked; a non-image/non-PDF renamed to an allowed extension would be stored.
- **Fix implemented:** `apps/core/files.py::validate_upload` checks magic bytes (PDF/PNG/JPEG/WEBP/GIF) and rejects mismatches regardless of filename.
- **Verification:** `tests/test_security_file_hardening.py` (disguised-HTML rejected end-to-end; real PDF accepted).
- **Status:** Fixed & verified.

### N2 — Sensitive documents served inline and cacheable
- **Severity:** Medium · **CWE-524/200**
- **Fix implemented:** see F5 `secure_file_response` applied to all KYC/contract responses (salon, platform, officer).
- **Status:** Fixed & verified.

### N3 — No decompression-bomb guard on image processing
- **Severity:** Low · **CWE-409**
- **Module/file:** `backend/apps/catalog/services/images.py`.
- **Fix implemented:** explicit `Image.MAX_IMAGE_PIXELS` cap (~40 MP) + dimension check; `DecompressionBombError` handled → `image_invalid`.
- **Verification:** `tests/test_security_file_hardening.py::test_image_pixel_cap_is_configured`, `::test_image_store_rejects_non_image`.
- **Status:** Fixed & verified.

### N4 — Flutter customer/POS credentials in SharedPreferences
- **Severity:** Low/Medium · **CWE-922** (insecure storage of sensitive info)
- **Module/file:** `mobile/lib/main.dart` (customer token in `shared_preferences`); `pos_tablet/lib/state.dart`/`offline.dart` (device `id.secret`).
- **Analysis:** On non-rooted devices SharedPreferences is app-private, but it is not hardware-backed/encrypted. The POS tablet’s device HMAC secret is the more sensitive item (signs offline receipts). Server-side controls (HMAC verification, server re-pricing, idempotency, device revocation) already bound the blast radius of a stolen secret.
- **Recommendation (not implemented — mobile build unverifiable here):** store the customer token and the tablet device secret in `flutter_secure_storage` (Keystore/Keychain). Add device-secret rotation + revocation UX.
- **Status:** Suspected; owner decision. See `FLUTTER_SECURITY_AUDIT.md`.

### N5 — CI has no security gates; broad token; unpinned actions
- **Severity:** Low · **CWE-1104/347**
- **Fix:** ready-to-add workflow and recommendations in `docs/security/ci/security.yml` and `SECURITY_RELEASE_GATE.md`. Requires owner to commit + enable branch protection.
- **Status:** Requires owner action.

### N6 — Pre-existing TypeScript errors in installments screens
- **Severity:** Informational
- **Evidence:** `tsc -b` reports `string` not assignable to `"ar"|"en"` in `src/installments.tsx` and `src/pages/Installments.tsx` at base commit `62df97b` (files untouched by this engagement). `vite build` and `vitest` still succeed.
- **Status:** Confirmed pre-existing; not a security issue. Optional one-line typing fix recommended so `tsc` can gate CI.

---

## 4. Verified strengths (independently re-checked)

See `TENANT_ISOLATION_REPORT.md`, `PAYMENT_SECURITY_REPORT.md`, `OFFLINE_POS_SECURITY_REPORT.md`, `BUSINESS_LOGIC_SECURITY_REPORT.md`. Highlights:
- Tenant isolation is defence-in-depth: fail-closed `TenantManager`, save-guard, and **PostgreSQL composite foreign keys** blocking cross-tenant references even if ORM guards are bypassed. Confirmed by executed tests including a DB-level `IntegrityError`.
- `X-Tenant` is only honoured for an active membership; never read from the body; PIN sessions bound to salon+branch; platform support is read-only.
- Customer OTP: CSPRNG codes, Argon2-hashed, 5 attempts under `select_for_update`, 3/10-min request cap, Django-signed tokens.
- PIN login: device HMAC, progressive lockout, per-device hourly cap, row-locked to stop parallel guessing.
- KlickPay webhook: HMAC-SHA256 over raw body + timestamp, constant-time compare; status re-confirmed server-side, never trusted from the redirect.
- Offline till: 256-bit device secret, HMAC-SHA256 (constant-time), **server re-prices every receipt** (client total never trusted), idempotent on uuid, seq-reuse blocked, time-window validated.

---

## 5. Deliverables index

`EXECUTIVE_SUMMARY.md`, `THREAT_MODEL.md`, `ATTACK_SURFACE_INVENTORY.md`, `API_SECURITY_INVENTORY.md`, `PERMISSION_MATRIX.md`, `TENANT_ISOLATION_REPORT.md`, `BUSINESS_LOGIC_SECURITY_REPORT.md`, `PAYMENT_SECURITY_REPORT.md`, `OFFLINE_POS_SECURITY_REPORT.md`, `FLUTTER_SECURITY_AUDIT.md`, `DEPENDENCY_AUDIT.md`, `INFRASTRUCTURE_SECURITY_REPORT.md`, `OWASP_COMPLIANCE_MATRIX.md`, `SECURITY_TEST_RESULTS.md`, `SECURITY_REMEDIATION_LOG.md`, `PRODUCTION_HARDENING_CHECKLIST.md`, `BACKUP_AND_DISASTER_RECOVERY.md`, `INCIDENT_RESPONSE_PLAYBOOK.md`, `SECURITY_RELEASE_GATE.md`, `RESIDUAL_RISK_REGISTER.md`, `SECURITY_CHANGELOG.md`, `SBOM-python.json`, `SBOM-frontend.json`.
