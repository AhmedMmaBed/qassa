// A return from the salon tablet says what went back to stock, against a made-up server.
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:kuw1_ui/kuw1_ui.dart';
import 'package:qassa_pos/api.dart';
import 'package:qassa_pos/l10n.dart';
import 'package:qassa_pos/screens/return.dart';
import 'package:qassa_pos/state.dart';
import 'package:shared_preferences/shared_preferences.dart';

Future<List<Map<String, dynamic>>> show(WidgetTester t, {List<Map<String, dynamic>> serials = const []}) async {
  t.view.devicePixelRatio = 1;
  t.view.physicalSize = const Size(1280, 1000);
  addTearDown(t.view.reset);
  final sent = <Map<String, dynamic>>[];
  http.Response ok(Object v) => http.Response.bytes(utf8.encode(jsonEncode(v)), 200);
  final a = AppState(Api('salon.test', client: MockClient((r) async {
    if (r.url.path.endsWith('/credit-notes')) {
      sent.addAll([for (final l in jsonDecode(r.body)['lines']) Map<String, dynamic>.from(l)]);
      return http.Response('{"code":"stop"}', 409);
    }
    if (r.url.path.endsWith('/auth/csrf')) return http.Response('{}', 200, headers: {'set-cookie': 'csrftoken=x; Path=/'});
    return ok([]);
  })));
  final inv = {'id': 7, 'number': 'INV-7', 'total': '8.250', 'tip': '0.000', 'payments': [], 'state': {'balance': '0.000'}, 'lines': [
    {'id': 1, 'kind': 'product', 'name_ar': 'شامبو', 'name_en': 'Shampoo', 'qty': 3, 'quantity': '3', 'line_total': '8.250', 'returned': '0.000', 'serials': serials},
  ]};
  await t.pumpWidget(MaterialApp(theme: kuw1Theme(Brightness.light), home: ReturnScreen(app: a, inv: inv)));
  await t.enterText(find.widgetWithText(TextField, 'Reason'), 'changed mind');
  return sent;
}

Future<void> confirm(WidgetTester t) async {
  await t.tap(find.text(tr('confirmReturn')));
  for (var i = 0; i < 5; i++) {
    await t.runAsync(() => Future.delayed(const Duration(milliseconds: 20)));
    await t.pump(const Duration(milliseconds: 100));
  }
}

/// Fields are filled from the number pad.
Future<void> pad(WidgetTester t, Finder field, String v) async {
  await t.tap(field);
  await t.pumpAndSettle();
  final keys = find.byType(Dialog);
  await t.tap(find.descendant(of: keys, matching: find.text(tr('clear'))));
  for (final k in v.split('')) {
    await t.pump();
    await t.tap(find.descendant(of: keys, matching: find.widgetWithText(FilledButton, k)));
  }
  await t.tap(find.descendant(of: keys, matching: find.text(tr('done'))));
  await t.pumpAndSettle();
}

Finder amount() => find.byWidgetPredicate((w) => w is TextField && w.decoration?.hintText == '8.250');

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({});
    lang.value = 'en';
  });

  testWidgets('everything returned goes back to stock by itself', (t) async {
    final sent = await show(t);
    await t.tap(find.text(tr('returnAll')));
    await t.pump();
    await confirm(t);
    expect((sent.single['amount'], sent.single['restock_qty']), ('8.250', '3'));
  });

  testWidgets('an amount that is no number of pieces is asked about', (t) async {
    final sent = await show(t);
    await pad(t, amount(), '1');
    await confirm(t);
    expect(sent, isEmpty);
    expect(find.text(tr('sayRestock')), findsOneWidget);
    await t.tap(find.text(tr('notBack')));
    await t.pump();
    await confirm(t);
    expect(sent.single['restock_qty'], '0');
  });

  testWidgets('a quantity typed by hand is kept', (t) async {
    final sent = await show(t);
    await t.tap(find.text(tr('returnAll')));
    await t.pump();
    await pad(t, find.widgetWithText(TextField, tr('restockQty')), '2');
    await confirm(t);
    expect(sent.single['restock_qty'], '2');
  });

  testWidgets('pieces with a number are named', (t) async {
    final sent = await show(t, serials: [{'serial': 'A1'}, {'serial': 'A2'}, {'serial': 'A3'}]);
    await t.tap(find.text(tr('returnAll')));
    await t.pump();
    await confirm(t);
    expect(sent, isEmpty);
    await t.tap(find.text('A2'));
    await t.pump();
    await confirm(t);
    expect((sent.single['restock_qty'], sent.single['serials'].toString()), ('1', '[A2]'));
  });
}
