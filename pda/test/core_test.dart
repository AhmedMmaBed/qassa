import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:qassa_retail/core/api.dart';
import 'package:qassa_retail/core/app.dart';
import 'package:qassa_retail/core/catalog.dart';
import 'package:qassa_retail/core/count_queue.dart';
import 'package:qassa_retail/core/l10n.dart';
import 'package:qassa_retail/core/label.dart';
import 'package:qassa_retail/core/net_io.dart';
import 'package:qassa_retail/core/outbox.dart';
import 'package:qassa_retail/core/qty.dart';
import 'package:kuw1_hardware/kuw1_hardware.dart';
import 'package:qassa_retail/core/vault.dart';
import 'package:qassa_retail/main.dart' show cleanHost;
import 'package:qassa_retail/manage/day.dart' show amount, percent;
import 'package:qassa_retail/stock/basket.dart';
import 'package:shared_preferences/shared_preferences.dart';

http.Response reply(int status, [Object? body]) => http.Response.bytes(utf8.encode(jsonEncode(body)), status, headers: {'content-type': 'application/json'});
http.Response refused(int status, String code, [J details = const {}, String message = '']) => reply(status, {'error': {'code': code, 'message': message, 'details': details}});

/// A server of one function; the CSRF token is always there.
Api server(Future<http.Response> Function(http.Request r) f) => Api('shop.test', vault: MemoryVault(), client: MockClient((r) async => r.url.path.endsWith('/auth/csrf') ? reply(200, {'csrfToken': 't'}) : f(r)))..tenantId = 7;

