# Qassa POS — Flutter Mobile Security Audit (OWASP MASVS-aligned)

**Scope:** `mobile/` (customer app) and `pos_tablet/` (POS tablet). **Static review only** — no Flutter/Dart SDK in this environment, so `flutter analyze`, builds, and instrumented tests were **not executed** (recorded as Not Tested). The existing GitHub Actions already build/analyze these; run `dart pub audit` there.

## Findings

### N4 — Sensitive data in SharedPreferences (not secure storage) — Low/Medium, CWE-922
- **Customer app** (`mobile/lib/main.dart`): the per-salon login token is stored via `shared_preferences` (`_tokenKey()` → `prefs.setString`). It is a Django-signed, per-salon token valid 30 days.
- **POS tablet** (`pos_tablet/lib/state.dart`, `offline.dart`): the device identity `"<id>.<secret>"` (HMAC key for offline receipts) and the offline receipt queue live in app storage.
- **Risk:** On a non-rooted device this storage is app-private, but it is not hardware-backed/encrypted. On a rooted/compromised or backed-up device, the token or device secret could be read. Server-side controls limit blast radius (token is per-salon & revocable; device secret only produces receipts the server re-prices, and the device can be revoked), but the device secret is the more valuable item.
- **Recommendation:** use `flutter_secure_storage` (Android Keystore / iOS Keychain) for the customer token and especially the tablet device secret & queue. Add device-secret rotation + remote revocation UX.

### MASVS checklist (static observations)
| Area | Observation |
|---|---|
| Network (MASVS-NETWORK) | `http`/TLS to the API; `usesCleartextTraffic` not set → cleartext blocked by default (Android 9+). Certificate pinning absent — acceptable with TLS; only add with a safe rotation plan. |
| Storage (MASVS-STORAGE) | N4 above. No secrets hardcoded in reviewed Dart. |
| Platform (MASVS-PLATFORM) | `android:exported="true"` seen on the launcher activity (expected for MAIN/LAUNCHER). Verify no *other* component is needlessly exported; review deep-link/intent filters. |
| Crypto (MASVS-CRYPTO) | Offline receipts use HMAC-SHA256 with a CSPRNG device secret (`Random.secure()`), canonical JSON — sound. |
| Auth (MASVS-AUTH) | Login via server OTP / MFA; token per salon. |
| Code (MASVS-CODE) | `dart pub audit` not run here — enable in CI. |
| Resilience (MASVS-RESILIENCE) | No root/jailbreak detection or obfuscation; do **not** treat these as substitutes for server-side security. Optional only. |

## Owner actions
1. Move customer token + tablet device secret/queue to secure storage.
2. Enable `dart pub audit` and `flutter analyze` as CI gates (jobs already exist).
3. Confirm `android:allowBackup` excludes the secret store; set backup rules to exclude credentials.
4. Add screenshot protection (`FLAG_SECURE`) on screens showing identity/payment info (optional).

## Not tested (environment)
`flutter analyze`, release/debug build diff, instrumented storage inspection, TLS/pinning behaviour, deep-link handling. Requires a machine with the Flutter SDK (e.g. the owner's machine or CI).
