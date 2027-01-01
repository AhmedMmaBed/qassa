// The shop till without internet: codes, prices, offers and totals from the saved snapshot, by the server's own rules. The same
// calculation as the web till (frontend/src/offline/retail.ts); test/shop_test.dart checks both against the server's numbers.
// The server checks every receipt again when it arrives.
import '../offline.dart' show J;
import 'cart.dart';
import 'money.dart';

List<J> _list(Object? v) => ((v as List?) ?? []).map((x) => Map<String, dynamic>.from(x as Map)).toList();

class Scanned {
  Scanned(this.product, {this.unitId, this.qty, this.label});
  final J product;
  final int? unitId;
  final String? qty, label;
}

String checkDigit(String body) {
  var sum = 0;
  for (var i = 0; i < body.length; i++) {
    sum += (body.codeUnitAt(body.length - 1 - i) - 48) * (i.isEven ? 3 : 1);
  }
  return '${(10 - sum % 10) % 10}';
}

bool validGs1(String c) => RegExp(r'^\d+$').hasMatch(c) && const [8, 12, 13].contains(c.length) && checkDigit(c.substring(0, c.length - 1)) == c[c.length - 1];

class BillLine {
  BillLine(this.qty, {this.product});
  String qty;
  final J? product;
  BigInt price = zero, gross = zero, manual = zero, label = zero, total = zero, tax = zero, offerAmount = zero;
  J? offer;
  bool special = false;
  String problem = '';
}

class Bill {
  Bill(this.lines, this.subtotal, this.total, this.tax, this.coupon, this.points, this.problems);
  final List<BillLine> lines;
  final BigInt subtotal, total, coupon;
  final BigInt? tax;
  final int points;
  final List<String> problems;
  BigInt get discount => subtotal - total;

  /// In the shape of the server's quote, so the screen reads one thing.
  J quote() => {
        'subtotal': fromFils(subtotal), 'discount_total': fromFils(discount), 'total': fromFils(total), 'tax_total': tax == null ? null : fromFils(tax!), 'age_check': 0, 'offline': true,
        'offers': const <J>[],
        'lines': [
          for (final l in lines)
            {'total': fromFils(l.total), 'unit_price': fromFils(l.price), 'qty': l.qty, 'needs_approval': false, 'problem': l.problem, 'rule': l.special ? {'rule': 'special'} : <String, dynamic>{},
              'offers': [if (l.offer != null) {...l.offer!, 'amount': fromFils(l.offerAmount)}]}
        ],
      };
}

typedef _Item = ({int i, J p, BigInt qty, BigInt factor, BigInt net, BigInt? room, bool special, List<int> cats});

/// The snapshot of one branch, ready to be asked.
class Shop {
  Shop(this.bundle) : shop = Map<String, dynamic>.from(bundle['retail'] as Map) {
    products = _list(shop['products']);
    for (final c in _list(shop['categories'])) { _parents[c['id'] as int] = c['parent'] as int?; }
    for (final p in products) {
      byId[p['id'] as int] = p;
      _text.add('${p['name_ar']} ${p['name_en']} ${p['sku']}'.toLowerCase());
      for (final c in (p['codes'] as List?) ?? []) { _codes['${c[0]}'] = (p, c[1] as int?); }
      if ('${p['sku'] ?? ''}'.isNotEmpty) _skus['${p['sku']}'.toLowerCase()] = p;
      if ('${p['plu'] ?? ''}'.isNotEmpty) _plus['${p['plu']}'] = p;
    }
  }
  final J bundle, shop;
  late final List<J> products;
  final byId = <int, J>{};
  final _text = <String>[]; // what a search looks in, beside each product: worked out once, not on every key
  final _codes = <String, (J, int?)>{}, _skus = <String, J>{}, _plus = <String, J>{}, _parents = <int, int?>{};

  List<J> get methods => _list(shop['methods']);
  List<J> get customers => _list(bundle['customers']);
  DateTime? get at => DateTime.tryParse('${bundle['generated_at']}');

