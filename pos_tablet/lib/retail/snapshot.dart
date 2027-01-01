// What the shop sells, saved on this device for selling without internet. In a file of its own: it can be large, and the app's
// settings are rewritten whole on every change. Deleted at sign-out; kept customers have only what a sale needs.
import 'package:kuw1_storage/kuw1_storage.dart';

import '../api.dart';
import '../offline.dart' show J;
import 'shop.dart';

class Snapshots {
  Snapshots(this.host);
  final String host;
  Shop? _shop;
  int? _branch;
  int _cleared = 0; // an answer that arrives after the sign-out is not kept
  DateTime _at = DateTime.fromMillisecondsSinceEpoch(0);

  final _files = JsonFiles('shop');
  String _name(int branch) => '${host.replaceAll(RegExp('[^A-Za-z0-9]'), '_')}-$branch'; // a tablet in use has files by this name

  /// Asks for a new copy when the last is older than ten minutes, on a device registered for the branch. Never throws: selling
  /// with internet does not depend on it.
  Future<void> refresh(Api api, int branch, int? deviceBranch, {bool force = false}) async {
    if (deviceBranch != branch) return;
    if (!force && _branch == branch && DateTime.now().difference(_at) < const Duration(minutes: 10)) return;
    final before = _cleared;
    try {
      final b = Map<String, dynamic>.from(await api.get('/pos/offline/bundle?branch_id=$branch') as Map);
      if (b['retail'] == null || before != _cleared) return;
      b['customers'] = [for (final c in (b['customers'] as List).cast<Map>()) {for (final k in ['id', 'full_name', 'phone', 'points', 'group']) k: c[k]}];
      for (final k in ['services', 'plans', 'staff', 'products']) { b.remove(k); }
      await save(branch, b);
      _at = DateTime.now();
    } catch (_) {}
  }

  Future<void> save(int branch, J b) async {
    _shop = Shop(b);
    _branch = branch;
    await _files.write(_name(branch), b);
  }

  /// The copy in memory, once [load] or [refresh] has put it there.
  Shop? of(int? branch) => branch != null && branch == _branch ? _shop : null;

  Future<Shop?> load(int branch) async {
    if (_branch == branch && _shop != null) return _shop;
    final before = _cleared;
    try {
      final b = await _files.read(_name(branch));
      if (b == null || before != _cleared) return null;
      _shop = Shop(b as J);
      _branch = branch;
      return _shop;
    } catch (_) {
      return null;
    }
  }

  Future<void> clear() async {
    _cleared++;
    _shop = null;
    _branch = null;
    _at = DateTime.fromMillisecondsSinceEpoch(0);
    await _files.clear();
  }
}
