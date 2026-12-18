# Qassa POS — API Security Inventory (OWASP API Top 10 2023)

171 routes in `backend/qassa/urls.py`. Full schema at `docs/openapi.yaml` and `/api/schema/`.

| OWASP API risk | Status in Qassa | Evidence |
|---|---|---|
| API1 Broken Object-Level Auth (BOLA/IDOR) | Mitigated | tenant-scoped querysets + `get_object_or_404`; `test_security_cross_tenant_idor.py` |
| API2 Broken Authentication | Mitigated | session+MFA, OTP (CSPRNG+Argon2+lock), PIN (device+lockout), signed tokens |
| API3 Broken Object Property-Level Auth (mass assignment) | Mitigated | DRF serializers with explicit fields; tenant id never from body | 
| API4 Unrestricted Resource Consumption | Mostly mitigated | scoped throttles (login/mfa/public/lead/send); pagination (CursorPagination, page 50); image size+pixel caps. *Add per-tenant quotas at the edge (Cloudflare).* |
| API5 Broken Function-Level Auth | Mitigated | per-method `required_permissions`; `IsPlatformStaff`; admin dev-only |
| API6 Unrestricted Access to Sensitive Business Flows | Mitigated | refund/discount permissions; server-side pricing; audit |
| API7 SSRF | Low | outbound calls go to fixed configured hosts (KlickPay/Evolution/Coolify); URLs from settings, not user input. Semgrep flagged `urllib` use — reviewed: host is config-derived, not attacker-controlled. |
| API8 Security Misconfiguration | Mitigated | secure cookies, HSTS, nosniff, XFO DENY, host middleware; `api/docs` exposure to restrict (checklist) |
| API9 Improper Inventory Management | Partially | OpenAPI schema maintained; restrict public docs in prod |
| API10 Unsafe Consumption of 3rd-party APIs | Mitigated | webhook HMAC+timestamp; server-side payment confirmation; no trust in redirects |

## OWASP Top 10 (2021) quick map
- A01 Broken Access Control → see API1/API5 + `TENANT_ISOLATION_REPORT.md`: Mitigated.
- A02 Cryptographic Failures → Argon2, Fernet-encrypted gateway secrets, signed tokens, TLS: Mitigated.
- A03 Injection → Django ORM throughout; one parameterized raw `cursor` (advisory lock); no `eval/exec/pickle/os.system`: Mitigated.
- A04 Insecure Design → multi-layer isolation, server-authoritative money: Strong.
- A05 Security Misconfiguration → see checklist (docs exposure, container flags): Mostly.
- A06 Vulnerable Components → fixed (F1–F4); SBOM + CI gate recommended.
- A07 Auth Failures → strong (see auth sections).
- A08 Integrity Failures → signed tokens/receipts; CI SHA-pinning recommended.
- A09 Logging/Monitoring → audit log present; add alerting (see logging report in checklist).
- A10 SSRF → Low (see API7).