  /// What a scanned code means, or null. A scale's label gives the weight, or its printed price.
  Scanned? scan(String raw) {
    final code = raw.trim(), tries = [code];
    if (code.length == 13 && code[0] == '0' && validGs1(code)) {
      tries.add(code.substring(1));
    } else if (code.length == 12 && validGs1(code)) {
      tries.add('0$code');
    }
    for (final c in tries) {
      final hit = _codes[c];
      if (hit != null) return Scanned(hit.$1, unitId: hit.$2);
    }
    if (code.length == 13 && validGs1(code)) {
      for (final f in _list(shop['scales'])) {
        final prefix = '${f['prefix']}', end = prefix.length + (f['item'] as int);
        if (!code.startsWith(prefix) || end + (f['value'] as int) != 12) continue;
        final plu = code.substring(prefix.length, end), p = _plus[plu] ?? _plus[plu.replaceFirst(RegExp('^0+'), '')];
        if (p == null) continue;
        final v = _printed(code, f);
        if (v <= zero) return null;
        return f['holds'] == 'weight' ? Scanned(p, qty: trimQty(fromFils(v))) : Scanned(p, label: code);
      }
    }
    final p = _skus[code.toLowerCase()];
    return p == null ? null : Scanned(p);
  }

  BigInt _printed(String code, J f) => BigInt.parse(code.substring('${f['prefix']}'.length + (f['item'] as int), 12)) * BigInt.from(10).pow(3 - (f['decimals'] as int));

  List<J> search(String term, {int max = 60, int? category, bool favorite = false}) {
    final words = term.trim().toLowerCase().split(RegExp(r'\s+')).where((w) => w.isNotEmpty).toList();
    final out = <J>[];
    for (final (i, p) in products.indexed) {
      if (favorite && p['fav'] != true) continue;
      if (category != null && !_cats(p).contains(category)) continue;
      if (!words.every(_text[i].contains)) continue;
      out.add(p);
      if (out.length >= max) break;
    }
    return out;
  }

  List<int> _cats(J p) {
    final out = <int>[];
    for (var c = p['category'] as int?; c != null && !out.contains(c); c = _parents[c]) { out.add(c); }
    return out;
  }

  static ({BigInt price, bool special})? priceOf(J p, BigInt qty, int? unit, int? group) {
    final key = '${unit ?? ''}';
    final steps = ((group == null ? null : (p['group_prices'] as Map?)?['$group']?[key]) ?? (p['prices'] as Map?)?[key]) as List?;
    if (steps == null || steps.isEmpty) return null;
    var hit = steps.first as List;
    for (final s in steps) {
      if (safe(s[0]) <= qty) hit = s as List;
    }
    return (price: safe(hit[1]), special: hit.length > 2 && hit[2] == 1);
  }

  /// One shape in the cart with and without internet, so a cart begun with it goes on without it.
  static J cartProduct(J p) {
    String? first(String key) {
      final s = (p['prices'] as Map?)?[key] as List?;
      return s == null || s.isEmpty ? null : '${s.first[1]}';
    }
    return {
      for (final f in ['id', 'sku', 'name_ar', 'name_en', 'open_price', 'decimals', 'unit_name', 'unit_name_en', 'stock', 'stocked', 'type']) f: p[f],
      'sale_price': first(''), 'image_url': '', 'attributes': <String, dynamic>{}, 'track_serial': p['serial'] == true,
      'units': [for (final u in _list(p['units'])) {...u, 'price': first('${u['id']}'), 'for_sale': true}],
    };
  }

