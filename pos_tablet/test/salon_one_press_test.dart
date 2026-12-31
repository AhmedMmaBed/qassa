// The salon till's one-press buttons (D-023), against a made-up server.
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:kuw1_ui/kuw1_ui.dart';
import 'package:qassa_pos/api.dart';
import 'package:qassa_pos/l10n.dart';
import 'package:qassa_pos/screens/pos.dart';
import 'package:qassa_pos/state.dart';
import 'package:shared_preferences/shared_preferences.dart';

const cut = {'id': 3, 'name_ar': 'قص', 'name_en': 'Haircut', 'category': null, 'open_price': false, 'current_price': '5.000', 'duration_minutes': 30, 'is_active': true};

Future<(AppState, List<Map<String, dynamic>>)> show(WidgetTester t, Map<String, dynamic> settings, {Size size = const Size(1280, 800)}) async {
  t.view.devicePixelRatio = 1;
  t.view.physicalSize = size;
  addTearDown(t.view.reset);
  final sold = <Map<String, dynamic>>[];
  http.Response ok(Object v) => http.Response.bytes(utf8.encode(jsonEncode(v)), 200);
  final a = AppState(Api('salon.test', client: MockClient((r) async {
    final path = r.url.path.replaceFirst('/api/v1', '');
    if (path == '/pos/quote') return ok({'total': '5.000', 'subtotal': '5.000', 'discount_total': '0.000', 'lines': [{'total': '5.000'}]});
    if (path == '/pos/checkout') {
      sold.add({'key': r.headers['Idempotency-Key'], ...jsonDecode(r.body) as Map<String, dynamic>});
      return ok({'id': 1, 'number': 'INV-1', 'total': '5.000', 'lines': [], 'payments': []});
    }
    if (path == '/auth/csrf') return http.Response('{}', 200, headers: {'set-cookie': 'csrftoken=x; Path=/'});
    return ok([]);
  })));
  a.membership = {'permissions': ['pos.sell'], 'tenant_name': 'صالون'};
  a.branch = {'id': 1};
  a.shift = {'id': 1, 'status': 'open'};
  a.salonSettings = settings;
  await t.pumpWidget(MaterialApp(theme: kuw1Theme(Brightness.light), home: Scaffold(body: PosScreen(app: a, goShift: () {}))));
  final dynamic screen = t.state(find.byType(PosScreen));
  screen.add('service', Map<String, dynamic>.from(cut));
  screen.setState(() => screen.showCart = true);
  await t.pump();
  return (a, sold);
}

Future<void> wait(WidgetTester t) async {
  for (var i = 0; i < 8; i++) {
    await t.runAsync(() => Future.delayed(const Duration(milliseconds: 20)));
    await t.pump(const Duration(milliseconds: 100));
  }
}

const cash = ValueKey('one-cash'), knet = ValueKey('one-knet');

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({'autoPrint': false});
    lang.value = 'en';
  });

  testWidgets('not there until it is switched on', (t) async {
    await show(t, {});
    await wait(t);
    expect(find.byKey(cash), findsNothing);
    await t.pumpWidget(const SizedBox());
  });

  for (final size in const [Size(1280, 800), Size(360, 640)]) {
    testWidgets('exact cash in one press, twice pressed is one invoice (${size.width})', (t) async {
      final (_, sold) = await show(t, {'till_one_press': true}, size: size);
      expect(find.byKey(cash), findsNothing); // nothing to press before the price is here
      await wait(t);
      await t.tap(find.byKey(cash));
      await t.tap(find.byKey(cash), warnIfMissed: false);
      await wait(t);
      expect(sold.length, 1);
      expect(sold.single['payments'], [{'method': 'cash', 'amount': '5.000'}]);
      expect(find.textContaining('INV-1'), findsOneWidget);
      await t.pumpWidget(const SizedBox());
    });
  }

  testWidgets('KNET: the approval number first where it is required, then the press sells', (t) async {
    final (_, sold) = await show(t, {'till_one_press': true}, size: const Size(360, 640));
    await wait(t);
    await t.tap(find.byKey(knet));
    await wait(t);
    expect(sold, isEmpty);
    final box = find.widgetWithText(TextField, tr('approval'));
    expect(t.widget<TextField>(box).focusNode!.hasFocus, isTrue);
    await t.enterText(box, '123456');
    await t.pump();
    await t.tap(find.byKey(knet));
    await wait(t);
    expect(sold.single['payments'], [{'method': 'knet', 'amount': '5.000', 'reference': '123456'}]);
    await t.pumpWidget(const SizedBox());
  });

  testWidgets('KNET sells at once where the salon wants no number, and never above the cash limit in cash', (t) async {
    final (_, sold) = await show(t, {'till_one_press': true, 'knet_reference': false, 'cash_limit': '1.000'});
    await wait(t);
    expect(t.widget<FilledButton>(find.byKey(cash)).onPressed, isNull);
    await t.tap(find.byKey(knet));
    await wait(t);
    expect(sold.single['payments'], [{'method': 'knet', 'amount': '5.000', 'reference': ''}]);
    await t.pumpWidget(const SizedBox());
  });

  testWidgets('an item added just before the press waits for the new price', (t) async {
    final (_, sold) = await show(t, {'till_one_press': true});
    await wait(t);
    final dynamic screen = t.state(find.byType(PosScreen));
    screen.add('service', Map<String, dynamic>.from(cut));
    await t.pump();
    await t.tap(find.byKey(cash), warnIfMissed: false);
    await t.pump();
    expect(sold, isEmpty);
    await wait(t);
    expect(t.widget<FilledButton>(find.byKey(cash)).onPressed, isNotNull);
    await t.pumpWidget(const SizedBox());
  });
}
