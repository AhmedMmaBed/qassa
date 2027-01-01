# Qassa POS — Backup & Restore Test Report (Phase 10)

**Status: PASS (mechanical restore verified).** A real `pg_dump` → `pg_restore` cycle was executed in the
isolated audit environment against PostgreSQL 16 with synthetic data. Encryption, offsite storage and
scheduling are owner infrastructure steps (see §Owner).

## Procedure (executed)
1. Created an independent source DB `qassa_dr_src`; applied all migrations (**113 applied**, exit 0).
2. Seeded synthetic data via the real onboarding service: **2 tenants, 2 branches, 2 owner users**
   (one kids salon, one men salon) — no production data.
3. `pg_dump -Fc qassa_dr_src` → dump produced, **size 511 KB**, **0.11 s**, exit 0.
4. Created a **completely independent** DB `qassa_dr_dst`; `pg_restore` into it → **0.58 s**, exit 0.
5. Verified integrity and migration state; dropped both DR databases and the dump afterwards.

## Results
| Table | Source | Restored | Match |
|---|---|---|---|
| tenancy_tenant | 2 | 2 | ✅ |
| tenancy_branch | 2 | 2 | ✅ |
| tenancy_membership | 2 | 2 | ✅ |
| identity_user | 2 | 2 | ✅ |
| catalog_service | 0 | 0 | ✅ |
| django_migrations | 113 | 113 | ✅ |

- **Tenant isolation after restore:** `tenant ⋈ branch` join returns each salon bound to its own branch
  (`DR Kids→B1`, `DR Men→B1`) — the composite-FK relationships survive the restore.
- **Migration consistency on the restored DB:** `manage.py migrate --check` → **exit 0** (fully applied,
  no drift). The restored database is immediately usable by the application.

## Measured figures (single small synthetic DB)
- Dump: 0.11 s / 511 KB. Restore: 0.58 s. These scale with data size; re-measure on a production-sized copy.

## RPO / RTO (recommended; tune to business)
- **RPO ≤ 24 h** with daily automated logical backups; tighten to ≤ 1 h with WAL archiving / PITR if required.
- **RTO ≤ 4 h** for a full restore + smoke test; the mechanical restore itself is minutes for a DB of this scale.

## New backup, 28 December 2026 (made-up data, development container, not the server)
`deploy/backup/` run as its own compose file against a database with Qassa's full schema and the seeded companies, and an imitation of the storage (moto):

| Tried | Result |
|---|---|
| Copy, encrypt, upload, restore, compare | 179 tables with triggers, constraints, indexes and functions the same; 20 s in all |
| `check_books` on the restored copy | ran, 6 companies agree. The seed has no sales, so this shows that it runs, not that it finds a fault |
| One value changed, a constraint or a trigger removed in a restored copy | each noticed |
| Container that runs `check_books` | no network; it can read the copy and cannot write, run programs or sign in as another user |
| The copy, from the live network, during a trial | not reachable |
| Writing to the live database with the backup's connection | refused |
| `deploy/tests/run_backup.sh` (in CI) | restore with the owner's key alone; another key opens nothing; a stored copy cannot be overwritten or deleted, and a lock rule that is missing or was removed raises the alarm; a missing file, an unreadable folder, a full disk, refusing storage, a wrong password and a shrunken copy each raise the alarm |

False alarms found and removed: PostgreSQL prints a restored constraint with its casts in another place (casts and brackets are left out of the
comparison), and counters move while people sell (they are checked against their own table instead).

**30 December 2026, storage changed to Cloudflare R2:** `run_backup.sh` passes against `deploy/tests/r2_stand_in.py`, an imitation written from R2's documents (moto has no such lock rules). It proves the script, not R2.

**Not tried yet:** the real storage and its lock, the outside watcher, real data, the live server, and a full recovery on a new server.

## Owner actions (not executable here)
The steps are now in `BACKUP_AND_DISASTER_RECOVERY.md`, "Installing". The older list:
- Encrypt dumps at rest (e.g. `gpg`/age) with a key held outside the app host; restrict access.
- Store offsite (object storage in another region); set retention (e.g. 7 daily, 4 weekly, 12 monthly).
- Schedule via Coolify/cron; **alert on backup failure** and on dumps smaller than a sane floor
  (detects truncated/interrupted backups — test by restoring a deliberately truncated dump: `pg_restore`
  must error, not silently produce a partial DB).
- Back up the **media volume** (KYC documents) alongside the DB and test restoring file references.
- Re-run this procedure on a production-sized snapshot to get real RPO/RTO numbers.

**Do not** mark DR "verified" in production until a restore of a real production-sized encrypted backup
into an independent environment has succeeded.
