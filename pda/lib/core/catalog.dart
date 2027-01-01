// The branch's products, kept on the device so a scan is answered in a store room without signal. No costs, no customers.
import 'dart:convert';

import 'package:kuw1_storage/kuw1_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'qty.dart';

/// What a scan or a search stands for: the product, how much of it (a carton's content, a scale label's weight), a single piece.
class Hit {
  Hit(this.product, {this.qty = 1000, this.serial});
  final J product;
  final int qty; // thousandths of the base unit
  final String? serial;
}

const _keep = ['id', 'sku', 'name_ar', 'name_en', 'unit_name', 'unit_name_en', 'decimals', 'sale_price', 'stocked', 'stock', 'stored', 'track_serial', 'track_batch', 'track_expiry', 'type', 'is_active'];

J slim(J p) => {
      for (final k in _keep) k: p[k],
      'codes': [for (final b in asList(p['barcodes'])) [b['code'], b['product_unit']]],
      'units': [for (final u in asList(p['units'])) {'id': u['id'], 'name_ar': u['name_ar'], 'name_en': u['name_en'], 'factor': u['factor']}],
    };

class Catalog {
  Catalog(this.api);
  final Api api;
  List<J> products = [];
  DateTime? at;
  final Map<String, (J, int)> _byCode = {};
  final List<String> _text = []; // what a search looks in, beside each product: worked out once, not on every key
  int? _branch; // the one on the screen; an answer that comes after it was left is not shown

  final _files = JsonFiles('goods');
  String get _mine => '${api.host.replaceAll(RegExp('[^A-Za-z0-9]'), '_')}-';
  String _name(int branch) => '$_mine${api.tenantId}-$branch';

  void _use(List<J> rows) {
    products = rows;
    _byCode.clear();
    _text.clear();
    for (final p in rows) {
      _text.add('${p['name_ar']} ${p['name_en']} ${p['sku']}'.toLowerCase());
      final factor = {for (final u in asList(p['units'])) u['id']: milli('${u['factor']}') ?? 1000};
      for (final c in (p['codes'] as List? ?? [])) {
        for (final v in variants('${c[0]}')) {
          _byCode.putIfAbsent(v, () => (p, factor[c[1]] ?? 1000));
        }
      }
    }
    for (final p in rows) {
      final sku = '${p['sku'] ?? ''}'.toUpperCase();
      if (sku.isNotEmpty) _byCode.putIfAbsent(sku, () => (p, 1000));
    }
  }

  /// UPC-A and EAN-13 are the same number with and without a zero before it.
  static List<String> variants(String code) {
    final c = code.trim().toUpperCase();
    if (!RegExp(r'^\d+$').hasMatch(c)) return [c];
    return [c, if (c.length == 12) '0$c', if (c.length == 13 && c.startsWith('0')) c.substring(1)];
  }

  Future<void> open(int branch) async {
    _use([]);
    at = null;
    _branch = branch;
    await _old();
    final j = await _files.read(_name(branch)) as J?;
    if (j == null || _branch != branch) return;
    try {
      _use(asList(j['products']));
      at = DateTime.parse(j['at'] as String);
    } catch (_) {/* an unreadable copy is no copy */}
  }

  /// Versions up to 1.2 kept the goods among the settings, which are rewritten whole on every change: moved out once.
  Future<void> _old() async {
    final p = await SharedPreferences.getInstance(), start = 'catalog:${api.host}:';
    for (final k in p.getKeys().where((k) => k.startsWith(start)).toList()) {
      try {
        await _files.write('$_mine${k.substring(start.length).replaceAll(':', '-')}', jsonDecode(p.getString(k)!));
      } catch (_) {/* read from the server again */}
      await p.remove(k);
    }
  }

  /// Reads the whole list again. The old copy stays until the new one is complete.
  Future<void> refresh(int branch) async {
    final rows = <J>[];
    for (var page = 1; page <= 250; page++) {
      final r = asJ(await api.get('/retail/products?branch_id=$branch&page_size=200&page=$page'));
      final got = asList(r['results']);
      rows.addAll(got.where((p) => p['is_active'] == true && p['stocked'] == true && p['type'] != 'variable').map(slim));
      if (page * 200 >= (r['count'] as int)) break;
    }
    if (_branch != branch) return; // another branch was chosen, or the person signed out, while it was read
    _use(rows);
    at = DateTime.now();
    await _files.write(_name(branch), {'at': at!.toIso8601String(), 'products': rows});
  }

  Hit? find(String code) {
    for (final v in variants(code)) {
      final hit = _byCode[v];
      if (hit != null) return Hit(hit.$1, qty: hit.$2);
    }
    return null;
  }

  List<J> search(String text, {int max = 40}) {
    final words = text.trim().toLowerCase().split(RegExp(r'\s+'));
    if (words.first.isEmpty) return [];
    return products.indexed.where((x) => words.every(_text[x.$1].contains)).map((x) => x.$2).take(max).toList();
  }

  /// The server knows serial numbers and scale labels; the copy on the device answers when there is no signal.
  Future<Hit> scan(String code, int branch) async {
    try {
      final r = asJ(await api.get('/retail/scan?branch_id=$branch&code=${Uri.encodeQueryComponent(code)}'));
      final p = slim(asJ(r['product']));
      var qty = milli(r['qty'] as String?) ?? 1000;
      if (r['unit_id'] != null) {
        final u = asList(p['units']).where((u) => u['id'] == r['unit_id']).firstOrNull;
        if (u != null) qty = milli('${u['factor']}') ?? 1000;
      }
      return Hit(p, qty: qty, serial: r['serial'] as String?);
    } on ApiError catch (e) {
      if (!e.later) rethrow;
      final hit = find(code);
      if (hit == null) throw ApiError(0, 'offline_unknown_code');
      return hit;
    }
  }

  /// At sign-out.
  Future<void> forget() async {
    _branch = null;
    _use([]);
    at = null;
    await _files.clear(_mine);
    final host = api.host;
    final p = await SharedPreferences.getInstance();
    for (final k in p.getKeys().where((k) => k.startsWith('catalog:$host:') || k.startsWith('cache:$host:')).toList()) {
      await p.remove(k);
    }
  }
}