  // ---------- offers ----------
  /// Open at this moment, by the clock on the shop's wall. A window past midnight still belongs to the evening before.
  static bool isOpen(J o, DateTime now) {
    final t = now.toUtc().add(const Duration(hours: 3)); // Kuwait
    final time = '${'${t.hour}'.padLeft(2, '0')}:${'${t.minute}'.padLeft(2, '0')}';
    var day = DateTime.utc(t.year, t.month, t.day);
    final from = o['t_from'] as String?, to = o['t_to'] as String?;
    if (from != null && to != null) {
      if (from.compareTo(to) <= 0) {
        if (time.compareTo(from) < 0 || time.compareTo(to) >= 0) return false;
      } else if (time.compareTo(to) < 0) {
        day = day.subtract(const Duration(days: 1));
      } else if (time.compareTo(from) < 0) {
        return false;
      }
    }
    final iso = day.toIso8601String().substring(0, 10), days = (o['days'] as List?) ?? [];
    return (o['from'] == null || '${o['from']}'.compareTo(iso) <= 0) && (o['to'] == null || iso.compareTo('${o['to']}') <= 0) && (days.isEmpty || days.contains(day.weekday - 1));
  }

  static bool _matches(Object? rows, _Item it) => _list(rows).any((r) =>
      (r['p'] != null && (r['p'] == it.p['id'] || r['p'] == it.p['parent'])) || (r['c'] != null && it.cats.contains(r['c'])) || (r['b'] != null && r['b'] == it.p['brand']));

  static List<(_Item, BigInt)> _plan(J o, List<_Item> items) {
    final million = BigInt.from(1000000), value = safe(o['value']);
    BigInt flat(_Item it) => value * it.factor * it.qty;
    final mine = items.where((it) => it.net > zero && (o['special'] == true || !it.special) && !_matches(o['out'], it) && (((o['in'] as List?) ?? []).isEmpty || _matches(o['in'], it))
        // "this price": only what costs more than it
        && (o['kind'] != 'price' || it.net * million > flat(it))).toList();
    if (mine.isEmpty) return [];
    // exact, in fils × 1,000,000, rounded once at the end like the server
    final exact = mine.fold(zero, (a, it) => a + switch (o['kind']) {
      'percent' => it.net * value * BigInt.from(10),
      'amount' => least(flat(it), it.net * million),
      _ => it.net * million - flat(it),
    });
    final shares = allocate(half(exact, million), [for (final it in mine) it.net]);
    return [
      for (final (n, it) in mine.indexed)
        (it, () {
          var v = least(shares[n], it.net);
          if (o['under'] != true && it.room != null) v = least(v, it.room!);
          return v > zero ? v : zero;
        }())
    ];
  }

  /// Offers that share no piece with another: the best of the highest priority first, each taking its lines whole.
  static Map<int, (J, BigInt)> _give(List<J> offers, List<_Item> items) {
    final got = <int, (J, BigInt)>{};
    var waiting = [...offers];
    while (waiting.isNotEmpty) {
      final top = waiting.map((o) => o['priority'] as int).reduce((a, b) => a > b ? a : b);
      (J, List<(_Item, BigInt)>, BigInt)? best;
      for (final o in waiting.where((o) => o['priority'] == top)) {
        final p = _plan(o, items.where((it) => !got.containsKey(it.i)).toList()), worth = p.fold(zero, (a, x) => a + x.$2);
        if (worth <= zero) continue;
        if (best == null || worth > best.$3 || (worth == best.$3 && (o['id'] as int) < (best.$1['id'] as int))) best = (o, p, worth);
      }
      if (best == null) {
        waiting = waiting.where((o) => o['priority'] != top).toList();
        continue;
      }
      waiting = waiting.where((o) => !identical(o, best!.$1)).toList();
      for (final (it, amount) in best.$2) { got[it.i] = (best.$1, amount); } // taken even when its share is zero
    }
    return got;
  }

