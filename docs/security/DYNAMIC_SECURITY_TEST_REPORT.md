# Qassa POS — Dynamic Security Test Report (OWASP ZAP, Phase 7)

**Status: BLOCKED.** OWASP ZAP is not available, there is no running staging instance in the audit
environment, and active scanning against production (`kuw1.com`) is forbidden. DAST was **not executed**.
Below is the executable plan plus the static evidence that stands in for it until ZAP runs on staging.

## Static evidence already covering ZAP's main checks
- **Object-level & function-level authorization:** 167-endpoint matrix (`API_SECURITY_INVENTORY.md`) +
  cross-tenant IDOR sweep (`test_security_cross_tenant_idor`) + F6 host tests.
- **Security headers / cookies / CSRF / CORS / HSTS:** set in Django settings (reviewed in
  `SECURITY_AUDIT_REPORT.md`); sensitive downloads send `no-store`/`attachment`/`nosniff`.
- **File upload / unauthorized file access:** magic-byte validation + private KYC access
  (`test_security_file_hardening`, `test_security_f5_kyc_access`).
- **Host validation:** `HostMiddleware` + F6 tests.

## Executable plan (run against the isolated staging stack only)
1. Deploy `deploy/docker-compose.staging.yml`; seed synthetic tenants A and B and one account per role
   (platform admin, support, A/B owner, branch manager, accountant, cashier, employee, customer, device, anon).
2. Passive + baseline:
   ```
   docker run --rm -t ghcr.io/zaproxy/zaproxy zap-baseline.py -t https://staging.kuw1.com -r zap-baseline.html
   ```
3. API scan from the OpenAPI schema (`/api/schema`):
   ```
   zap-api-scan.py -t https://staging.kuw1.com/api/schema -f openapi -r zap-api.html
   ```
4. Authenticated scan per role (ZAP context with the session cookie/token), focusing on BOLA/BFLA and
   tenant isolation: as A's owner, attempt B's object ids and confirm 403/404 (never 2xx/data).
5. Controlled active scan on staging only; **never** against production.
6. Reproduce every scanner alert manually before classifying it as a real finding; fix release-blocking
   confirmed issues and add a regression test; export **sanitized** HTML/JSON reports to `docs/security/`.

Do not classify any ZAP alert as a confirmed vulnerability without manual reproduction.
