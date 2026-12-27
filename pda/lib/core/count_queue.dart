// Scans made while counting: kept on the device until the server has each one. The same scan sent twice counts once (client_id).
import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';

class CountQueue {
  CountQueue(this.api, this.count, this.user);
  final Api api;
  final int count, user;
  List<J> waiting = [];
  bool _busy = false;

  String get _key => 'count:${api.host}:${api.tenantId}:$user:$count';

  Future<void> load() async {
    final raw = (await SharedPreferences.getInstance()).getString(_key);
    waiting = raw == null ? [] : asList(jsonDecode(raw));
  }

  Future<void> _save() async {
    final p = await SharedPreferences.getInstance();
    waiting.isEmpty ? await p.remove(_key) : await p.setString(_key, jsonEncode(waiting));
  }

  Future<void> add({String? code, int? productId, String? qty, String? batch}) async {
    waiting.add({'client_id': newUuid(), 'code': ?code, 'product_id': ?productId, 'qty': ?qty, 'batch_number': ?batch});
    await _save();
  }

  /// Sends in order, fifty at a time, and returns the server's answers. Throws when there is no connection; the rest stay.
  Future<List<J>> flush({void Function(List<J> done)? onLot}) async {
    if (_busy) return [];
    _busy = true;
    final all = <J>[];
    try {
      while (waiting.isNotEmpty) {
        final lot = waiting.take(50).toList();
        final done = asList(asJ(await api.post('/stock/counts/$count/entries', {'entries': lot}))['results']);
        final ids = done.map((d) => d['client_id']).toSet();
        final before = waiting.length;
        // a refused scan carries what was scanned, so the person can be told which one it was
        for (final d in done) {
          d['entry'] = lot.where((e) => e['client_id'] == d['client_id']).firstOrNull;
        }
        waiting.removeWhere((e) => ids.contains(e['client_id']));
        await _save();
        if (waiting.length == before) throw ApiError(500, 'unknown');
        all.addAll(done);
        onLot?.call(done);
      }
    } finally {
      _busy = false;
    }
    return all;
  }

  /// Counts of this person that still hold scans: a sign-out must not leave them behind unseen.
  static Future<int> left(String host) async {
    final p = await SharedPreferences.getInstance();
    var n = 0;
    for (final k in p.getKeys().where((k) => k.startsWith('count:$host:'))) {
      n += (jsonDecode(p.getString(k) ?? '[]') as List).length;
    }
    return n;
  }
}
