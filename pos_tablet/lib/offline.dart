// Selling without internet. Receipts are signed with the tablet's device secret (HMAC-SHA256 over canonical JSON,
// matching the server's offline.canonical) and kept on the tablet in order; when the connection returns they are sent
// to /pos/offline/sync, which posts each one once (resending is safe). The server checks prices, stock and the shift,
// and anything that differs goes to the manager's review list in the dashboard.
import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:crypto/crypto.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'secure.dart';

typedef J = Map<String, dynamic>;

/// Same bytes as Python json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=False).
String canonical(Object? v) {
  if (v is Map) {
    final keys = v.keys.map((k) => '$k').toList()..sort();
    return '{${keys.map((k) => '${jsonEncode(k)}:${canonical(v[k])}').join(',')}}';
  }
  if (v is List) return '[${v.map(canonical).join(',')}]';
  return jsonEncode(v);
}

String _uuid() {
  final r = Random.secure();
  final b = List<int>.generate(16, (_) => r.nextInt(256));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  final h = b.map((x) => x.toRadixString(16).padLeft(2, '0')).join();
  return '${h.substring(0, 8)}-${h.substring(8, 12)}-${h.substring(12, 16)}-${h.substring(16, 20)}-${h.substring(20)}';
}

/// Kuwait time with its offset, as the server requires an aware timestamp.
String _now() {
  final t = DateTime.now().toUtc().add(const Duration(hours: 3));
  return '${t.toIso8601String().replaceFirst('Z', '')}+03:00';
}

class OfflineStore {
  OfflineStore(this.host);
  final String host;
  String get _dev => 'device:$host';
  String get _secret => 'device-secret:$host';
  String get _q => 'queue:$host';
  String get _failed => 'failed:$host';

  // the queue is read, changed and written back: one at a time, or a sale made while others are being sent would be lost
  static final _busy = <String, Future<void>>{};
  Future<T> _alone<T>(Future<T> Function() f) {
    final r = (_busy[host] ?? Future.value()).then((_) => f());
    _busy[host] = r.then((_) {}, onError: (_) {});
    return r;
  }

  Future<List<J>> _read(String key) async {
    final s = (await SharedPreferences.getInstance()).getString(key);
    return s == null ? [] : (jsonDecode(s) as List).cast<Map>().map((e) => Map<String, dynamic>.from(e)).toList();
  }

  Future<void> _write(String key, List<J> v) async {
    if (!await (await SharedPreferences.getInstance()).setString(key, jsonEncode(v))) throw ApiError(0, 'offline_save_failed');
  }

  /// The device record with its secret merged back in from secure storage. The secret itself is never
  /// kept in SharedPreferences; the metadata (id, branch_id, seq) is. A pre-upgrade record that still
  /// embeds the secret is migrated into secure storage on first read and stripped from the plaintext copy.
  Future<J?> device() async {
    final p = await SharedPreferences.getInstance();
    final s = p.getString(_dev);
    if (s == null) return null;
    final d = jsonDecode(s) as J;
    if (d['secret'] != null) {   // migrate a legacy plaintext secret, once
      await SecretStore.write(_secret, d['secret'] as String);
      d.remove('secret');
      await p.setString(_dev, jsonEncode(d));
    }
    final secret = await SecretStore.read(_secret);
    if (secret == null) return null;   // secret lost (e.g. wiped): treat as unregistered, re-register online
    return {...d, 'secret': secret};
  }

  /// Persists only the non-sensitive device metadata; the secret stays in secure storage.
  Future<void> _saveMeta(J d) async {
    final meta = {...d}..remove('secret');
    (await SharedPreferences.getInstance()).setString(_dev, jsonEncode(meta));
  }