final cola = <String, dynamic>{'id': 1, 'name_ar': 'كولا', 'name_en': 'Cola', 'sku': 'COLA', 'track_batch': false, 'track_serial': false};
final milk = <String, dynamic>{'id': 2, 'name_ar': 'حليب', 'name_en': 'Milk', 'sku': 'MILK', 'track_batch': true, 'track_expiry': true, 'track_serial': false};
final phone = <String, dynamic>{'id': 3, 'name_ar': 'هاتف', 'name_en': 'Phone', 'sku': 'PH', 'track_batch': false, 'track_serial': true};

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => SharedPreferences.setMockInitialValues({}));

  group('the goods kept on the device', () {
    J row(int id, String name) => {...cola, 'id': id, 'name_en': name, 'sku': 'S$id', 'stocked': true, 'is_active': true, 'type': 'standard', 'barcodes': [{'code': '628000$id', 'product_unit': null}], 'units': <J>[]};
    Api goods([Future<void> Function(int branch)? first]) => server((r) async {
          final b = int.parse(r.url.queryParameters['branch_id']!);
          await first?.call(b);
          return reply(200, {'count': 1, 'results': [row(b, 'Goods of $b')]});
        })..tenantId = 7;

    test('are in a file of their own, each branch its own, and gone at sign-out', () async {
      final api = goods(), c = Catalog(api);
      await c.open(1);
      await c.refresh(1);
      expect((await SharedPreferences.getInstance()).getKeys(), isEmpty);
      final again = Catalog(api);
      await again.open(1);
      expect(again.search('GOODS 1').single['id'], 1);
      expect(again.find('6280001')!.product['id'], 1);
      await again.open(2);
      expect(again.products, isEmpty);
      await c.forget();
      expect(c.products, isEmpty);
      await again.open(1);
      expect(again.products, isEmpty);
    });

    test('a copy kept among the settings by an older version is moved, not lost', () async {
      SharedPreferences.setMockInitialValues({'catalog:shop.test:7:1': jsonEncode({'at': '2026-12-01T08:00:00.000', 'products': [slim(row(4, 'Old copy'))]}), 'catalog:shop.test:7:2': 'broken', 'lang': 'ar'});
      final c = Catalog(goods());
      await c.open(1);
      expect(c.search('old').single['id'], 4);
      expect((await SharedPreferences.getInstance()).getKeys(), {'lang'});
      await c.open(2);
      expect(c.products, isEmpty);
    });

    test('an answer for a branch that was left meanwhile is not shown, nor kept after signing out', () async {
      final gate = Completer<void>();
      final api = goods((b) => b == 1 ? gate.future : Future.value()), c = Catalog(api);
      await c.open(1);
      final slow = c.refresh(1);
      await c.open(2);
      await c.refresh(2);
      gate.complete();
      await slow;
      expect(c.products.single['id'], 2);
      await c.forget();
      await c.refresh(2);
      expect(c.products, isEmpty);
    });
  });

  group('scanner', () {
    final t0 = DateTime(2026, 1, 1);
    test('a burst of keys is a scan, a person typing is not', () {
      final w = KeyWedge();
      var at = t0;
      for (final c in '6281234'.split('')) {
        w.char(c, at = at.add(const Duration(milliseconds: 8)));
      }
      expect(w.enter(at.add(const Duration(milliseconds: 8))), '6281234');
      for (final c in '6281234'.split('')) {
        w.char(c, at = at.add(const Duration(milliseconds: 200)));
      }
      expect(w.enter(at.add(const Duration(milliseconds: 200))), isNull);
    });
    test('codes are cleaned: no control characters, nothing endless', () {
      expect(cleanCode(' 123\r\n'), '123');
      expect(cleanCode('\n'), isNull);
      expect(cleanCode('9' * 65), isNull);
    });
  });

  group('quantities', () {
    test('thousandths, never floating point', () {
      expect(milli('1.250'), 1250);
      expect(milli('0.1')! + milli('0.2')!, milli('0.3'));
      expect(milli('١٫٥') ?? milli('١.٥'), 1500);
      expect(milli('abc'), isNull);
      expect(qtyText(1250), '1.25');
      expect(qtyText(3000), '3');
    });
    test('amounts are shown as the server wrote them', () {
      expect(amount('1234567.500'), '1,234,567.500');
      expect(amount('-80.250'), '-80.250');
      expect((amount('2.100000'), amount('2.125500'), amount('7.000')), ('2.100', '2.1255', '7.000'));
      expect(percent('150.000', '100.000'), 50);
      expect(percent('5.000', '0.000'), isNull);
    });
  });

  group('outbox', () {
    test('no connection: kept, then sent once with the same key', () async {
      var up = false;
      final keys = <String?>[];
      final api = server((r) async {
        keys.add(r.headers['Idempotency-Key']);
        if (!up) throw http.ClientException('down');
        return reply(201, {'number': 'TR-1'});
      });
      final box = Outbox(api)..user = 5;
      expect((await box.submit('/stock/transfers', {'a': 1}, 'x')).queued, isTrue);
      expect(box.waiting, 1);
      final again = Outbox(api)..user = 5; // the app was closed and opened again
      await again.load();
      up = true;
      await again.flush();
      expect(again.waiting, 0);
      expect(again.jobs.single.result, 'TR-1');
      expect(keys.toSet().length, 1);
    });

    test('an answer that got lost is not booked twice: the server says so and the job waits', () async {
      final api = server((r) async => refused(409, 'idempotency_in_progress'));
      final box = Outbox(api)..user = 5;
      expect((await box.submit('/x', {}, 'x')).queued, isTrue);
      expect(box.failed, 0);
    });

    test('a session that ended keeps the work waiting, whatever status says it', () async {
      for (final r in [refused(401, 'x'), refused(403, 'not_authenticated'), refused(403, 'permission_denied', {}, 'CSRF Failed: token missing')]) {
        SharedPreferences.setMockInitialValues({});
        final box = Outbox(server((_) async => r))..user = 5;
        expect((await box.submit('/x', {}, 'x')).queued, isTrue);
        await box.flush();
        expect((box.waiting, box.failed), (1, 0));
      }
    });

    test('refused on the form: said at once, nothing left behind. Refused later: kept until a person decides', () async {
      var up = true;
      final api = server((r) async => up ? refused(422, 'stock_short', {'product': 'كولا'}) : throw http.ClientException('down'));
      final box = Outbox(api)..user = 5;
      await expectLater(box.submit('/x', {}, 'x'), throwsA(isA<ApiError>()));
      expect(box.jobs, isEmpty);
      up = false;
      await box.submit('/x', {}, 'first');
      await box.submit('/y', {}, 'second');
      up = true;
      await box.flush();
      expect(box.failed, 2);
      expect(box.jobs.first.error, 'stock_short');
      await box.discard(box.jobs.first);
      expect(box.failed, 1);
    });

    test('nobody sends in another person’s name', () async {
      var calls = 0;
      var up = false;
      final box = Outbox(server((r) async {
        if (!up) throw http.ClientException('down');
        calls++;
        return reply(200, {});
      }))..user = 5;
      await box.submit('/x', {}, 'x');
      up = true;
      box.user = 6;
      await box.flush();
      expect(calls, 0);
      expect((box.waiting, box.others), (0, 1));
    });
  });

  group('count queue', () {
    test('fifty at a time, refused scans told apart, the rest stays when the signal goes', () async {
      var calls = 0;
      final sizes = <int>[];
      final api = server((r) async {
        final all = asList(asJ(jsonDecode(r.body))['entries']);
        if (++calls == 3) throw http.ClientException('down');
        sizes.add(all.length);
        return reply(200, {'results': [for (final (i, e) in all.indexed) {'client_id': e['client_id'], 'ok': i > 0, if (i == 0) 'code': 'barcode_unknown'}]});
      });
      final q = CountQueue(api, 9, 5);
      for (var i = 0; i < 120; i++) {
        await q.add(code: 'c$i');
      }
      final refused = <J>[];
      await expectLater(q.flush(onLot: (d) => refused.addAll(d.where((x) => x['ok'] != true))), throwsA(isA<ApiError>()));
      expect(sizes, [50, 50]);
      expect(q.waiting.length, 20);
      expect(refused.map((r) => r['entry']['code']), ['c0', 'c50']);
      expect(await CountQueue.left('shop.test'), 20);
      final later = CountQueue(api, 9, 5);
      await later.load();
      await later.flush();
      expect(later.waiting, isEmpty);
    });
  });

  group('basket', () {
    test('an order takes only its own products, fills the first line with room, and notices too much', () {
      final a = Line(cola, id: 1, max: 2000), b = Line(cola, id: 2, max: 1000);
      final basket = Basket(document: true, lines: [a, b]);
      for (var i = 0; i < 3; i++) {
        expect(basket.add(Hit(cola)), Added.ok);
      }
      expect((a.qty, b.qty, basket.over), (2000, 1000, false));
      basket.add(Hit(cola));
      expect(basket.over, isTrue);
      expect(basket.add(Hit(phone)), Added.notHere);
    });
    test('serial numbers: one each, never twice, and the amount follows', () {
      final basket = Basket();
      expect(basket.add(Hit(phone)), Added.needSerial);
      expect(basket.addSerial('sn1'), isTrue);
      expect(basket.addSerial('SN1'), isFalse);
      expect(basket.addSerial('sn2'), isTrue);
      expect(basket.body(basket.lines.single), {'product_id': 3, 'qty': '2', 'serials': ['SN1', 'SN2']});
    });
    test('goods with an expiry are not taken in without batch and date', () {
      final basket = Basket(incoming: true)..add(Hit(milk));
      final l = basket.lines.single;
      expect(basket.batchesReady, isFalse);
      basket.setBatch(l, l.batches.single, number: 'B1', expires: '2027-01-01', qty: 5000);
      expect(basket.batchesReady, isTrue);
      expect(basket.body(l)['batches'], [{'number': 'B1', 'expires_on': '2027-01-01', 'qty': '5'}]);
    });
  });

  test('no prices of purchase, totals or phone numbers stay on the device', () {
    final kept = withoutMoney({'number': 'PO-1', 'total': '9.000', 'supplier_phone': '5', 'lines': [{'qty': '2', 'unit_cost': '4.500'}]});
    expect(jsonEncode(kept), '{"number":"PO-1","lines":[{"qty":"2"}]}');
  });

  test('address of the company', () {
    expect(cleanHost('https://Store.Example.com/dashboard'), 'store.example.com');
    expect(cleanHost('store'), isNull);
    expect(cleanHost('http://store.example.com'), 'store.example.com'); // always https there
    expect(cleanHost('http://localhost:8000/x'), 'http://localhost:8000');
  });

  test('labels: both printer languages, and names cannot smuggle commands in', () async {
    expect((symbology('6281000000014'), symbology('4006381333931'), symbology('كولا')), (validGs1('6281000000014') ? 'ean13' : 'code128', 'ean13', null));
    const s = LabelSetup();
    final p = Plan(s, 'COLA');
    final bits = await drawWords('كولا', '0.500', p.w, p.words);
    expect(bits.any((b) => b != 0), isTrue);
    final t = latin1.decode(tspl(bits, 'CO"LA', 2, s));
    expect(t, allOf(contains('SIZE 40 mm,25 mm'), contains('"COLA"'), endsWith('PRINT 1,2\r\n')));
    final z = ascii.decode(zpl(bits, 'A^XZ', 1, const LabelSetup(zpl: true)));
    expect('^XZ'.allMatches(z).length, 1);
  });

  test('a label reaches the printer over the network, and a silent one is an error', () async {
    final printer = await ServerSocket.bind(InternetAddress.loopbackIPv4, 9100);
    final got = printer.first.then((s) => s.fold<List<int>>([], (a, b) => a..addAll(b)));
    await sendTo('127.0.0.1', [1, 2, 3]);
    expect(await got, [1, 2, 3]);
    await printer.close();
    await expectLater(sendTo('127.0.0.1', [1]), throwsA(anything));
  });

  test('a step that waits on the device cannot be done a second time', () async {
    final box = Outbox(server((_) async => throw http.ClientException('down')))..user = 5;
    final seen = <bool>[];
    box.onNet = seen.add;
    await box.submit('/stock/transfers/3/send', {}, 'x');
    expect((box.holds('/stock/transfers/3/send'), box.holds('/stock/transfers/4/send')), (true, false));
    expect(seen, [false]);
  });

  test('errors are sentences in both languages', () {
    for (final l in ['ar', 'en']) {
      lang.value = l;
      expect(errText(ApiError(422, 'place_not_yours')), isNot(contains('_')));
      expect(errText(ApiError(500, 'never_heard')), isNot(contains('never')));
    }
    lang.value = 'ar';
  });
}
