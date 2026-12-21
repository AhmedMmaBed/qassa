# Qassa POS — Tenant Isolation Report (release-blocking area)

**Verdict: PASS.** Isolation is enforced in depth and verified by executed tests.

## Mechanisms (evidence)

1. **Fail-closed scoped manager** — `backend/apps/tenancy/scoping.py`
   - `TenantManager.get_queryset()` raises `TenantContextMissing` when no tenant context is set, else filters `tenant_id=current`. A forgotten context cannot silently return all tenants.
   - `TenantScopedModel.save()` refuses to persist a row whose `tenant_id` differs from the active context.
   - `objects` is scoped; `unscoped` is the explicit, greppable escape hatch.

2. **Database-level composite foreign keys** — `backend/apps/core/db.py::composite_tenant_fk`
   - `FOREIGN KEY (tenant_id, <col>) REFERENCES ref (tenant_id, id)` makes a cross-tenant reference impossible even if ORM guards are bypassed. Verified: `test_tenancy_isolation.py::test_database_blocks_cross_tenant_reference` forces a raw cross-tenant `JournalLine` and PostgreSQL raises `IntegrityError`.

3. **Request gate** — `backend/apps/tenancy/api/base.py::TenantAPIView`
   - Tenant chosen via `X-Tenant` header, honoured **only** with an active `Membership`; **never read from the body**. PIN sessions pinned to salon+branch; company-subdomain requests can't act on another tenant; platform "support" membership is read-only and write-blocked before view code runs.

4. **Context hygiene** — `TenantContextResetMiddleware` + `tenant_context()` clear context before and after each request/task, preventing leakage between requests on a reused worker thread.

5. **Cache/Redis** — host→tenant cache keyed by host (`tenant-host:<host>`); throttle counters keyed per scope/IP. OTP/PIN counters are keyed per phone/membership/device. No shared cross-tenant key observed.

## Tests executed (this engagement + pre-existing)

Pre-existing (`tests/test_tenancy_isolation.py`): scoped-manager fail-closed; scoped filtering; cross-tenant save refused; DB composite-FK rejection (2 cases); API 403 without membership; API 404 for another tenant's object; `X-Tenant` required; branch-scoped visibility; suspended/read-only enforcement.

Added (`tests/test_security_cross_tenant_idor.py`):
- With two synthetic tenants, tenant A's **owner** cannot read tenant B's objects by id across customers, services, products, coupons, branches (403/404/405 — never a 2xx with B's data).
- Cross-tenant **writes** (PATCH/DELETE) against B's ids never return 2xx.
- **Export** endpoint for tenant A never contains tenant B's customer data.

All pass against the local PostgreSQL stack.

## F6 — platform-host image/device endpoints
On the shared platform host, `PublicServiceImageView` serves public marketing images by global id (the multi-salon store app needs this), and `_device` relies on the HMAC device secret rather than the host. Risk is Low/Informational. Hardened with `nosniff` + `noindex`; cross-salon access to **marketing images** is accepted by design and documented here. No sensitive (PII/financial/KYC) endpoint shares this behaviour.

## Residual
- RLS (PostgreSQL Row-Level Security) was **assessed, not implemented**: the composite-FK + fail-closed-manager design already provides strong isolation, and RLS would interact with the `unscoped` platform/worker paths and connection reuse. Recommended as a *future* additional layer, introduced behind testing — not a release blocker.
