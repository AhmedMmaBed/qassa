// The shop till against a real server with a shop's made-up data (QASSA_TEST_URL, QASSA_TEST_SHOP_USER, QASSA_TEST_PASS): sale by
// barcode with two payments, a lost answer, held cart, partial return, exchange, and a sale made without internet.
import 'dart:io';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:qassa_pos/api.dart';
import 'package:qassa_pos/retail/cart.dart';
import 'package:qassa_pos/retail/cash_move.dart';
import 'package:qassa_pos/retail/gift.dart';
import 'package:qassa_pos/retail/money.dart';
import 'package:qassa_pos/retail/refund.dart';
import 'package:qassa_pos/retail/snapshot.dart';
import 'package:qassa_pos/retail/till.dart';
import 'package:qassa_pos/state.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  final env = Platform.environment, url = env['QASSA_TEST_URL'], who = env['QASSA_TEST_SHOP_USER'];
  test('a shop\'s day at the till', () async {
    HttpOverrides.global = null;
    SharedPreferences.setMockInitialValues({'branch:$url': int.tryParse(env['QASSA_TEST_SHOP_BRANCH'] ?? '') ?? 0});
    FlutterSecureStorage.setMockInitialValues({});
    final dir = Snapshots.folder = Directory.systemTemp.createTempSync();
    addTearDown(() => dir.deleteSync(recursive: true));
    final a = AppState(Api(url!));
    expect(await a.login(who!, env['QASSA_TEST_PASS']!), isNull);
    expect(a.isShop, isTrue);
    if (a.shift == null) {
      await a.api.post('/pos/sessions', {'branch_id': a.branch!['id'], 'opening_float': '0'});
      await a.refreshShift();
    }
    final t = Till(a);
    await t.open();
    Future<void> settled() async {
      for (var i = 0; i < 60; i++) {
        await Future.delayed(const Duration(milliseconds: 100));
        if (!t.quoting && t.quote != null) return;
      }
      fail('no price: ${t.blocker}');
    }

    final found = asList((await t.search('', size: 60))['results']).where((p) => p['type'] == 'standard' && p['open_price'] != true && safe(p['stock']) > safe('6') && p['decimals'] == 0).toList();
    if (found.length < 2) fail('branch ${a.branch}: ${(await t.search('', size: 60))['results']}');
    final p = found.first, other = found[1];
    final stock = safe(p['stock']);

    // two pieces, by KNET and cash
    t.add(p);
    t.add(p);
    await settled();
    expect(t.lines.single.qty, '2');
    t.pays = [Payment('knet', amount: '0.100', reference: '1234'), Payment('cash')];
    expect(t.blocker, isNull);
    final one = await t.checkout();
    expect(asList(one['payments']).map((x) => x['method']), containsAll(['knet', 'cash']));

    // the same request again is the same invoice
    final n = asList(await a.api.get('/pos/invoices?branch_id=${a.branch!['id']}')).length;
    t.add(other);
    await settled();
    final body = t.saleBody(), key = newKey();
    final x = asJ(await a.api.post('/pos/checkout', body, key)), y = asJ(await a.api.post('/pos/checkout', body, key));
    expect(x['id'], y['id']);
    t.reset();
    expect(asList(await a.api.get('/pos/invoices?branch_id=${a.branch!['id']}')).length, n + 1);

    // held and taken back
    if (a.has('held_sales')) {
      t.add(other);
      await settled();
      await t.hold('live test');
      expect(t.lines, isEmpty);
      final held = asList(await a.api.get('/pos/held?branch_id=${a.branch!['id']}')).firstWhere((h) => h['label'] == 'live test');
      await t.resume(held);
      await settled();
      expect(t.lines.single.product['id'], other['id']);
      t.reset();
    }

    // one of the two comes back for money, the other for something else
    final line = asList(one['lines']).first, worth = lineWorth(line, '1');
    J back(BigInt v) => {'invoice_line_id': line['id'], 'amount': fromFils(v), 'restock_qty': '1', 'serials': <String>[]};
    final after = asJ(await a.api.post('/pos/invoices/${one['id']}/credit-notes', {'reason': 'live test', 'lines': [back(worth)], 'refund': refundBody('cash', fromFils(worth), refundDue('0.000', worth, asList(one['payments']))).body}, newKey()));
    expect(asList(after['credit_notes']).last['total'], fromFils(worth));
    final left = lineWorth(asList(after['lines']).first, '1');
    t.startExchange(Exchange(after, [back(left)], 'live test', left));
    t.add(other);
    await settled();
    if (t.giveBack > zero || t.due > zero) t.pays = [Payment('cash')];
    final price = t.total; // the server's, with whatever offer is running
    final swapped = await t.checkout();
    expect(safe(swapped['total']), price);
    final now = asList((await t.search('${p['sku']}'))['results']).firstWhere((q) => q['id'] == p['id']);
    expect(safe(now['stock']), stock, reason: 'both pieces are back on the shelf');

    // a gift card is sold, its number read, and it pays for something
    if (a.has('gift_cards')) {
      t.addCard(NewCard(amount: '20.000', name: 'live test'));
      await settled();
      final sold = await t.checkout();
      expect(asList(sold['lines']).single['kind'], 'giftcard');
      final card = asList(await a.api.post('/pos/invoices/${sold['id']}/gift-cards')).single;
      expect([card['balance'], '${card['code']}'.length], ['20.000', 19]);
      t.add(other);
      await settled();
      t.payBy('gift');
      t.pays.single.reference = '${card['code']}';
      expect(await t.takeGift(t.pays.single), '20.000');
      expect(asList((await t.checkout())['payments']).single['method'], 'gift');
    }

    // cash to the safe and back: moved at once, or waiting for a manager; the same request twice is one move
    final m = CashMoves(a), was = safe(a.shift!['expected_now']), q = m.request(out: true, amount: '0.500', note: 'live test');
    final moved = await m.send(q), twice = await m.send(q);
    expect([moved['id'], await m.waiting()], [twice['id'], null]);
    await a.refreshShift();
    expect(was - safe(a.shift!['expected_now']), moved['status'] == 'pending' ? zero : safe('0.500'));

    // without internet: kept here with the same price, sent later once
    await a.snapshots.refresh(a.api, a.branch!['id'] as int, a.deviceBranch);
    a.offline = true;
    t.add(other);
    await Future.delayed(const Duration(milliseconds: 400));
    expect(t.total, price);
    final kept = await t.checkout();
    expect([kept['offline'], a.pending], [true, 1]);
    await a.syncNow();
    expect([a.pending, a.failed, a.offline], [0, 0, false]);
    final sale = asList(await a.api.get('/pos/offline/sales')).first;
    expect([sale['status'], sale['flags']], ['synced', isEmpty]);
    t.dispose();
  }, skip: url == null || who == null ? 'set QASSA_TEST_URL and QASSA_TEST_SHOP_USER' : false);
}
