// The findings: what kind each one is, only what the server gave, and a suggestion that becomes a request and nothing more.
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:qassa_retail/core/api.dart' show J;
import 'package:qassa_retail/core/l10n.dart';
import 'package:qassa_retail/ui/look.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'daily_test.dart' show everywhere, work;
import 'screens_test.dart' show me, open, sent;

const on = ['management_app', 'insights', 'purchase_orders', 'retail_reports'];
final boss = me(['pos.invoices.view', 'inventory.view', 'inventory.order']);
J finding(String code, String level, String? nature, List<J> cols, List<J> rows, {String report = '', String en = 'Finding'}) => {
      'code': code, 'level': level, 'nature': ?nature, 'ar': 'اطلب الآن قبل أن ينتهي ما في المخزن', 'en': en, 'why_ar': 'من مبيعات آخر 8 أسابيع', 'why_en': 'From the last 8 weeks', 'report': report, 'columns': cols, 'rows': rows, 'count': rows.length};
J col(String key, String type, String en) => {'key': key, 'type': type, 'ar': 'عمود طويل الاسم', 'en': en};
final order = finding('reorder', 'urgent', 'suggestion', [col('name', 'name', 'Product'), col('on_hand', 'qty', 'Available'), col('suggested', 'qty', 'Suggested quantity')], [
  for (var i = 1; i < 8; i++) {'_key': i, 'name': ['منتج باسم طويل جداً $i', 'Tea $i'], 'on_hand': '2', 'suggested': '${i}2', 'supplier': 'Gulf Trading Company', 'pack': '1 × كرتون'}], report: 'stock_low', en: 'Order now');
final later = finding('expiry', 'look', 'prediction', [col('name', 'name', 'Product'), col('value', 'money', 'Its cost')], [{'name': ['حليب', 'Milk'], 'value': '5.000'}], en: 'May expire');
Map<String, dynamic> server([Map<String, dynamic> more = const {}]) => {
      '/workspaces': work(['insights', 'reports']), '/insights': {'as_of': '2026-12-29T07:00:00Z', 'items': [order, later, finding('new_one', 'info', null, [col('name', 'text', 'What')], [{'name': 'x'}], en: 'From a newer server')]},
      '/purchasing/requests': {'id': 1, 'number': 'PR-1'}, ...more};

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({'host': 'shop.test'});
    lang.value = 'en';
    look.value = ThemeMode.light;
    final m = TestWidgetsFlutterBinding.ensureInitialized().defaultBinaryMessenger;
    m.setMockMethodCallHandler(const MethodChannel('qassa/device'), (_) async => 'Phone');
    m.setMockMethodCallHandler(const MethodChannel('dev.fluttercommunity.plus/package_info'), (_) async => {'appName': 'KUW1', 'packageName': 'x', 'version': '1.2.0', 'buildNumber': '3'});
  });

  testWidgets('each finding says whether it is recorded, worked out, expected or a suggestion', (t) async {
    await open(t, boss, on, server());
    expect(find.text('Suggestion'), findsOneWidget);
    expect(find.text('Expected'), findsOneWidget);
    expect(find.text('From a newer server'), findsOneWidget); // no kind given, none made up
    await t.tap(find.text('May expire'));
    await t.pumpAndSettle();
    expect(find.textContaining('not something that happened'), findsOneWidget);
    expect(find.text('Make a purchase request'), findsNothing);
  });

  testWidgets('the suggested quantities become one request, with what was changed and without what was left out', (t) async {
    await open(t, boss, on, server());
    await t.tap(find.text('Order now'));
    await t.pumpAndSettle();
    await t.scrollUntilVisible(find.text('Make a purchase request'), 200, scrollable: find.byType(Scrollable).first);
    await t.ensureVisible(find.text('Make a purchase request'));
    await t.pumpAndSettle();
    expect(sent.where((r) => r.method == 'POST' && r.url.path.contains('purchasing')), isEmpty);
    await t.tap(find.text('Make a purchase request'));
    await t.pumpAndSettle();
    await t.enterText(find.byType(TextField).at(0), '5');
    await t.enterText(find.byType(TextField).at(1), '0');
    await t.enterText(find.byType(TextField).at(2), 'x');
    await t.pump();
    await t.scrollUntilVisible(find.text('Send the request'), 200, scrollable: find.byType(Scrollable).first);
    await t.tap(find.text('Send the request'));
    await t.pumpAndSettle();
    expect(sent.where((r) => r.url.path.endsWith('/purchasing/requests')), isEmpty); // one of them cannot be read
    await t.enterText(find.byType(TextField).at(2), '7');
    await t.pump();
    await t.tap(find.text('Send the request'));
    await t.pumpAndSettle();
    final p = sent.singleWhere((r) => r.url.path.endsWith('/purchasing/requests')), body = jsonDecode(p.body) as Map;
    expect(p.headers['Idempotency-Key'] ?? p.headers['idempotency-key'], isNotEmpty);
    expect(body['branch_id'], 1);
    expect([for (final l in body['lines'] as List) (l['product_id'], l['qty'])], [(1, '5'), (3, '7'), (4, '42'), (5, '52'), (6, '62'), (7, '72')]);
  });

  testWidgets('who may not ask for goods sees the finding without the button', (t) async {
    await open(t, me(['pos.invoices.view', 'inventory.view']), on, server());
    await t.tap(find.text('Order now'));
    await t.pumpAndSettle();
    await t.scrollUntilVisible(find.text('Full report'), 200, scrollable: find.byType(Scrollable).first);
    expect(find.text('Make a purchase request'), findsNothing);
  });

  testWidgets('a notification opens its own finding at its own branch', (t) async {
    final n = {'id': 9, 'kind': 'insight.margin', 'severity': 'action', 'data': {'count': 3}, 'created_at': '2026-12-29T05:20:00Z', 'settled': false, 'read': false, 'branch_id': 2, 'branch_name': 'الثاني', 'branch_name_en': 'Second'};
    await open(t, boss, on, server({'/alerts': {'count': 1, 'page': 1, 'unread': 1, 'results': [n]}, '/alerts/unread': {'unread': 1}, '/alerts/read': {'unread': 0}}));
    await t.tap(find.byTooltip('Notifications').first);
    await t.pumpAndSettle();
    await t.tap(find.text('Products whose price needs a look'));
    await t.pumpAndSettle();
    expect(sent.lastWhere((r) => r.url.path.endsWith('/insights')).url.queryParameters, {'branch_id': '2', 'only': 'margin'});
  });

  testWidgets('small phone, both languages, light and dark, large letters', (t) async {
    for (final scale in [1.0, 1.6]) {
      t.platformDispatcher.textScaleFactorTestValue = scale;
      addTearDown(t.platformDispatcher.clearTextScaleFactorTestValue);
      await everywhere(t, boss, server(), () async {
        await t.tap(find.byType(ExpansionTile).first);
        await t.pumpAndSettle();
      }, on);
    }
    await everywhere(t, boss, server({'/insights': {'as_of': '2026-12-29T07:00:00Z', 'items': []}}), () async => expect(find.text(tr('insNone')), findsOneWidget), on);
  });
}
