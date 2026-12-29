// The shop till's own arithmetic, against the numbers the server wrote (the same sixty carts the web till is checked with).
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:qassa_pos/offline.dart' show J;
import 'package:qassa_pos/retail/cart.dart';
import 'package:qassa_pos/retail/money.dart';
import 'package:qassa_pos/retail/shop.dart';

final parity = jsonDecode(File('../frontend/src/offline/parity.json').readAsStringSync()) as J;
J copy(Object? x) => jsonDecode(jsonEncode(x)) as J;

J product([J o = const {}]) => {
      'id': 1, 'sku': 'A1', 'name_ar': 'جبن', 'name_en': 'Cheese', 'type': 'standard', 'open_price': false, 'category': null, 'brand': null, 'parent': null, 'fav': false, 'plu': '', 'tax': '',
      'stocked': true, 'stock': '10', 'unit_name': 'قطعة', 'unit_name_en': 'Piece', 'decimals': 0, 'floor': null, 'max_disc': null, 'units': <J>[], 'codes': <List<Object?>>[],
      'prices': {'': [['1', '2.000']]}, ...o,
    };
Shop shop(List<J> products, [List<J> offers = const []]) {
  final b = copy(parity['bundle'])..['discount_limit_percent'] = '10';
  b['retail'] = {...b['retail'] as Map, 'products': products, 'offers': offers, 'tax': null, 'scales': [
    {'prefix': '21', 'item': 5, 'value': 5, 'decimals': 3, 'holds': 'price'}, {'prefix': '20', 'item': 5, 'value': 5, 'decimals': 3, 'holds': 'weight'}]};
  return Shop(copy(b));
}
CartLine line(Shop s, int id, String qty, {int? unit, String discount = '', String? label, String? override}) =>
    CartLine(product: Shop.cartProduct(s.byId[id]!), unitId: unit, qty: qty, discount: discount, barcode: label, overridePrice: override);