  /// Registers this tablet for the branch once (needs internet and a signed-in seller).
  Future<J?> ensureDevice(Api api, int branchId) async {
    final d = await device();
    if (d != null && d['branch_id'] == branchId) return d;
    final r = await api.post('/pos/devices', {'branch_id': branchId, 'name': 'Tablet'}) as Map;
    await SecretStore.write(_secret, r['secret'] as String);
    final nd = <String, dynamic>{'id': r['id'], 'branch_id': r['branch_id'], 'seq': 0};
    await _saveMeta(nd);
    return {...nd, 'secret': r['secret']};
  }

  Future<List<J>> queue() => _read(_q);

  /// Receipts the server would not take, each with its reason. They stay here, whole, until it does.
  Future<List<J>> failed() => _read(_failed);
  Future<int> failedCount() async => (await failed()).length;

  /// Keeps a sale made without internet; returns its payload (with the ref printed on the receipt). [attempt]: the key of the
  /// request that was already sent for it and got no answer, so the server can tell whether it was sold then.
  Future<J> add(J body, String total, {String? attempt}) => _alone(() async {
        final d = await device();
        if (d == null) throw ApiError(0, 'offline_device_missing');
        final seq = (d['seq'] as int) + 1;
        d['seq'] = seq;
        await _saveMeta(d);   // persist the bumped seq without ever writing the secret to SharedPreferences
        final payload = <String, dynamic>{...body, 'uuid': _uuid(), 'seq': seq, 'created_at': _now(), 'total': total, 'attempt': ?attempt};
        payload.remove('expected_total');
        final sig = Hmac(sha256, utf8.encode(d['secret'] as String)).convert(utf8.encode(canonical(payload))).toString();
        await _write(_q, [...await queue(), {'device_id': d['id'], 'payload': payload, 'signature': sig}]);
        return {...payload, 'ref': 'OFF-${d['id']}-$seq'};
      });

  Future<int>? _sending;

  /// Sends the waiting receipts in order. The server may take only part of what it is sent: the rest goes again before anything newer,
  /// and when it takes nothing we wait for the next round. Returns how many were accepted; throws ApiError(0) while still offline.
  Future<int> sync(Api api) => _sending ??= _sync(api).whenComplete(() => _sending = null);

  Future<int> _sync(Api api) async {
    final q = await queue();
    var done = 0;
    final byDevice = <int, List<J>>{};
    for (final x in q) { byDevice.putIfAbsent(x['device_id'] as int, () => []).add(x); }
    for (final e in byDevice.entries) {
      var left = e.value;
      while (left.isNotEmpty) {
        final chunk = left.sublist(0, min(100, left.length));
        final r = await api.post('/pos/offline/sync', {'device_id': e.key, 'sales': chunk.map((x) => {'payload': x['payload'], 'signature': x['signature']}).toList()}) as Map;
        final results = {for (final x in (r['results'] as List).cast<Map>()) '${x['uuid']}': x['rejected']};
        String id(J x) => '${(x['payload'] as Map?)?['uuid'] ?? x['uuid']}';
        await _alone(() async {
          final bad = [for (final x in chunk) if (results[id(x)] != null) {...x, 'rejected': '${results[id(x)]}'}];
          if (bad.isNotEmpty) {
            final ids = bad.map(id).toSet();
            await _write(_failed, [...(await failed()).where((x) => !ids.contains(id(x))), ...bad]);
          }
          await _write(_q, (await queue()).where((x) => !results.containsKey(id(x))).toList());
          done += chunk.where((x) => results.containsKey(id(x))).length - bad.length;
        });
        final rest = left.where((x) => !results.containsKey(id(x))).toList();
        if (rest.length == left.length) break;
        left = rest;
      }
    }
    return done;
  }

  /// Puts the refused receipts back in line, as they were signed. (An older version kept only their numbers: those cannot be sent.)
  Future<void> retryFailed() => _alone(() async {
        final all = await failed(), whole = all.where((x) => x['payload'] != null).toList();
        if (whole.isEmpty) return;
        await _write(_q, [...await queue(), for (final x in whole) {...x}..remove('rejected')]);
        await _write(_failed, all.where((x) => x['payload'] == null).toList());
      });
}
