# Qassa POS — Backup & Disaster Recovery

**Status: NOT VERIFIED from this environment** (no production/Coolify access, no backup artifact). This is a plan + checklist; do not treat backups as recoverable until a restore is tested.

## What must be backed up
1. **PostgreSQL** (all tenant data, financials) — the critical asset.
2. **Object/media storage** (`/data/media` volume) — KYC documents, signed contracts, service images.
3. **Configuration** — Coolify env vars (secrets held separately in a secrets manager), compose, DNS/Cloudflare config.

## Recommended policy
- **Postgres:** nightly logical dump **and** continuous WAL archiving for point-in-time recovery (PITR). Encrypt at rest; store offsite (separate provider/region). Restrict backup credentials (write-only to the bucket where possible).
- **Media:** versioned, encrypted object-storage replication; lifecycle retention aligned with KYC retention policy.
- **Retention:** e.g. 7 daily, 4 weekly, 12 monthly (tune to legal/VAT requirements in Kuwait).
- **RPO/RTO (suggested):** RPO ≤ 24h (≤ 15 min with WAL/PITR), RTO ≤ 4h. Confirm with the business.

## Restore test (run in an isolated environment with non-production data)
1. Provision a clean stack; restore the latest dump + replay WAL.
2. Run migrations check: `python manage.py makemigrations --check` → no drift.
3. Validate:
   - **Tenant isolation intact** — run `tests/test_tenancy_isolation.py` + `test_security_cross_tenant_idor.py` against restored data.
   - **Financial integrity** — trial balance balances; frozen report SHA-256 fingerprints still match.
   - **File references** resolve (KYC/contract/media present).
   - **Config completeness** — app boots, `/api/v1/version` responds.
4. Record restore duration vs RTO; sign off.

## Owner actions
- ☐ Configure the above in Coolify / provider.
- ☐ Perform and document a restore test (quarterly thereafter).
- ☐ Store secrets for backups outside the backup itself.
