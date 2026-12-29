// The shop's cart: what was asked for. Prices and totals come from the server's quote (or, without internet, from shop.dart).
// The saved form is the web till's own, so a cart held on one opens on the other.
import '../api.dart' show newKey;
import '../offline.dart' show J;
import 'money.dart';

const _kept = ['id', 'sku', 'name_ar', 'name_en', 'sale_price', 'open_price', 'image_url', 'decimals', 'unit_name', 'unit_name_en', 'units', 'stock', 'stocked', 'attributes', 'type', 'track_serial'];

class CartLine {
  CartLine({required this.product, this.unitId, this.qty = '1', this.discount = '', this.unitPrice, this.overridePrice, this.barcode, List<String>? serials, String? key})
      : key = key ?? newKey(),
        serials = serials ?? [];
  final String key;
  final J product;
  int? unitId;
  String qty, discount;
  String? unitPrice, overridePrice; // an open price as typed; another price than the list's
  final String? barcode; // a scale's price label: sold as printed
  List<String> serials;

  factory CartLine.fromJson(J j) => CartLine(
      key: '${j['key'] ?? newKey()}', product: Map<String, dynamic>.from(j['product'] as Map), unitId: j['unit_id'] as int?, qty: '${j['qty']}', discount: '${j['discount'] ?? ''}',
      unitPrice: j['unit_price'] as String?, overridePrice: j['override_price'] as String?, barcode: j['barcode'] as String?, serials: ((j['serials'] as List?) ?? []).map((x) => '$x').toList());

  J toJson() => {
        'key': key, 'product': product, 'unit_id': unitId, 'qty': qty, 'discount': discount,
        if (unitPrice != null) 'unit_price': unitPrice, if (overridePrice != null) 'override_price': overridePrice,
        if (barcode != null) 'barcode': barcode, if (serials.isNotEmpty || tracked) 'serials': serials,
      };

  int get productId => product['id'] as int;
  bool get tracked => product['track_serial'] == true;
  List<J> get units => ((product['units'] as List?) ?? []).map((u) => Map<String, dynamic>.from(u as Map)).toList();
  J? get unit => unitId == null ? null : units.where((u) => u['id'] == unitId).firstOrNull;
  int get decimals => barcode != null ? 3 : ((unitId == null ? product['decimals'] : unit?['decimals']) as int? ?? 0);
  BigInt get factor => unitId == null ? k : safe(unit?['factor'] ?? '1');

  /// Its number of pieces is the quantity: changed by naming pieces, not by typing.
  bool get counted => tracked && unitId == null;
  bool get fixed => barcode != null || counted;

  /// Pieces still to be named before it can be sold.
  int get missing => tracked ? (safe(qty) * factor ~/ (k * k)).toInt() - serials.length : 0;

  bool get ready => goodQty(qty, decimals) && (unitPrice == null || safe(unitPrice) > zero) && (overridePrice == null || safe(overridePrice) > zero) && toFils(discount) != null;

  J body() => {
        'product_id': productId, 'unit_id': unitId, 'qty': qty, 'discount': discount.isEmpty ? '0' : fromFils(safe(discount)),
        if (barcode != null) 'barcode': barcode, if (serials.isNotEmpty) 'serials': serials,
        if (unitPrice != null) 'unit_price': unitPrice!.isEmpty ? null : unitPrice, if ((overridePrice ?? '').isNotEmpty) 'override_price': overridePrice,
      };

  void setSerials(List<String> s) {
    serials = s;
    if (counted) qty = '${s.isEmpty ? 1 : s.length}';
  }

  /// How much of the product it takes, for telling whether a change sells less than before.
  BigInt get size => safe(qty) * factor;
}

/// The same product in the same packing raises its quantity. A scale's label, a changed price or an open price stays a line of its own.
/// Returns the line it went to.
CartLine addProduct(List<CartLine> lines, J p, {int? unitId, String qty = '1', String? label, String? serial}) {
  final open = p['open_price'] == true;
  final same = label != null || open ? null : lines.where((l) => l.productId == p['id'] && l.unitId == unitId && l.barcode == null && l.overridePrice == null).firstOrNull;
  if (p['track_serial'] == true) {
    if (same != null) {
      if (serial != null && !same.serials.contains(serial)) same.setSerials([...same.serials, serial]);
      return same;
    }
    final l = CartLine(product: slim(p), unitId: unitId, unitPrice: open ? '' : null, serials: [?serial]);
    lines.add(l);
    return l;
  }
  if (same != null) {
    same.qty = addQty(same.qty, qty);
    return same;
  }
  final l = CartLine(product: slim(p), unitId: unitId, qty: trimQty(qty), unitPrice: open ? '' : null, barcode: label);
  lines.add(l);
  return l;
}

J slim(J p) => {for (final f in _kept) f: p[f]};

/// One way of paying part of the bill. Without an amount it takes what is left.
class Payment {
  Payment(this.method, {this.amount, this.reference = ''});
  String method; // cash | knet | transfer | custom:<id> | store | gift | credit (not paid yet)
  String? amount;
  String reference;
}

/// What each payment comes to, in fils; the first one without an amount takes the rest.
List<BigInt> settle(List<Payment> pays, BigInt total) {
  final fixed = pays.fold(zero, (a, p) => a + (p.amount == null ? zero : safe(p.amount)));
  var rest = total > fixed ? total - fixed : zero;
  return [
    for (final p in pays)
      if (p.amount != null) safe(p.amount) else () { final r = rest; rest = zero; return r; }()
  ];
}

bool balanced(List<Payment> pays, BigInt total) => settle(pays, total).fold(zero, (a, b) => a + b) == total;

List<J> paymentsBody(List<Payment> pays, BigInt total) {
  final f = settle(pays, total);
  return [
    for (final (i, p) in pays.indexed)
      if (f[i] > zero && p.method != 'credit')
        {
          if (p.method.startsWith('custom:')) ...{'method': 'custom', 'method_id': int.parse(p.method.substring(7))} else 'method': p.method,
          'amount': fromFils(f[i]), 'reference': p.reference.trim(),
        }
  ];
}

/// The shop's rules for cash (the server decides; this warns first): an error code, or null.
({String code, String? limit})? cashProblem(List<J> rules, BigInt total, BigInt cash) {
  if (cash <= zero) return null;
  if (rules.any((r) => r['mode'] == 'none')) return (code: 'cash_not_accepted', limit: null);
  BigInt? low(String mode) => rules.where((r) => r['mode'] == mode).map((r) => safe(r['amount'])).fold<BigInt?>(null, (a, b) => a == null || b < a ? b : a);
  final whole = low('whole'), part = low('part');
  if (whole != null && total > whole) return (code: 'cash_over_limit', limit: fromFils(whole));
  return part != null && cash > part ? (code: 'cash_part_over_limit', limit: fromFils(part)) : null;
}

/// Notes a customer is likely to hand over for [due]: the next ones above it.
List<BigInt> quickNotes(BigInt due) {
  final out = <BigInt>{};
  for (final n in [1000, 5000, 10000, 20000]) {
    final b = BigInt.from(n), v = up(due, b) * b;
    if (v > due) out.add(v);
  }
  return (out.toList()..sort()).take(4).toList();
}
