// What the shop sells, saved on this device for selling without internet. In a file of its own: it can be large, and the app's
// settings are rewritten whole on every change. Deleted at sign-out; kept customers have only what a sale needs.
import 'dart:convert';
import 'dart:io';

import 'package:path_provider/path_provider.dart';

import '../api.dart';
import '../offline.dart' show J;
import 'shop.dart';

class Snapshots {
  Snapshots(this.host);
  final String host;
  Shop? _shop;
  int? _branch;
  DateTime _at = DateTime.fromMillisecondsSinceEpoch(0);

  static Directory? folder; // set by tests

  Future<Directory> _dir() async => Directory('${(folder ?? await getApplicationSupportDirectory()).path}/shop');
  Future<File> _file(int branch) async => File('${(await _dir()).path}/${host.replaceAll(RegExp('[^A-Za-z0-9]'), '_')}-$branch.json');

  /// Asks for a new copy when the last is older than ten minutes, on a device registered for the branch. Never throws: selling
  /// with internet does not depend on it.
  Future<void> refresh(Api api, int branch, int? deviceBranch, {bool force = false}) async {
    if (deviceBranch != branch) return;
    if (!force && _branch == branch && DateTime.now().difference(_at) < const Duration(minutes: 10)) return;
    try {
      final b = Map<String, dynamic>.from(await api.get('/pos/offline/bundle?branch_id=$branch') as Map);
      if (b['retail'] == null) return;
      b['customers'] = [for (final c in (b['customers'] as List).cast<Map>()) {for (final k in ['id', 'full_name', 'phone', 'points', 'group']) k: c[k]}];
      for (final k in ['services', 'plans', 'staff', 'products']) { b.remove(k); }
      await save(branch, b);
      _at = DateTime.now();
    } catch (_) {}
  }

  Future<void> save(int branch, J b) async {
    _shop = Shop(b);
    _branch = branch;
    try {
      final f = await _file(branch), t = File('${f.path}.new');
      await f.parent.create(recursive: true);
      await t.writeAsString(jsonEncode(b), flush: true);
      await t.rename(f.path); // whole or not at all
    } catch (_) {/* no place for files: it lasts until the app closes */}
  }

  /// The copy in memory, once [load] or [refresh] has put it there.
  Shop? of(int? branch) => branch != null && branch == _branch ? _shop : null;

  Future<Shop?> load(int branch) async {
    if (_branch == branch && _shop != null) return _shop;
    try {
      final f = await _file(branch);
      if (!await f.exists()) return null;
      _shop = Shop(jsonDecode(await f.readAsString()) as J);
      _branch = branch;
      return _shop;
    } catch (_) {
      return null;
    }
  }

  Future<void> clear() async {
    _shop = null;
    _branch = null;
    _at = DateTime.fromMillisecondsSinceEpoch(0);
    try {
      final d = await _dir();
      if (await d.exists()) await d.delete(recursive: true);
    } catch (_) {}
  }
}
