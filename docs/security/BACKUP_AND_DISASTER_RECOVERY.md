# KUW1 — Backup & Disaster Recovery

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
- **Cannot be deleted from the server**: the bucket's lock rules refuse to delete or overwrite a copy for the days below, and the server's storage key works on objects only, not on the rules. After every copy the script stores a small object beside it (`lock-check`) and tries to overwrite and delete it; if either works the alarm goes off, so a rule that someone removes is noticed at the next copy. `qassa-backup check-lock` does this for every folder. It cannot see for how many days a rule holds: read that in the account.
- **Checked each time**: what was written is opened again (with a key that exists only during that run) and compared with what was read; the storage compares a checksum of the upload.
- **Trial restore**: the encrypted copy is restored into an empty database inside the backup container, by an ordinary database user; no network reaches it. Every table's row count and content, triggers, constraints, indexes and functions are compared with the live ones of the same moment, no counter (sequence) may be behind its table, and every file the database names must be in the copy. `check_books` of the live version then runs on it, in a container without a network that can only read. Companies may already have differences in the live books, so it reports only when more companies have them than last time.
- **Alarm**: an outside watcher (for example healthchecks.io) is told of each result, and raises the alarm itself when it hears nothing. It fails when a step fails, a lock is gone, a copy is under half the size of the last one, a file is missing or the disk is short of room. Messages carry sizes and table counts only.
- **Never fills the disk**: it stops before starting when less than `BACKUP_KEEP_FREE_GB` would stay free. Nothing is kept on the server afterwards.

## Data that can be lost, and time to recover
| Method | Lost at worst | Notes |
|---|---|---|
| Nightly copy | one day of sales | |
| **Nightly, and the database every working hour** | **one hour of sales** | recommended while the database is small; it only reads |
| Point in time (WAL archiving: pgBackRest, WAL-G) | minutes | needs a change and a restart of the live database, and a failing archive fills its disk. Reconsider when a copy takes over a minute or an hour of sales is too much to re-enter |

Time to recover: the restore itself is short at this size; a new server, DNS and settings are most of it. Target 4 hours, to be measured in the first drill.

## Retention
Both are rules of the bucket, one per folder, set by the owner's account. `LOCK_DAYS` in the script repeats the lock days for its messages; change both together. Without a lock rule for each folder nothing protects the copies.

| Folder (prefix) | Lock rule | Lifecycle rule: remove after | Leaves |
|---|---|---|---|
| `hourly/` | 3 days | 4 days | |
| `daily/` | 8 | 9 | 7 daily |
| `weekly/` (Friday) | 32 | 33 | 4 weekly |
| `monthly/` (the 1st) | 370 | 371 | 12 monthly |
| `predeploy/` | 32 | 33 | |

**For a lawyer or accountant, not decided here:** how long identity documents may be kept (a document deleted from Qassa stays in the monthly copies for up to a year, and removing it sooner means lifting the lock), and how long the books must be kept in Kuwait. Backups are for recovery; they are not the archive of the books.

## Storage
Cloudflare R2, chosen by the owner on 30 December 2026. The first 10 GB a month are free, then $0.015 per GB ($0.0185 in 2027); downloads are free (prices read on 27 December 2026).

- **Bucket**: private, no public address, for these copies only.
- **Lock and lifecycle rules**: the table above, by prefix. A lock wins over a lifecycle rule.
- **Key for the server**: *Object Read & Write*, this bucket only. Cloudflare has no key that writes and cannot delete, so the lock rules are what protects a copy, and once its lock ends the server's key can delete it. The key can also read, which gives only encrypted files. Never give the server an *Admin* key: it can remove the rules.
- **What this does not protect against**: whoever controls the Cloudflare account can remove the rules and then the copies, and the same account fronts the site. So: two-step sign-in, recovery codes kept off the server, no Cloudflare admin token on the server, and few people in the account. An account of its own for the copies closes this gap; so would a second copy with another company.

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
1. The owner turns on two-step sign-in, then makes the bucket, its lock and lifecycle rules and the key, the age key (`age-keygen`, on their own computer) and the watcher's three checks.
2. A database user that only reads:
   ```sql
   create role qassa_backup login password '…' bypassrls connection limit 3;   -- long and random; guard it like the live password
   grant pg_read_all_data to qassa_backup;
   ```
3. Set the `BACKUP_*` values in Coolify (`BACKUP_S3_ENDPOINT` is the account's S3 address, `BACKUP_S3_REGION` stays `auto`), deploy, then run in the container: `qassa-backup check-lock`, then `qassa-backup trial` at night.
4. Fetch that copy on another computer, open it with the owner's key, restore it, and write the times in the report. Only then may an older backup method be switched off.

After each release set `BACKUP_APP_IMAGE` to the new image; the trial says so when it does not fit.
When a copy really is meant to be much smaller, delete `/work/state.json` in the container.

## Restoring everything (technical)
Never over a live database: restore beside it, compare, then switch.
1. New server with Docker and Coolify. Add the application from GitHub at the version that was live, with the kept settings. Start **only** `db`.
2. With the storage account (not the server's key) download `db.dump.age` and `media.tar.age` of the same folder. After a break-in take a copy from before it. R2 keeps no older versions: a copy is there or it is not.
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
