// Cash taken out of the open drawer to the branch's safe, or brought from it. The server decides whether it is moved now or waits for
// a manager. A move that got no answer is written down on the device and sent again under the same key, so it is never made twice.
import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

import '../api.dart';
import '../state.dart';
import 'till.dart' show noAnswer, refused;

class CashMoves {
  CashMoves(this.a);
  final AppState a;
  String get _key => 'cashmove:${a.api.host}:${a.branch!['id']}';

  /// The move that was sent and never answered.
  Future<J?> waiting() async {
    final s = (await SharedPreferences.getInstance()).getString(_key);
    return s == null ? null : asJ(jsonDecode(s));
  }

  J request({required bool out, required String amount, required String note}) {
    final b = a.branch!, drawer = a.shift?['register'] ?? a.register;
    J side(String s, bool till) => {'${s}_kind': till ? 'drawer' : 'safe', '${s}_branch_id': b['id'], if (till && drawer != null) '${s}_register': drawer};
    return {'key': newKey(), 'out': out, 'amount': amount,
        'body': {'legal_entity_id': b['legal_entity'], ...side('from', out), ...side('to', !out), 'amount': amount, 'note': note.trim()}};
  }

  /// Returns the move as the server keeps it: `done`, or `pending` until a manager agrees.
  Future<J> send(J move) async {
    final p = await SharedPreferences.getInstance(), key = _key, before = p.getString(key) != null;
    if (!await p.setString(key, jsonEncode(move))) throw ApiError(0, 'unknown'); // not written down, so not sent
    try {
      final r = asJ(await a.api.post('/accounting/transfers', move['body'], '${move['key']}'));
      await p.remove(key);
      return r;
    } catch (e) {
      if (e is! ApiError || noAnswer(e)) throw ApiError(0, 'no_answer');
      if (!before || refused(e)) await p.remove(key); // a clear no to a request that was never sent before, or that was looked at
      rethrow;
    }
  }

  /// Someone has looked at the moves of the drawer and knows what became of it.
  Future<void> forget() async => (await SharedPreferences.getInstance()).remove(_key);
}
