// The shop till against a made-up server: what is sent, what happens without an answer, and that no receipt is ever lost.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:qassa_pos/api.dart';
import 'package:qassa_pos/retail/money.dart';
import 'package:qassa_pos/retail/snapshot.dart';
import 'package:qassa_pos/retail/till.dart';
import 'package:qassa_pos/state.dart';
import 'package:shared_preferences/shared_preferences.dart';

const milk = {'id': 1, 'sku': 'A1', 'name_ar': 'حليب', 'name_en': 'Milk', 'type': 'standard', 'open_price': false, 'sale_price': '0.500', 'decimals': 0, 'unit_name': 'قطعة', 'unit_name_en': 'Piece', 'units': [], 'stock': '9', 'stocked': true, 'track_serial': false};
final bundle = {
  'generated_at': '2026-12-29T08:00:00Z', 'branch_id': 1, 'coupons': [], 'customers': [{'id': 5, 'full_name': 'نورة', 'phone': '96550000000', 'points': 0, 'group': null, 'packages': [1]}], 'loyalty': {'enabled': false}, 'discount_limit_percent': '10', 'services': [], 'plans': [], 'staff': [], 'products': [],
  'retail': {'products': [{...milk, 'category': null, 'brand': null, 'parent': null, 'fav': true, 'plu': '', 'tax': '', 'floor': null, 'max_disc': null, 'codes': [['111', null]], 'prices': {'': [['1', '0.500']]}}], 'categories': [], 'offers': [], 'scales': [], 'methods': [], 'tax': null},
};

class Server {
  bool up = true, answers = true;
  final sent = <http.Request>[];
  final made = <String, J>{}; // by key, as the server keeps them
  List<J> synced = [];
  Map<String, dynamic> Function(J sale)? sync;
  int checkoutStatus = 201;
  J checkoutError = {};
  List<http.Request> to(String path) => sent.where((r) => r.url.path == '/api/v1$path').toList();

  Future<http.Response> call(http.Request r) async {
    if (!up) throw const SocketException('down');
    sent.add(r);
    http.Response ok(Object? v, [int s = 200]) => http.Response.bytes(utf8.encode(jsonEncode(v)), s);
    final path = r.url.path.replaceFirst('/api/v1', '');
    switch (path) {
      case '/auth/csrf': return http.Response('{}', 200, headers: {'set-cookie': 'csrftoken=x; Path=/, sessionid=s1; Path=/'});
      case '/retail/scan': return r.url.queryParameters['code'] == '111' ? ok({'product': milk, 'unit_id': null, 'qty': null, 'label_price': null, 'serial': null}) : ok({'error': {'code': 'barcode_unknown'}}, 422);
      case '/retail/products': return ok({'results': [], 'count': 0});
      case '/pos/quote':
        final n = (jsonDecode(r.body)['lines'] as List).fold(zero, (BigInt x, l) => x + safe(l['qty']) * BigInt.from(500) ~/ k);
        return ok({'total': fromFils(n), 'subtotal': fromFils(n), 'discount_total': '0.000', 'lines': [], 'age_check': 0});
      case '/pos/checkout':
        if (checkoutStatus >= 400) return ok({'error': checkoutError}, checkoutStatus);
        final inv = made.putIfAbsent(r.headers['Idempotency-Key']!, () => {'id': made.length + 1, 'number': 'INV-${made.length + 1}', 'total': jsonDecode(r.body)['expected_total'], 'lines': [], 'payments': []});
        if (!answers) throw const SocketException('cut');
        return ok(inv, 201);
      case '/pos/offline/sync':
        final sales = (jsonDecode(r.body)['sales'] as List).map((x) => asJ(x['payload'])).toList();
        synced.addAll(sales);
        return ok({'results': [for (final s in sales) sync?.call(s) ?? {'uuid': s['uuid'], 'status': 'synced'}].where((x) => x.isNotEmpty).toList()});
      case '/pos/invoices/9/credit-notes': return ok({'id': 9, 'number': 'INV-9', 'lines': [], 'payments': [], 'credit_notes': [{'number': 'CN-1', 'total': '0.333', 'issued_at': '2026-12-29T08:00:00Z', 'lines': []}]}, 201);
      default: return ok([]);
    }
  }
}

