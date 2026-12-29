import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// The tablet's device HMAC secret — the key that signs offline receipts — lives in platform secure
/// storage (Keystore-backed EncryptedSharedPreferences on Android, Keychain on iOS), never in plain
/// SharedPreferences and never in logs. Device backups do not carry the Keystore/Keychain key, so a
/// restored backup cannot recover the secret (N4). The non-sensitive device metadata (id, branch, seq)
/// and the offline sale queue stay in SharedPreferences, so existing offline receipts are preserved.
///
/// Migration: a secret embedded in the old plaintext device record is moved into secure storage the
/// first time the record is read, and stripped from the SharedPreferences copy.
class SecretStore {
  // v11 encrypts Android storage by default (Keystore-backed); only the iOS accessibility is set explicitly.
  static const FlutterSecureStorage _s = FlutterSecureStorage(
    iOptions: IOSOptions(accessibility: KeychainAccessibility.first_unlock_this_device),
  );

  /// Returns null when the value is missing OR unreadable. After an Android backup restore the encrypted
  /// entry comes back but its Keystore key does not, so decryption throws; we drop the undecryptable entry
  /// and report "no secret" — the caller then treats the tablet as unregistered and re-registers online.
  /// Never falls back to plaintext.
  static Future<String?> read(String key) async {
    try {
      return await _s.read(key: key);
    } catch (_) {
      try {
        await _s.delete(key: key);
      } catch (_) {}
      return null;
    }
  }

  /// For what must not be lost: an entry that cannot be read now throws, and stays where it is.
  static Future<String?> readOrThrow(String key) => _s.read(key: key);

  static Future<void> write(String key, String value) => _s.write(key: key, value: value);

  static Future<void> delete(String key) async {
    await _s.delete(key: key);
    (await SharedPreferences.getInstance()).remove(key);
  }
}
