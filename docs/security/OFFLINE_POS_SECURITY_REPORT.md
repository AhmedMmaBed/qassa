# Qassa POS — Offline POS Security Report

Evidence: `backend/apps/pos/services/offline.py`, `pos_tablet/lib/offline.dart`, `tests/test_offline.py` (executed, passing). **Verdict: PASS** for integrity; one storage recommendation (N4).

## Device identity & receipt authenticity
- Device registered with a 256-bit secret (`secrets.token_hex(32)`), returned once.
- Each offline receipt is HMAC-SHA256 over **canonical JSON** (`sort_keys`, tight separators) using the device secret; verified server-side with `hmac.compare_digest` (constant-time). A tampered payload fails (`offline_signature_invalid`).

## Server authority (anti-fraud)
- On sync, the server **re-runs `checkout` and re-prices** from its own data; the client total is only an expectation that must match (`inv.total == expected`) or the receipt is reworked/flagged. A compromised device cannot invent prices; promotions no longer valid become reviewed discounts, not silent losses.

## Replay / duplication / ordering
- **Idempotent on `uuid`**: re-sending a receipt returns the existing one.
- **Seq reuse blocked** per device (`offline_seq_reused`).
- **Device row `select_for_update`** serialises concurrent syncs of the same receipt; invoice + receipt row are one atomic transaction (never an invoice without its receipt).
- **Time window**: rejects client timestamps >5 min in the future or older than `MAX_AGE` (`offline_time_invalid`), bounding clock manipulation and stale backups.

## Retry safety (no double charge)
- Lost-response retries converge via uuid idempotency to a single invoice/stock movement. `tests/test_offline.py` includes real sync/retry scenarios.

## Recommendations
- **N4 (storage):** the tablet keeps `id.secret` and the offline queue in app storage; move the device secret (and queued receipts) to `flutter_secure_storage` (Android Keystore). See `FLUTTER_SECURITY_AUDIT.md`.
- **Device lifecycle:** add explicit UX for device-secret rotation and remote revocation (server already supports `is_active=False` → `_device` returns None, blocking the tablet). Define a max offline-duration policy and surface "revoked employee / expired subscription while offline" handling in the sync review screen.

## Not tested here
- Instrumented tablet behaviour (no Flutter SDK). Server-side offline logic fully exercised by backend tests.
