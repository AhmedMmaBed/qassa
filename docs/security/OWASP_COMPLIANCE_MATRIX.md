# Qassa POS — Standards Mapping (OWASP ASVS v4.0.3, targeting Level 2)

Status legend: **Met** / **Partial** / **Owner** (operational) / **N/T** (not tested here).

| ASVS area | Control | Status | Evidence |
|---|---|---|---|
| V1 Architecture | Documented trust boundaries, tenant model | Met | `THREAT_MODEL.md`, `ATTACK_SURFACE_INVENTORY.md` |
| V2 Authentication | Argon2 hashing; min-length 10 + validators | Met | `settings.py` |
| V2 | MFA for privileged roles (owner/finance/accountant) | Met | `MFA_REQUIRED_ROLES` |
| V2 | OTP CSPRNG, hashed, rate-limited, single-use | Met | `customers/services/otp.py` |
| V2 | Brute-force lockout (PIN progressive + device cap) | Met | `tenancy/api/pin.py` |
| V3 Session | HttpOnly, Secure, SameSite=Lax, 12h, rotation on login | Met | `settings.py`; Django `login()` |
| V3 | CSRF protection on cookie-auth | Met | CsrfViewMiddleware; webhook exempt is HMAC-verified |
| V4 Access Control | Per-method RBAC; tenant + branch scope; deny by default | Met | `tenancy/api/base.py`, `PERMISSION_MATRIX.md` |
| V5 Validation/Encoding | DRF serializers; ORM parameterization; upload magic-byte | Met | `apps/*/api`, `core/files.py` |
| V5 | SSRF defence | Partial | outbound hosts config-derived (`API_SECURITY_INVENTORY.md`) |
| V6 Crypto | Fernet-encrypted gateway secrets; signed tokens; HMAC receipts/webhook | Met | `core/secrets.py`, `payments`, `pos/offline` |
| V7 Error/Logging | Central error handler; audit trail of sensitive actions | Partial | `core/errors.py`, `audit/`; add alerting (Owner) |
| V8 Data Protection | KYC private storage; no-store/attachment; no secrets in logs | Met | `core/files.py`, `payments` |
| V9 Communications | TLS (proxy), HSTS, proxy header, CSRF trusted origins | Met/Owner | `settings.py`; Cloudflare strict TLS (Owner) |
| V10 Malicious Code | No eval/exec/pickle; SCA clean; secret scan clean | Met | scans |
| V11 Business Logic | Server-authoritative pricing/refund/shift | Met | `BUSINESS_LOGIC_SECURITY_REPORT.md` |
| V12 Files/Resources | Type validation, size+pixel caps, private serve | Met | `core/files.py`, `catalog/services/images.py` |
| V13 API | REST schema; object/function-level auth | Met | `API_SECURITY_INVENTORY.md` |
| V14 Config | Secrets from env; prod switches; secure headers | Met/Owner | `settings.py`, compose; infra checklist |

**MASVS (mobile):** see `FLUTTER_SECURITY_AUDIT.md` — STORAGE Partial (N4), rest Met/N-T.

No ASVS *certification* is claimed; this is a self-assessed mapping with evidence. Full L2 verification requires the operational (Owner) and mobile items closed, plus a DAST pass in staging.
