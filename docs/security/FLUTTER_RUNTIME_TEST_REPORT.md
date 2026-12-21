# Qassa POS — Flutter Runtime Test Report (Phase 6)

**Status: PARTIAL.** No Flutter/Dart SDK is available in the audit environment, so `flutter doctor/pub
get/analyze/test/build` could not run here. The secure-storage and offline code was reviewed statically;
runtime acceptance is **BLOCKED** and must run on a device/emulator or in CI (`ci.yml` → `mobile` job,
which runs `flutter analyze` + `flutter test`).

## Static verification (executed by reading the code)
- **Customer app** (`mobile/lib/secure.dart`, `main.dart`): login token read/written/deleted via
  `flutter_secure_storage` (Keychain / Keystore-backed `EncryptedSharedPreferences`), with a one-time
  migration that moves any legacy `SharedPreferences` token into secure storage and removes the plaintext
  copy. Logout deletes the token.
- **POS tablet** (`pos_tablet/lib/secure.dart`, `offline.dart`): the device HMAC secret lives in secure
  storage; the non-sensitive device metadata (id/branch/seq) and the **offline sale queue** stay in
  `SharedPreferences`, so queued offline sales are preserved across the migration and upgrades. The secret
  is injected back only in memory when signing; it is never re-written to `SharedPreferences` (the
  `_saveMeta` path strips it). The device secret persists across staff logout (it identifies the device,
  not the user) and is revoked server-side (`PosDevice.is_active=False` → device auth returns 401).
- `pubspec.yaml` (both apps) declares `flutter_secure_storage: ^9.2.4`.

## BLOCKED — executable device/emulator test plan
Run for `mobile/` and `pos_tablet/`:
```
flutter doctor
flutter pub get
flutter analyze
flutter test
flutter build apk --release        # Android
flutter build ios --no-codesign    # where a macOS/Xcode env is available
```
Then on a device/emulator verify:
- **Secure storage:** token/refresh/device-secret are stored in Keychain/Keystore (not readable in a plain
  prefs dump); nothing sensitive appears in `flutter logs`.
- **Migration:** install the pre-change build, sign in / register a device, upgrade to this build → still
  signed in / device still registered, and the plaintext prefs entry is gone.
- **Logout / account switch / tenant switch:** customer token cleared; a new login gets a fresh token.
- **Device rotation & revocation:** revoke the device server-side → tablet PIN sign-in returns 401; re-register works.
- **Upgrade / restart / reinstall:** restart keeps credentials; reinstall clears them (OS wipes app storage).
- **Android backup:** confirm the secure-storage entry is not present in a cleartext `adb backup`
  (Keystore-encrypted); set `dataExtractionRules`/`fullBackupContent` to exclude it as defence in depth.

## Offline POS runtime plan (device)
Sell offline → restart device before sync → reconnect → sync → retry → confirm **no duplicate** invoices,
payments or stock movements; migrate credentials while unsynced sales exist → sales still sync; expired/
revoked device → sync rejected; app crash mid-queue → queue recovers on relaunch.

Record real results here before flipping Phase 6 to PASS. Never claim device verification without running it.
