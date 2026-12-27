# Qassa POS — Backup & Disaster Recovery

**Status: built and tried on made-up data** (`BACKUP_RESTORE_TEST_REPORT.md`). Not installed on the live server until the owner approves it;
do not count on it before a restore of a real copy has been recorded in that report. The owner's own page: `RECOVERY_GUIDE_AR.md`.

## What is kept
1. **Database**: everything the companies enter, and the ledger.
2. **Uploaded files** (volume `media`): identity documents, contracts, images. Copied right after the database, so every file a database copy names is with it.
3. **Settings**: the list below. Their values stay with the owner, in a password manager.

Redis is a cache and is not kept. The code is in GitHub.

## How it works
`deploy/backup/` is a Coolify application of its own ("raw compose" on, no domain). It joins the live network to read the database, and mounts the files read-only.

| | |
|---|---|
| Every night | database and files |
| Chosen hours (`BACKUP_HOURS`) | database only |
| Before a deployment | `qassa-backup predeploy`, by hand |
| Once a week, and again each night until it passes | trial restore |

- **Encrypted before it leaves**, with [age](https://age-encryption.org), to public keys only. The secret key is never on the server: without it nobody can open a copy, the owner included. Keep it in two places.
- **Cannot be deleted**: each copy is stored with an object lock in compliance mode, and the server's storage key can write but not delete. `qassa-backup check-lock` tries to delete a copy with that key and fails if it can.
- **Checked each time**: what was written is opened again (with a key that exists only during that run) and compared with what was read; the storage compares a checksum of the upload.
- **Trial restore**: the encrypted copy is restored into an empty database inside the backup container, by an ordinary database user; no network reaches it. Every table's row count and content, triggers, constraints, indexes and functions are compared with the live ones of the same moment, no counter (sequence) may be behind its table, and every file the database names must be in the copy. `check_books` of the live version then runs on it, in a container without a network that can only read. Companies may already have differences in the live books, so it reports only when more companies have them than last time.
- **Alarm**: an outside watcher (for example healthchecks.io) is told of each result, and raises the alarm itself when it hears nothing. It fails when a step fails, a copy is under half the size of the last one, a file is missing or the disk is short of room. Messages carry sizes and table counts only.
- **Never fills the disk**: it stops before starting when less than `BACKUP_KEEP_FREE_GB` would stay free. Nothing is kept on the server afterwards.

## Data that can be lost, and time to recover
| Method | Lost at worst | Notes |
|---|---|---|
| Nightly copy | one day of sales | |
| **Nightly, and the database every working hour** | **one hour of sales** | recommended while the database is small; it only reads |
| Point in time (WAL archiving: pgBackRest, WAL-G) | minutes | needs a change and a restart of the live database, and a failing archive fills its disk. Reconsider when a copy takes over a minute or an hour of sales is too much to re-enter |

Time to recover: the restore itself is short at this size; a new server, DNS and settings are most of it. Target 4 hours, to be measured in the first drill.

## Retention
The lock is set by the script (`LOCK_DAYS`); deletion after it is a lifecycle rule in the storage, set by the owner's account.

| Folder | Locked | Lifecycle rule: remove after | Leaves |
|---|---|---|---|
| `hourly/` | 3 days | 4 days | |
| `daily/` | 8 | 9 | 7 daily |
| `weekly/` (Friday) | 32 | 33 | 4 weekly |
| `monthly/` (the 1st) | 370 | 371 | 12 monthly |
| `predeploy/` | 32 | 33 | |

**For a lawyer or accountant, not decided here:** how long identity documents may be kept (a document deleted from Qassa stays in the monthly copies for up to a year, and the lock means nobody can remove it sooner), and how long the books must be kept in Kuwait. Backups are for recovery; they are not the archive of the books.

## Storage
Needed: S3 with object lock in **compliance** mode, a key without the right to delete, and an account separate from the server and from Cloudflare, which fronts the site. Prices read on 27 December 2026:

| | Price a month | Compliance lock | Key that cannot delete | Separate from the site |
|---|---|---|---|---|
| **Backblaze B2** (recommended) | first 10 GB free, then $6.95 per TB | yes, "cannot be removed by any user" | yes, a separate right | yes |
| Cloudflare R2 | first 10 GB free, then $0.015 per GB ($0.0185 in 2027) | bucket rules, which an account administrator can remove | not found in its documents | no |
| Hetzner Object Storage | €6.49 with 1 TB | object lock exists; modes not checked | by bucket policy only | yes |

Bucket: private, object lock on when it is created, no default retention. Key: this bucket only, `listBuckets, writeFiles, readFileRetentions, writeFileRetentions`; no `deleteFiles`, `readFiles` or `bypassGovernance`. Two-step sign-in, a spending cap and a spending alert on the account.

## Settings to keep (names only)
| Where | Names |
|---|---|
| Coolify, **without it a restore is incomplete** | `DJANGO_SECRET_KEY`: opens the companies' KlickPay credentials and signs customers' sessions and links. With another key the site works, but every company must enter its KlickPay credentials again and customers sign in again |
| Coolify, needed to start | `POSTGRES_PASSWORD`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `QASSA_ENV`, `QASSA_TENANT_BASE_DOMAIN`, `QASSA_PUBLIC_ADMIN_URL`, `PLATFORM_HOST` |
| Coolify, services | `QASSA_RESERVED_SUBDOMAINS`, `KLICKPAY_STAGING_URL`, `KLICKPAY_PRODUCTION_URL`, `COOLIFY_API_URL`, `COOLIFY_API_TOKEN`, `COOLIFY_APP_UUID`, `QASSA_WHATSAPP_ADAPTER`, `QASSA_WHATSAPP_URL`, `QASSA_WHATSAPP_TOKEN`, `QASSA_PLATFORM_WA_INSTANCE`, `QASSA_REVIEW_SALON`, `QASSA_REVIEW_PHONE`, `QASSA_REVIEW_CODE` |
| Coolify, this backup | every `BACKUP_*` name in `deploy/backup/docker-compose.yml` |
| Owner only, never on the server | the age secret key; the storage account and its recovery codes |
| GitHub secrets | `ANDROID_KEYSTORE_*`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`, `APPLE_TEAM_ID`, `ASC_*`. GitHub never shows them again: keep the keystore file and its passwords, or the Android apps may not be updatable |
| Accounts | GitHub, Coolify, server provider, domain registrar, Cloudflare (export the DNS records), Google Play, Apple |

## Installing (each step on the server needs the owner's approval)
1. The owner makes the storage account, bucket, lifecycle rules and key, the age key (`age-keygen`, on their own computer) and the watcher's three checks.
2. A database user that only reads:
   ```sql
   create role qassa_backup login password '…' bypassrls connection limit 3;   -- long and random; guard it like the live password
   grant pg_read_all_data to qassa_backup;
   ```
3. Set the `BACKUP_*` values in Coolify, deploy, then run in the container: `qassa-backup check-lock`, then `qassa-backup trial` at night.
4. Fetch that copy on another computer, open it with the owner's key, restore it, and write the times in the report. Only then may an older backup method be switched off.

After each release set `BACKUP_APP_IMAGE` to the new image; the trial says so when it does not fit.
When a copy really is meant to be much smaller, delete `/work/state.json` in the container.

## Restoring everything (technical)
Never over a live database: restore beside it, compare, then switch.
1. New server with Docker and Coolify. Add the application from GitHub at the version that was live, with the kept settings. Start **only** `db`.
2. With the storage account (not the server's key) download `db.dump.age` and `media.tar.age` of the same folder. If a file looks deleted, show all versions: a deletion only hides it. After a break-in take a version from before it.
3. Database, into the empty `qassa`:
   ```bash
   age -d -i owner.key db.dump.age | docker exec -i DB_CONTAINER pg_restore -U qassa -d qassa --no-owner --no-acl --exit-on-error
   ```
4. Files, into the `media` volume (owned by the application's user):
   ```bash
   age -d -i owner.key media.tar.age | docker run --rm -i --user 0 -v MEDIA_VOLUME:/m --entrypoint sh BACKEND_IMAGE -c 'tar -x -C /m && chown -R app /m'
   ```
5. Start the rest. Check `/api/v1/version`, sign in, open an invoice and a document, run `python manage.py check_books` and compare with the last trial's result.
6. Point DNS at the new server. Tills send their offline sales when they reconnect: do not reset them first.
7. If the server was broken into, change every password and key in the list. For `DJANGO_SECRET_KEY` read the rotation note in `PRODUCTION_OWNER_ACTIONS.md` first.

**One thing deleted by mistake:** restore into a second, empty database, read the rows there, and enter them again through Qassa. Do not copy ledger rows between databases.

## Drill
Every three months: a full restore on another computer with the owner's key, with the time taken written in the report.