void main() {
  test('reaches the same numbers as the server on sixty carts', () {
    final s = Shop(copy(parity['bundle']));
    expect(parity['carts'] as List, hasLength(60));
    for (final c in (parity['carts'] as List).cast<Map>()) {
      final cart = [for (final l in (c['lines'] as List).cast<Map>()) line(s, l['product_id'] as int, '${l['qty']}', unit: l['unit_id'] as int?, discount: '${l['discount']}')];
      final got = s.bill(cart, group: c['group'] as int?, coupon: '${c['coupon'] ?? ''}', boss: true);
      expect(got.problems, isEmpty);
      expect({'subtotal': fromFils(got.subtotal), 'discount_total': fromFils(got.discount), 'total': fromFils(got.total), 'tax_total': fromFils(got.tax!)}, c['quote']);
      expect([for (final l in got.lines) fromFils(l.total)], c['each']);
    }
  });

  test('reads barcodes, packings, UPC with a leading zero, and scale labels', () {
    final s = shop([product({'codes': [['012345678905', 7]], 'plu': '12345', 'units': [{'id': 7, 'name_ar': 'كرتون', 'name_en': '', 'factor': '12', 'decimals': 0}]})]);
    expect(s.scan('0012345678905')?.unitId, 7);
    const w = '201234501250', m = '211234501000';
    expect(s.scan(w + checkDigit(w))?.qty, '1.25');
    expect(s.scan(m + checkDigit(m))?.label, m + checkDigit(m));
    expect(s.scan('a1')?.product['id'], 1);
    expect(s.scan('999'), isNull);
    expect(s.search('che'), hasLength(1));
  });

  test('charges what the scale printed', () {
    final s = shop([product({'type': 'weighted', 'decimals': 3, 'plu': '12345', 'prices': {'': [['0.001', '3.700']]}})]);
    final code = '211234501000${checkDigit('211234501000')}', cart = [line(s, 1, '1', label: code)], got = s.bill(cart, boss: true);
    expect([got.lines[0].qty, fromFils(got.total)], ['0.271', '1.000']);
    expect(Shop.receiptLines(cart, got)[0], {'product_id': 1, 'qty': '0.271', 'unit_price': '3.700', 'discount': '0.000', 'barcode': code});
  });

  test('refuses what needs the server, and discounts above the limit', () {
    final s = shop([product(), product({'id': 2, 'serial': true}), product({'id': 3, 'restricted': true})]);
    List<String> bad(CartLine l) => s.bill([l]).problems;
    expect(bad(line(s, 2, '1')), ['offline_serial']);
    expect(bad(line(s, 3, '1')), ['offline_restricted']);
    expect(bad(line(s, 1, '1', override: '1.000')), ['offline_price_change']);
    expect(bad(line(s, 1, '1.5')), ['qty_invalid']);
    expect(bad(line(s, 1, '1', discount: '0.201')), ['discount_over_limit']);
    expect(bad(line(s, 1, '1', discount: '0.200')), isEmpty);
    expect(bad(line(s, 1, '1', discount: '2.001')), ['discount_invalid']);
    expect(bad(CartLine(product: product({'id': 99}))), ['product_unknown']);
  });

  test('never goes under the minimum price with an offer, and lowers the stock kept here', () {
    final offer = {'id': 5, 'name_ar': 'عرض', 'name_en': '', 'kind': 'percent', 'value': '50.000', 'priority': 1, 'from': null, 'to': null, 'days': [], 't_from': null, 't_to': null, 'special': true, 'under': false, 'in': [], 'out': []};
    final s = shop([product({'floor': '1.500', 'units': [{'id': 7, 'name_ar': 'كرتون', 'name_en': '', 'factor': '3', 'decimals': 0}], 'prices': {'': [['1', '2.000']], '7': [['1', '6.000']]}})], [offer]);
    final cart = [line(s, 1, '2'), line(s, 1, '1', unit: 7)], got = s.bill(cart, boss: true);
    expect([for (final l in got.lines) fromFils(l.total)], ['3.000', '4.500']);
    s.take(cart, got);
    expect(Shop(copy(s.bundle)).byId[1]!['stock'], '5');
  });

  test('knows offer hours past midnight, days and dates (Kuwait time)', () {
    const o = {'from': '2026-12-24', 'to': '2026-12-24', 'days': [3], 't_from': '22:00', 't_to': '02:00'}; // a Thursday
    bool open(String at) => Shop.isOpen(o, DateTime.parse(at));
    expect([open('2026-12-24T19:30:00Z'), open('2026-12-24T22:30:00Z'), open('2026-12-23T22:30:00Z'), open('2026-12-24T18:30:00Z')], [true, true, false, false]);
  });

  test('price steps, group prices and tax', () {
    final p = product({'prices': {'': [['1', '2.000'], ['6', '1.800', 1]]}, 'group_prices': {'4': {'': [['1', '1.500', 1]]}}});
    expect(Shop.priceOf(p, safe('5.999'), null, null)!.price, BigInt.from(2000));
    expect(Shop.priceOf(p, safe('6'), null, null), (price: BigInt.from(1800), special: true));
    expect(Shop.priceOf(p, safe('6'), null, 4)!.price, BigInt.from(1500));
    expect(inside(BigInt.from(1100), '10.00'), BigInt.from(100));
  });

  group('cart', () {
    test('money is exact, and typed Arabic digits are read', () {
      expect(fromFils(safe('0.1') + safe('0.2')), '0.300');
      expect(safe('١٫٢٥٠'), BigInt.from(1250));
      expect([toFils('1.2345'), toFils('x')], [null, null]);
      expect(fromFils(BigInt.from(-5)), '-0.005');
    });
    test('the same goods raise the quantity; a label, an open price and another price stay apart', () {
      final c = <CartLine>[];
      addProduct(c, product()); addProduct(c, product()); addProduct(c, product(), unitId: 7);
      expect(c.map((l) => l.qty), ['2', '1']);
      c.first.overridePrice = '1.000';
      addProduct(c, product());
      addProduct(c, product(), label: '2112345010001'); addProduct(c, product(), label: '2112345010001');
      addProduct(c, product({'id': 9, 'open_price': true})); addProduct(c, product({'id': 9, 'open_price': true}));
      expect(c, hasLength(7));
      expect(c.last.ready, isFalse, reason: 'its price is not typed yet');
    });
    test('a piece is sold once by its serial number', () {
      final c = <CartLine>[], p = product({'track_serial': true});
      addProduct(c, p, serial: 'S1'); addProduct(c, p, serial: 'S1'); addProduct(c, p, serial: 'S2');
      expect([c.single.qty, c.single.serials, c.single.missing], ['2', ['S1', 'S2'], 0]);
      expect(addProduct([], p).missing, 1);
    });
    test('a held cart comes back as it was', () {
      final l = CartLine(product: product(), unitId: 7, qty: '3', discount: '0.100', overridePrice: '1.500');
      expect(CartLine.fromJson(copy(l.toJson())).body(), l.body());
    });
    test('payments: one takes the rest, and they must add up', () {
      final total = BigInt.from(5000), pays = [Payment('knet', amount: '3.000', reference: ' 77 '), Payment('cash')];
      expect(paymentsBody(pays, total), [{'method': 'knet', 'amount': '3.000', 'reference': '77'}, {'method': 'cash', 'amount': '2.000', 'reference': ''}]);
      expect([balanced(pays, total), balanced([Payment('cash', amount: '4.999')], total)], [true, false]);
      expect(paymentsBody([Payment('custom:4', amount: '1'), Payment('credit')], total), [{'method': 'custom', 'method_id': 4, 'amount': '1.000', 'reference': ''}]);
    });
    test('cash rules: the strictest speaks', () {
      final t = BigInt.from(20000);
      expect(cashProblem([{'mode': 'whole', 'amount': '10.000'}], t, BigInt.one)?.code, 'cash_over_limit');
      expect(cashProblem([{'mode': 'part', 'amount': '10.000'}], t, BigInt.from(10001))?.limit, '10.000');
      expect(cashProblem([{'mode': 'none', 'amount': '0'}], t, BigInt.one)?.code, 'cash_not_accepted');
      expect(cashProblem([{'mode': 'none', 'amount': '0'}], t, zero), isNull);
    });
    test('notes that cover the bill', () => expect(quickNotes(BigInt.from(3250)).map(fromFils), ['4.000', '5.000', '10.000', '20.000']));
  });
}