Future<(AppState, Till, Server)> start({Map<String, Object> prefs = const {}}) async {
  final sv = Server(), a = AppState(Api('shop.test', client: MockClient((r) => sv(r))));
  a.membership = {'permissions': ['pos.sell'], 'tenant_name': 'بقالة'};
  a.branch = {'id': 1};
  a.features = {'retail_pos', 'held_sales'};
  a.posMode = 'fast';
  a.shift = {'id': 1, 'status': 'open'};
  a.salonSettings = {'knet_reference': true};
  FlutterSecureStorage.setMockInitialValues({'device-secret:shop.test': 'secret'});
  await (await SharedPreferences.getInstance()).setString('device:shop.test', '{"id":7,"branch_id":1,"seq":0}');
  await a.loadDevice();
  await a.snapshots.save(1, copy(bundle));
  final t = Till(a);
  await t.open();
  return (a, t, sv);
}

J copy(Object? x) => jsonDecode(jsonEncode(x)) as J;
Future<void> settle_() => Future.delayed(const Duration(milliseconds: 260));
Future<void> scan(Till t, String c) => t.scan(c, ask: (_, {required model}) {}, heard: (_) {});
Matcher code(String c) => throwsA(isA<ApiError>().having((e) => e.code, 'code', c));

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late Directory dir;
  setUp(() {
    SharedPreferences.setMockInitialValues({});
    dir = Snapshots.folder = Directory.systemTemp.createTempSync();
  });
  tearDown(() => dir.deleteSync(recursive: true));

  test('scans, prices and sells through the server', () async {
    final (_, t, sv) = await start();
    await Future.wait([scan(t, '111'), scan(t, '111'), scan(t, '999')]);
    expect([t.lines.single.qty, t.scanError], ['2', 'barcode_unknown']);
    await settle_();
    expect([t.total, t.canPay], [BigInt.from(1000), true]);
    final inv = await t.checkout();
    expect(inv['number'], 'INV-1');
    final b = jsonDecode(sv.to('/pos/checkout').single.body);
    expect([b['expected_total'], b['payments']], ['1.000', [{'method': 'cash', 'amount': '1.000', 'reference': ''}]]);
    expect([t.lines, t.unfinished], [isEmpty, isNull]);
  });

  test('no answer: the till waits, and the same request makes one invoice, even after the app was closed', () async {
    final (a, t, sv) = await start();
    await scan(t, '111');
    await settle_();
    sv.answers = false;
    await expectLater(t.checkout(), code('no_answer'));
    expect([t.unfinished, t.canPay, sv.made.length], [isNotNull, false, 1]);
    await scan(t, '111');
    expect(t.lines.single.qty, '1', reason: 'the cart is locked');

    final again = Till(a);      // opened anew
    await again.open();
    expect([again.unfinished?['key'], again.lines.length], [t.unfinished!['key'], 1]);
    sv.answers = true;
    expect((await again.sendAgain())['number'], 'INV-1');
    expect([sv.made.length, again.unfinished, again.lines], [1, isNull, isEmpty]);
    final last = Till(a);
    await last.open();
    expect(last.unfinished, isNull);
  });

  test('no answer, then kept here: the receipt carries the key of the first request', () async {
    final (a, t, sv) = await start();
    await scan(t, '111');
    await settle_();
    final key = t.key;
    sv.answers = false;
    await expectLater(t.checkout(), code('no_answer'));
    expect(t.canKeepHere, isTrue);
    final r = await t.keepHere();
    expect([r['number'], r['total'], a.pending, t.unfinished], ['OFF-7-1', '0.500', 1, isNull]);
    await a.syncNow();
    expect([sv.synced.single['attempt'], a.pending, a.failed], [key, 0, 0]);
  });

  test('a clear refusal frees the cart', () async {
    final (_, t, sv) = await start();
    await scan(t, '111');
    await settle_();
    sv..checkoutStatus = 422..checkoutError = {'code': 'stock_insufficient'};
    await expectLater(t.checkout(), code('stock_insufficient'));
    expect([t.unfinished, t.lines.length, t.canPay], [isNull, 1, true]);
  });

  test('without internet: priced and kept here, stock goes down, and only what works offline is offered', () async {
    final (a, t, sv) = await start();
    sv.up = false;
    await scan(t, '111');
    await settle_();
    expect([a.offline, t.total, t.methods], [true, BigInt.from(500), ['cash', 'knet', 'transfer']]);
    t.payBy('knet');
    expect(t.blocker, 'payment_reference_required');
    t.pays.single.reference = '77';
    t.setCustomer({'id': 5, 'full_name': 'نورة', 'phone': '96550000000'});
    await t.checkout();
    expect([a.pending, t.shop!.byId[1]!['stock']], [1, '8']);
    final q = (await a.store.queue()).single['payload'] as Map;
    expect([q['customer_id'], q['total'], q['payments'], q.containsKey('attempt')], [5, '0.500', [{'method': 'knet', 'amount': '0.500', 'reference': '77'}], false]);
    t.setCustomer({'id': 9, 'full_name': 'x', 'phone': 'y'});
    await scan(t, '111');
    expect(t.blocker, 'offline_customer');
  });

  test('a device of another branch does not sell without internet', () async {
    final (a, t, _) = await start();
    a..deviceBranch = 2..offline = true..notify();
    await scan(t, '111');
    expect(t.blocker, 'offline_device_missing');
  });

  test('receipts: refused ones are kept whole and can be sent again, unanswered ones wait', () async {
    final (a, _, sv) = await start();
    for (final t in ['1.000', '2.000', '3.000']) { await a.store.add({'lines': []}, t); }
    sv.sync = (s) => s['total'] == '1.000' ? {'uuid': s['uuid'], 'status': 'synced'} : s['total'] == '2.000' ? {'uuid': s['uuid'], 'rejected': 'offline_time_invalid'} : {};
    await a.loadDevice();
    await a.syncNow();
    expect([a.pending, a.failed], [1, 1]);
    final f = (await a.store.failed()).single;
    expect([f['rejected'], f['payload']['total'], f['signature']], ['offline_time_invalid', '2.000', isNotNull]);
    sv.sync = null;
    await a.retryFailed();
    expect([a.pending, a.failed], [0, 0]);
    expect(sv.synced.where((x) => x['total'] == '2.000').map((x) => x['uuid']).toSet(), hasLength(1));
  });

  test('a sale made while others are being sent is not lost', () async {
    final (a, _, _) = await start();
    await a.store.add({'lines': []}, '1.000');
    await Future.wait([a.store.sync(a.api), for (var i = 0; i < 20; i++) a.store.add({'lines': []}, '2.000')]);
    final left = await a.store.queue();
    expect(left, hasLength(20));
    expect(left.map((x) => (x['payload'] as Map)['seq']).toSet(), hasLength(20));
  });

  test('a new version finds the numbers an old one kept, and does not send them', () async {
    SharedPreferences.setMockInitialValues({'failed:shop.test': '[{"uuid":"u1","rejected":"x"}]'});
    final (a, _, _) = await start();
    await a.retryFailed();
    expect([a.failed, a.pending], [1, 0]);
  });

  test('the session is in the secure storage, moved there once; prices and customers go at sign-out, receipts stay', () async {
    final (a, _, _) = await start();
    final p = await SharedPreferences.getInstance();
    await p.setString('cookies:shop.test', '{"sessionid":"old"}');
    await a.api.restore();
    expect([p.getString('cookies:shop.test'), await const FlutterSecureStorage().read(key: 'cookies:shop.test')], [isNull, '{"sessionid":"old"}']);
    await a.store.add({'lines': []}, '1.000');
    final f = File('${dir.path}/shop/shop_test-1.json');
    expect(f.existsSync(), isTrue);
    await a.logout();
    expect([f.existsSync(), (await a.store.queue()).length, await const FlutterSecureStorage().read(key: 'cookies:shop.test')], [false, 1, isNull]);
  });

  test('a held cart is put aside with its goods, and a cart left on the counter is still there', () async {
    final (a, t, sv) = await start();
    await scan(t, '111');
    final again = Till(a);
    await again.open();
    expect(again.lines.single.productId, 1);
    await again.hold('x');
    expect(jsonDecode(sv.to('/pos/held').single.body)['cart']['lines'][0]['product']['id'], 1);
    expect(again.lines, isEmpty);
  });
}
