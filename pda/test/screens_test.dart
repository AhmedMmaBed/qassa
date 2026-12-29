import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:qassa_retail/core/api.dart';
import 'package:qassa_retail/core/app.dart';
import 'package:qassa_retail/core/l10n.dart';
import 'package:kuw1_hardware/kuw1_hardware.dart';
import 'package:qassa_retail/core/vault.dart';
import 'package:qassa_retail/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

final sent = <http.Request>[];

J me(List<String> permissions, {List<int> places = const []}) => {
      'id': 5, 'full_name': 'Sara', 'memberships': [
        {'tenant_id': 7, 'tenant_name': 'Shop', 'training': false, 'permissions': permissions, 'all_branches': true, 'branch_ids': [], 'places': places}
      ]};

Api shop(J who, List<String> features, [Map<String, dynamic> more = const {}]) => Api('shop.test',
    vault: MemoryVault(),
    client: MockClient((r) async {
      sent.add(r);
      final p = r.url.path.replaceFirst('/api/v1', '');
      if (more.containsKey(p)) {
        final v = more[p];
        return http.Response.bytes(utf8.encode(jsonEncode(v is int ? {'error': {'code': 'x'}} : v)), v is int ? v : 200, headers: {'content-type': 'application/json'});
      }
      // a server from before workspaces, notifications and devices, unless a test says otherwise
      if (p == '/workspaces' || p.startsWith('/alerts') || p.startsWith('/auth/app-devices')) return http.Response('{"error": {"code": "not_found"}}', 404, headers: {'content-type': 'application/json'});
      final dynamic body = switch (p) {
        '/auth/csrf' => {'csrfToken': 't'},
        '/auth/me' => who,
        '/org' => {'branches': [{'id': 1, 'name_ar': 'الرئيسي', 'name_en': 'Main', 'is_active': true}]},
        '/features' => {'features': features},
        '/stock/warehouses' => [{'id': 3, 'name': 'Back store', 'kind': 'storage', 'is_active': true}, {'id': 4, 'name': 'Road', 'kind': 'transit', 'is_active': true}],
        '/retail/products' => {'count': 1, 'results': [{'id': 1, 'sku': 'COLA', 'name_ar': 'كولا', 'name_en': 'Cola', 'is_active': true, 'stocked': true, 'type': 'standard', 'sale_price': '0.250', 'stock': '9', 'barcodes': [{'code': '6281', 'product_unit': null}], 'units': []}]},
        '/retail/scan' => {'product': {'id': 1, 'sku': 'COLA', 'name_ar': 'كولا', 'name_en': 'Cola', 'is_active': true, 'stocked': true, 'type': 'standard', 'barcodes': [], 'units': []}, 'qty': '1'},
        '/manage/approvals' => [],
        _ => {'count': 0, 'results': []},
      };
      return http.Response.bytes(utf8.encode(jsonEncode(body)), 200, headers: {'content-type': 'application/json'});
    }));

Future<App> open(WidgetTester t, J who, List<String> features, [Map<String, dynamic> more = const {}]) async {
  sent.clear();
  t.view.physicalSize = const Size(720, 1440); // a 4" handheld
  t.view.devicePixelRatio = 2;
  addTearDown(t.view.reset);
  late App app;
  await t.pumpWidget(RetailApp(home: Start(make: (h) => app = App(shop(who, features, more)))));
  await t.pumpAndSettle();
  return app;
}

