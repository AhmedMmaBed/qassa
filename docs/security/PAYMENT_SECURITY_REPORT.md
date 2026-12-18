# Qassa POS — Payment Security Report (KlickPay / D-017)

**Verdict: PASS** for the implemented scope. Evidence in `backend/apps/payments/` and `tests/test_klickpay.py` (executed, passing).

## Webhook authenticity — `payments/api/views.py::klickpay_webhook`
- `@csrf_exempt` + `@require_POST` (correct: machine-to-machine, not a browser form).
- Per-salon webhook secret; signature = **HMAC-SHA256 over the raw body**, with an `X-KlickPay-Timestamp`. Verified in `links.verify(...)`.
- Constant-time comparison for secrets/signatures (`hmac.compare_digest`).
- Account resolved by `webhook_token` (unguessable, per-tenant), then work runs under `tenant_context(acc.tenant_id)`.
- Unknown token → 404; bad signature → 401; malformed body → 400. Fast ack; heavy work to the outbox (retry-safe).

## No trust in client/redirect — `PublicPayResultView`
- The redirect page only **displays** state and triggers a **server-side** re-check via the outbox (`klickpay.confirm`); payment success is never inferred from the browser redirect.

## Secrets handling
- `client_secret` and `webhook_secret` stored **encrypted** (`apps/core/secrets.py::encrypt/decrypt`, Fernet/cryptography). API responses expose `has_secret`/`has_webhook_secret` booleans; the webhook secret is shown **once** on rotation and never again (verified by `test_documents_review_and_activation`). Credentials never reach the customer, the frontend bundle, or logs.

## Authorization
- Platform-only endpoints (`PlatformAccounts*`, KYC review/file, report, contract, send-officer) are `IsPlatformStaff`; a salon owner is 403 (verified).
- Activation requires both credentials and a webhook secret (`gateway_incomplete` otherwise — verified).

## Refund / reconciliation
- Online refunds and settlement reports are tenant-scoped and permission-gated; see `BUSINESS_LOGIC_SECURITY_REPORT.md` for refund-amount and concurrency properties.

## Idempotency / ordering / retries
- Webhook processing is idempotent via the outbox/dedupe key (`op:<id>:check:<window>`); out-of-order and retried events converge on a server-confirmed status.

## Not tested / notes
- **Live KlickPay calls** were not made (prohibited + no production credentials). Logic verified with a mock gateway in tests.
- **PCI DSS:** Qassa integrates a hosted gateway (redirect/links) and stores no PAN; this keeps PCI scope minimal (likely SAQ-A class), but **no formal PCI assessment is claimed** — confirm scope with KlickPay and a QSA before go-live.
- Production KlickPay URL is intentionally blank until KlickPay confirms it in writing (`KLICKPAY_PRODUCTION_URL`).
