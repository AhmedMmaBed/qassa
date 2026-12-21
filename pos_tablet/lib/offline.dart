// Selling without internet. Receipts are signed with the tablet's device secret (HMAC-SHA256 over canonical JSON,
// matching the server's offline.canonical) and kept on the tablet in order; when the connection returns they are sent
// to /pos/offline/sync, which posts each one once (resending is safe). The server checks prices, stock and the shift,
// and anything that differs goes to the manager's review list in the dashboard.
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

  Future<List<J>> queue() async {
    final s = (await SharedPreferences.getInstance()).getString(_q);
    return s == null ? [] : (jsonDecode(s) as List).cast<Map>().map((e) => Map<String, dynamic>.from(e)).toList();
  }

  Future<int> failedCount() async {
    final s = (await SharedPreferences.getInstance()).getString(_failed);
    return s == null ? 0 : (jsonDecode(s) as List).length;
  }

  /// Keeps a sale made without internet; returns its payload (with the ref printed on the receipt).
  Future<J> add(J body, String total) async {
    final p = await SharedPreferences.getInstance();
    final d = await device();
    if (d == null) throw ApiError(0, 'offline_device_missing');
    final seq = (d['seq'] as int) + 1;
    d['seq'] = seq;
    await _saveMeta(d);   // persist the bumped seq without ever writing the secret to SharedPreferences
    final payload = <String, dynamic>{...body, 'uuid': _uuid(), 'seq': seq, 'created_at': _now(), 'total': total};
    payload.remove('expected_total');
    final sig = Hmac(sha256, utf8.encode(d['secret'] as String)).convert(utf8.encode(canonical(payload))).toString();
    final q = await queue();
    q.add({'device_id': d['id'], 'payload': payload, 'signature': sig});
    await p.setString(_q, jsonEncode(q));
    return {...payload, 'ref': 'OFF-${d['id']}-$seq'};
  }

  /// Sends the waiting receipts. Returns how many were accepted; throws ApiError(0) while still offline.
  Future<int> sync(Api api) async {
    final q = await queue();
    if (q.isEmpty) return 0;
    final p = await SharedPreferences.getInstance();
    var done = 0;
    final byDevice = <int, List<J>>{};
    for (final x in q) { byDevice.putIfAbsent(x['device_id'] as int, () => []).add(x); }
    for (final e in byDevice.entries) {
      for (var i = 0; i < e.value.length; i += 100) {
        final chunk = e.value.sublist(i, min(i + 100, e.value.length));
        final r = await api.post('/pos/offline/sync', {'device_id': e.key, 'sales': chunk.map((x) => {'payload': x['payload'], 'signature': x['signature']}).toList()}) as Map;
        final results = (r['results'] as List).cast<Map>();
        final answered = results.map((x) => '${x['uuid']}').toSet();
        final rejected = results.where((x) => x['rejected'] != null).toList();
        if (rejected.isNotEmpty) {
          final f = jsonDecode(p.getString(_failed) ?? '[]') as List;
          f.addAll(rejected);
          await p.setString(_failed, jsonEncode(f));
        }
        final left = (await queue()).where((x) => !answered.contains('${(x['payload'] as Map)['uuid']}')).toList();
        await p.setString(_q, jsonEncode(left));
        done += results.length - rejected.length;
      }
    }
    return done;
  }
}
