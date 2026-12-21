import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Sensitive credentials (the customer login token) live in platform secure storage — Keychain on iOS,
/// Keystore-backed EncryptedSharedPreferences on Android — never in plain SharedPreferences, and never
/// written to logs. Because the value is encrypted with a Keystore/Keychain key that device backups do
/// not carry, a restored backup cannot yield the token (N4).
///
/// Migration: a token left in plain SharedPreferences by an older build is moved into secure storage the
/// first time it is read, and the plaintext copy removed — so upgrading never silently signs the user out.
class SecretStore {
  SecretStore(this.prefs);
  final SharedPreferences prefs;
  // v11 encrypts Android storage by default (Keystore-backed); only the iOS accessibility is set explicitly.
  final FlutterSecureStorage _s = const FlutterSecureStorage(
    iOptions: IOSOptions(accessibility: KeychainAccessibility.first_unlock_this_device),
  );

  Future<String?> read(String key) async {
    try {
      final v = await _s.read(key: key);
      if (v != null) return v;
      final legacy = prefs.getString(key);
      if (legacy != null) {
        await _s.write(key: key, value: legacy);
        await prefs.remove(key);
        return legacy;
      }
      return null;
    } catch (_) {
      // Secure storage has no platform implementation (e.g. widget tests) or is unavailable on this
      // device: fall back to the legacy prefs token rather than crash at boot. No new exposure — that
      // token was already in SharedPreferences; writes below never fall back to plaintext.
      return prefs.getString(key);
    }
  }

  Future<void> write(String key, String value) async {
    try {
      await _s.write(key: key, value: value);
    } catch (_) {
      // Secure storage unavailable (widget tests / unsupported platform): do not persist the token in
      // plaintext as a fallback. The session still works in-memory for this run.
    }
    await prefs.remove(key); // make sure no plaintext copy lingers from an older build
  }

  Future<void> delete(String key) async {
    try {
      await _s.delete(key: key);
    } catch (_) {
      // ignore: nothing to clear if secure storage is unavailable
    }
    await prefs.remove(key);
  }
}