/// A scan, and the server's answer to it.
Future<void> scan(WidgetTester t, String code) async {
  ScanHub.it.emit(code);
  for (var i = 0; i < 5; i++) {
    await t.pump(const Duration(milliseconds: 50));
  }
  await t.pumpAndSettle();
}

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({'host': 'shop.test'});
    lang.value = 'en';
  });

  testWidgets('each person sees what they may do here and nothing else', (t) async {
    await open(t, me(['inventory.view', 'inventory.count']), ['pda', 'stocktaking', 'stock_transfers']);
    expect(find.text('Stock counts'), findsOneWidget);
    expect(find.text('Receive goods'), findsNothing);
    expect(find.text('Damaged and missing'), findsNothing);
    expect(find.text('Manage'), findsNothing);
    expect(find.text('Approvals'), findsNothing);
  });

  testWidgets('without the features there is no way in, only an explanation', (t) async {
    await open(t, me(['inventory.view', 'pos.invoices.view']), []);
    expect(find.textContaining('You have no access'), findsOneWidget);
    expect(find.text('Product lookup'), findsNothing);
  });

  testWidgets('someone tied to the back store starts there and is not offered the floor', (t) async {
    final app = await open(t, me(['inventory.view'], places: [3]), ['pda', 'warehouses']);
    expect(app.warehouse, 3);
    await t.tap(find.textContaining('Back store'));
    await t.pumpAndSettle();
    expect(find.text('Shop floor'), findsNothing);
    expect(find.text('Road'), findsNothing); // goods on their way are nobody's place of work
  });

  testWidgets('a write-off: scanned, a reason, asked again, sent as one movement', (t) async {
    await open(t, me(['inventory.view', 'inventory.adjust']), ['pda']);
    await t.tap(find.text('Damaged and missing'));
    await t.pumpAndSettle();
    await scan(t, '6281');
    expect(find.text('Cola'), findsOneWidget);
    expect(t.widget<FilledButton>(find.byType(FilledButton).last).onPressed, isNull); // no reason yet
    await t.enterText(find.byType(TextField).last, 'torn bag');
    await t.pumpAndSettle();
    await t.tap(find.widgetWithText(FilledButton, 'Take out of stock'));
    await t.pump(const Duration(milliseconds: 500)); // the button turns while the question is open, so nothing settles
    expect(sent.where((r) => r.url.path.endsWith('/adjust')), isEmpty);
    await t.tap(find.widgetWithText(FilledButton, 'Take out of stock').last);
    await t.pumpAndSettle();
    final r = sent.singleWhere((r) => r.url.path.endsWith('/inventory/adjust'));
    expect(jsonDecode(r.body), {'branch_id': 1, 'warehouse_id': null, 'product_id': 1, 'qty_delta': '-1', 'cause': 'damaged', 'reason': 'torn bag'});
    expect(r.headers['Idempotency-Key'], isNotEmpty);
    expect(r.headers['X-Tenant'], '7');
  });

  testWidgets('leaving with something entered asks first', (t) async {
    await open(t, me(['inventory.view', 'inventory.adjust']), ['pda']);
    await t.tap(find.text('Damaged and missing'));
    await t.pumpAndSettle();
    await scan(t, '6281');
    expect(find.text('Cola'), findsOneWidget);
    await t.tap(find.byType(BackButton));
    await t.pumpAndSettle();
    expect(find.textContaining('not saved'), findsOneWidget);
    await t.tap(find.text('Cancel'));
    await t.pumpAndSettle();
    expect(find.text('Cola'), findsOneWidget);
  });

  testWidgets('a scanner that types into a quantity does not change it', (t) async {
    await open(t, me(['inventory.view', 'inventory.adjust']), ['pda']);
    await t.tap(find.text('Damaged and missing'));
    await t.pumpAndSettle();
    await scan(t, '6281');
    expect(find.text('Cola'), findsOneWidget);
    final qty = find.byType(TextField).first;
    await t.enterText(qty, '6281000000014');
    await t.testTextInput.receiveAction(TextInputAction.done);
    await t.pumpAndSettle();
    expect(t.widget<TextField>(qty).controller!.text, '1');
  });

  testWidgets('Arabic and right to left', (t) async {
    lang.value = 'ar';
    await open(t, me(['inventory.view']), ['pda']);
    expect(find.text('استعلام عن منتج'), findsOneWidget);
    expect(Directionality.of(t.element(find.text('استعلام عن منتج'))), TextDirection.rtl);
  });
}