  // ---------- the bill ----------
  Bill bill(List<CartLine> cart, {int? group, String coupon = '', int points = 0, int customerPoints = 0, bool boss = false, DateTime? now}) {
    final limit = safe(bundle['discount_limit_percent']), problems = <String>{}, hundred = BigInt.from(100000), scales = _list(shop['scales']);
    BigInt? floorOf(J p, BigInt factor, BigInt qty) => p['floor'] == null ? null : half(half(safe(p['floor']) * factor, k) * qty, k);
    BillLine price(CartLine l) {
      final p = byId[l.productId], u = p == null || l.unitId == null ? null : _list(p['units']).where((x) => x['id'] == l.unitId).firstOrNull;
      final r = BillLine(l.qty, product: p);
      if (p == null || (l.unitId != null && u == null)) return r..problem = 'product_unknown';
      if (p['restricted'] == true) return r..problem = 'offline_restricted';
      if (p['serial'] == true || l.serials.isNotEmpty) return r..problem = 'offline_serial';
      if (l.overridePrice != null) return r..problem = 'offline_price_change';
      final got = p['open_price'] == true ? (price: safe(l.unitPrice), special: false) : priceOf(p, safe(l.qty), l.unitId, group);
      if (got == null || got.price <= zero) return r..problem = 'price_required';
      var qty = safe(l.qty);
      BigInt? printed;
      if (l.barcode != null) { // the scale printed the total: the weight follows from it
        final f = scales.where((s) => l.barcode!.startsWith('${s['prefix']}') && s['holds'] == 'price').firstOrNull;
        if (f == null) return r..problem = 'barcode_unknown';
        printed = _printed(l.barcode!, f);
        qty = up(printed * k, got.price);
      }
      final decimals = l.barcode != null ? 3 : (u ?? p)['decimals'] as int;
      if (qty <= zero || qty.remainder(BigInt.from(10).pow(3 - decimals)) != zero) return r..problem = 'qty_invalid';
      r..price = got.price..special = got.special..gross = half(got.price * qty, k)..qty = trimQty(fromFils(qty))..manual = safe(l.discount);
      if (toFils(l.discount) == null || r.manual > r.gross) return r..manual = zero..problem = 'discount_invalid';
      final floor = floorOf(p, u == null ? k : safe(u['factor']), qty);
      if (r.manual > zero && !boss) {
        if (r.manual * hundred > limit * r.gross) problems.add('discount_over_limit');
        if ((p['max_disc'] != null && r.manual * hundred > safe(p['max_disc']) * r.gross) || (floor != null && r.gross - r.manual < floor)) problems.add('price_below_minimum');
      }
      if (printed != null && r.gross > printed) r.label = r.gross - printed;
      return r;
    }

    final lines = [for (final l in cart) price(l)], items = <_Item>[];
    for (final (i, l) in lines.indexed) {
      final p = l.product;
      if (l.problem.isNotEmpty || p == null) continue;
      final u = cart[i].unitId == null ? null : _list(p['units']).where((x) => x['id'] == cart[i].unitId).firstOrNull;
      final factor = u == null ? k : safe(u['factor']), net = l.gross - l.manual - l.label, floor = floorOf(p, factor, safe(l.qty));
      items.add((i: i, p: p, qty: safe(l.qty), factor: factor, net: net, room: floor == null ? null : (net > floor ? net - floor : zero), special: l.special, cats: _cats(p)));
    }
    final at = now ?? DateTime.now();
    _give(_list(shop['offers']).where((o) => isOpen(o, at)).toList(), items).forEach((i, v) {
      if (v.$2 > zero) lines[i]..offer = v.$1..offerAmount = v.$2;
    });
    for (final l in lines) { l.total = l.gross - l.manual - l.label - l.offerAmount; }
    BigInt sum(BigInt Function(BillLine) f) => lines.fold(zero, (a, l) => a + f(l));
    final more = _benefits(sum((l) => l.total), coupon, points, customerPoints), extra = more.coupon + more.pointsOff;
    final payable = lines.where((l) => l.total > zero).toList();
    if (extra > zero && payable.isNotEmpty) {
      for (final (i, v) in allocate(extra, [for (final l in payable) l.total]).indexed) { payable[i].total -= v; }
    }
    final tax = shop['tax'] as Map?;
    if (tax != null) {
      for (final l in lines) { l.tax = inside(l.total, '${(tax['rates'] as Map)[l.product?['tax'] ?? ''] ?? (tax['rates'] as Map)[tax['default']]}'); }
    }
    return Bill(lines, sum((l) => l.gross), sum((l) => l.total), tax == null ? null : sum((l) => l.tax), more.coupon, more.points,
        {...lines.map((l) => l.problem).where((x) => x.isNotEmpty), ...problems, ...more.problems}.toList());
  }

