# Qassa POS — Attack Surface Inventory

Base commit `62df97b`. Entry points enumerated from `backend/qassa/urls.py` (171 routes), middleware, workers, and deployment.

## Network entry points
- **Platform host** `kuw1.com` (+ `www`): public site, pricing, leads.
- **Company subdomains** `<slug>.kuw1.com`: PWA, dashboard, customer app; tenant bound by `HostMiddleware` → `TenantDomain`.
- **nginx (`web` service)** fronts the SPA and proxies `/api` to gunicorn; TLS terminated at Coolify/Traefik (`DJANGO_BEHIND_TLS_PROXY=1`, `TRUSTED_PROXY_COUNT=2`).

## API surface classes (representative)
- **Public / unauthenticated:** `version`, `public/salon(s)`, `public/manifest`, `public/leads`, `public/site`, `public/services/<id>/image`, `public/pay/<ref>`, `public/kyc/<token>`, `public/feedback/<token>`, `app/otp/request|verify`, `app/register`, `pos/devices/staff`, `auth/pin/login`, `klickpay/webhook/<token>`. Throttled via scoped rates.
- **Customer-authenticated (`Authorization: Customer <token>`):** `app/me`, `app/bookings*`, `app/catalog`, `app/slots`.
- **Device-authenticated (`X-Device: id.secret`):** `pos/devices/staff`, offline sync paths.
- **Staff tenant-authenticated (session + `X-Tenant`):** the bulk — catalog, customers, staff, booking, POS, invoices, inventory, loyalty, accounting, reports, exports, users/roles, whatsapp, payments.
- **Platform-staff (`IsPlatformStaff`):** `platform/*`, `platform/payments/*`.
- **Admin:** Django admin mounted **only** in development/test (guarded in `urls.py`).
- **Docs:** `api/schema/`, `api/docs/` (Redoc) — consider restricting in production (see hardening checklist).

## Authentication mechanisms
Password (+MFA TOTP/WhatsApp), customer OTP (WhatsApp), cashier PIN (device-bound), device HMAC, platform-staff flag, Django-signed links (invites, reset, officer KYC, pay-result, feedback).

## Background / async
- **Celery worker + beat** (`celery -A qassa worker -B`): WhatsApp reminders/win-back/rebook, installment reminders, KlickPay confirm, loyalty tasks, outbox processing, Coolify domain sync. All wrap work in explicit `tenant_context(...)`; `TenantContextResetMiddleware` and the context-manager guarantee cleanup.
- **Management commands:** `migrate`, `add_subdomains`, `seed_dev` (guarded by `SEED_PASSWORD`), `e2e_users` (deactivates without `E2E_PASSWORD`).

## File upload / download
- **Service images** (`catalog`): re-encoded to JPEG (strips most metadata/polyglots), 8 MB cap, pixel cap (N3).
- **KYC documents / signed contract** (`payments`): magic-byte validated (N1), stored in private `MEDIA_ROOT` (`/data/media` volume), served via `secure_file_response` (N2/F5).
- **CSV import/export** (`core/api_import.py`, `reports`): audited; export scoped by tenant (verified by test).

## External integrations (outbound trust)
KlickPay (`payments/services/klickpay.py`, `links.py`), Evolution WhatsApp (`notifications/whatsapp.py`), Coolify (`platform/services/coolify.py`), SMTP. Each reads credentials from env only; none hard-coded (git-history secret scan clean).

## Data stores
- **PostgreSQL**: tenant-scoped models + composite FKs; `ATOMIC_REQUESTS=False` (explicit transactions in services).
- **Redis**: cache, throttle counters, Celery broker, locks. (See hardening checklist for key-namespace and auth notes.)

## Client bundles
- **React SPA** (`frontend`): session-cookie auth (HttpOnly) — no tokens in localStorage for staff.
- **Flutter customer app** (`mobile`) and **POS tablet** (`pos_tablet`): see `FLUTTER_SECURITY_AUDIT.md` (N4).
