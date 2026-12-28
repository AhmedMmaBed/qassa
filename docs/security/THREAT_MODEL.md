# Qassa POS — Threat Model (STRIDE)

Base commit `62df97b`. Multi-tenant SaaS POS + accounting for Kuwaiti salons. This model drove the audit's priorities.

## Trust boundaries & data flows

1. **Anonymous internet → platform host (`kuw1.com`)**: public site, leads, customer-app OTP, pay-result, officer KYC links, webhooks.
2. **Anonymous/customer → company subdomain (`<slug>.kuw1.com`)**: PWA/dashboard; tenant resolved from host by `HostMiddleware`.
3. **Authenticated staff → tenant API**: gated by `TenantAPIView` (session + `X-Tenant` membership + per-method permission).
4. **POS tablet/device → offline sync**: device HMAC secret; receipts signed offline, posted on reconnect.
5. **Platform staff → platform console**: `IsPlatformStaff`; time-boxed read-only "support" into a tenant. The platform accountant's time-boxed access may also write the accounts, nothing else.
6. **Backend → external**: KlickPay (payments), Evolution (WhatsApp), Coolify (domains), SMTP.
7. **Backend → PostgreSQL/Redis**: tenant-scoped ORM + composite FKs; cache keys.

## Actors and STRIDE-based threats (with the control that answers each)

| Actor | Primary threats (STRIDE) | Control(s) | Verified? |
|---|---|---|---|
| Anonymous attacker | Spoofing host, Info-disclosure, DoS | `HostMiddleware` rejects unknown hosts; throttles (login/mfa/public/lead/send); signed public tokens | Yes (code + tests) |
| Malicious customer | Elevation via OTP/token, IDOR on bookings | CSPRNG OTP + Argon2 + attempt lock; per-tenant signed token; customer scoped to own records | Yes |
| Malicious cashier | Tampering totals, Repudiation, over-discount | Server-side pricing (`/pos/quote`, checkout); discount-limit permission; audit log; shift binding | Yes (review + tests) |
| Malicious employee | Elevation (self-promotion), cross-branch | RBAC per-endpoint; `branch_for` enforces branch; owner-only role edits | Yes |
| Malicious tenant admin | Cross-tenant read/write | Fail-closed `TenantManager` + composite FKs; `X-Tenant` membership gate | Yes (IDOR + DB tests) |
| Compromised POS device | Forged/replayed receipts, price fraud | HMAC-signed receipts; **server re-prices**; idempotent uuid; seq-reuse block; time window | Yes |
| Compromised mobile device | Stolen token/secret (Info-disclosure) | Per-salon signed token; server-side revocation; **N4**: move to secure storage | Partial (recommendation) |
| Compromised platform admin | Mass tenant compromise | `IsPlatformStaff`; support access read-only + audited; MFA required for owner/finance/accountant roles | Yes (review) |
| Leaked credentials | Account takeover | Argon2, MFA for privileged roles, session rotation on login, 12h session | Yes |
| Compromised dependency | Supply-chain RCE/DoS | SCA (pip-audit/npm audit clean); SBOM; **N5**: add CI gates + Dependabot | Fixed + owner action |
| Cross-tenant attacker | IDOR via id/UUID/header/host | Tenant-scoped querysets; `X-Tenant`/domain checks; composite FKs | Yes (tests) |
| Fraudulent payment/refund | Tampering, Repudiation | Webhook HMAC+timestamp; server status confirm; refund ≤ refundable (see payment/business reports) | Yes (review + tests) |
| Operational misconfig | OTP echo / debug / test accounts live in prod | `OTP_ECHO` forced off in production (settings); `e2e_users` deactivates without `E2E_PASSWORD`; `DEBUG` from env | Yes (code) + owner verify |

## Highest-priority assets
1. Cross-tenant data isolation (customer PII, financials).
2. Financial integrity (invoices, payments, refunds, journals).
3. Payment credentials & webhook authenticity.
4. KYC identity documents.
5. Authentication secrets (passwords, OTP, PIN, device HMAC).

All five were reviewed; isolation, payments, offline integrity, and auth were additionally exercised by executed tests.
