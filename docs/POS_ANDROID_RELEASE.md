# Qassa POS (Android tablet) — release signing & build

## Why this matters
Until now the POS release build was signed with Android's **debug key** (shared and
well-known). The release build now uses a **real release keystore** when
`pos_tablet/android/key.properties` is present, and only falls back to the debug key for
`flutter run --release` on a dev machine. APKs handed to salons must be release-signed.

## One-time: create the keystore (keep it safe — losing it blocks future updates)
```bash
keytool -genkey -v -keystore ~/qassa-pos-release.jks -keyalg RSA -keysize 2048 \
        -validity 10000 -alias qassa-pos
```
Then create `pos_tablet/android/key.properties` from `key.properties.example`
(git-ignored — never commit it or the `.jks`):
```
storeFile=/absolute/path/to/qassa-pos-release.jks
storePassword=…
keyAlias=qassa-pos
keyPassword=…
```

## Build the APK
```bash
cd pos_tablet && flutter build apk --release
```

## ⚠️ Migrating existing tablets (important)
Android refuses to update an installed app when the signing key changes. Tablets that
already run the **old debug-signed** POS cannot auto-update to the new release-signed APK:
they must **uninstall the old app and install the new one** once (local data is on the
server/synced; unsynced offline receipts should be pushed first). A brand-new install for a
new client has no such issue.

After cutting a signed release, bump `version:` in `pos_tablet/pubspec.yaml` (e.g. `1.8.1+17`)
so the in-app self-update (`https://kuw1.com/_q/apps/`) detects the new build.

## Check the key before giving an APK to a salon
```bash
scripts/check_android_signature.sh pos_tablet/build/app/outputs/flutter-apk/app-release.apk
```
It must say "signed with the Qassa release key"; the build workflow runs the same check.

## Google Play and the App Store
Use the **Store build** workflow, not this APK: store files have no self-update and exclude phones.
See [docs/store](store/README.md), above all the note on Play App Signing.