  ({BigInt coupon, int points, BigInt pointsOff, List<String> problems}) _benefits(BigInt base, String code, int points, int customerPoints) {
    final problems = <String>[], want = code.trim().toUpperCase(), loyalty = (bundle['loyalty'] as Map?) ?? {};
    var off = zero, used = 0, pointsOff = zero;
    if (want.isNotEmpty) {
      final c = _list(bundle['coupons']).where((x) => '${x['code']}'.toUpperCase() == want).firstOrNull;
      if (c == null) {
        problems.add('coupon_invalid');
      } else if (c['left'] == 0) {
        problems.add('coupon_used_up');
      } else if (base < safe(c['min_total'])) {
        problems.add('coupon_min_total');
      } else {
        off = c['kind'] == 'percent' ? mulRate(base, '${c['value']}', 100) : least(safe(c['value']), base);
      }
    }
    if (points > 0) {
      if (loyalty['enabled'] != true) {
        problems.add('loyalty_disabled');
      } else if (points < (loyalty['min_redeem'] as int? ?? 0)) {
        problems.add('points_below_minimum');
      } else if (points > customerPoints) {
        problems.add('points_insufficient');
      } else {
        final each = safe(loyalty['point_value']), most = each > zero ? ((base - off) ~/ each).toInt() : 0;
        used = points < most ? points : most;
        pointsOff = BigInt.from(used) * each;
      }
    }
    return (coupon: off, points: used, pointsOff: pointsOff, problems: problems);
  }

  /// The lines of the signed receipt. Quantities and money are text.
  static List<J> receiptLines(List<CartLine> cart, Bill b) => [
        for (final (i, l) in cart.indexed)
          {
            'product_id': l.productId, 'qty': b.lines[i].qty, 'unit_price': fromFils(b.lines[i].price), 'discount': fromFils(b.lines[i].manual), 'unit_id': ?l.unitId, 'barcode': ?l.barcode,
            if (b.lines[i].offer != null) 'offers': [{'id': b.lines[i].offer!['id'], 'amount': fromFils(b.lines[i].offerAmount)}],
          }
      ];

  /// After a sale: this device does not offer the same goods, coupon or points again before the connection returns. Changes [bundle].
  void take(List<CartLine> cart, Bill b, {String coupon = '', int? customerId}) {
    for (final (i, l) in cart.indexed) {
      final p = byId[l.productId];
      if (p == null || p['stock'] == null) continue;
      p['stock'] = trimQty(fromFils(safe(p['stock']) - half(safe(b.lines[i].qty) * l.factor, k)));
    }
    shop['products'] = products;
    bundle['retail'] = shop;
    final coupons = _list(bundle['coupons']), people = customers;
    for (final c in coupons) {
      if (b.coupon > zero && '${c['code']}'.toUpperCase() == coupon.trim().toUpperCase() && c['left'] is int && (c['left'] as int) > 0) c['left'] = (c['left'] as int) - 1;
    }
    for (final c in people) {
      if (c['id'] == customerId) c['points'] = (c['points'] as int? ?? 0) - b.points;
    }
    bundle['coupons'] = coupons;
    bundle['customers'] = people;
  }
}

/// Splits [total] by weight so that no share is below zero or above its line, like core/money.allocate.
List<BigInt> allocate(BigInt total, List<BigInt> weights) {
  final sum = weights.fold(zero, (a, w) => a + w);
  var run = zero, done = zero;
  return [
    for (final (i, w) in weights.indexed)
      () {
        run += w;
        final upto = i == weights.length - 1 || sum == zero ? total : total * run ~/ sum, part = upto - done;
        done = upto;
        return part;
      }()
  ];
}

/// The tax inside an amount that includes it.
BigInt inside(BigInt amount, String percent) {
  final p = percent.split('.'), d = p.length > 1 ? p[1] : '', scale = BigInt.from(10).pow(d.length), r = BigInt.parse('${p[0]}$d');
  return half(amount * r, BigInt.from(100) * scale + r);
}
