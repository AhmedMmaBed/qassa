// Against a server (QASSA_TEST_URL): the salon adds a payment method and sells with it; a supplier delivery is recorded
// from the tablet's purchase screen (new supplier + new product, paid cash from the drawer).
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:qassa_pos/api.dart';
import 'package:qassa_pos/l10n.dart' as l10n;
import 'package:qassa_pos/receipts.dart';
import 'package:qassa_pos/screens/purchases.dart';
import 'package:qassa_pos/state.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  final url = Platform.environment['QASSA_TEST_URL'];
  testWidgets('own payment method + purchase from the tablet', (tester) async {
    HttpOverrides.global = null;
    l10n.lang.value = 'ar';
    SharedPreferences.setMockInitialValues({});
    final a = AppState(Api(url!));
    final stamp = DateTime.now().millisecondsSinceEpoch % 100000;
    late J inv;
    await tester.runAsync(() async {
      expect(await a.login(Platform.environment['QASSA_TEST_USER']!, Platform.environment['QASSA_TEST_PASS']!), isNull);
      if (a.shift == null) {
        await a.api.post('/pos/sessions', {'branch_id': a.branch!['id'], 'opening_float': '50'});
        await a.refreshShift();
      }
      await a.api.post('/pos/payment-methods', {'name_ar': 'تابي $stamp', 'name_en': 'Tabby $stamp'});
      await a.refreshSettings();
      final m = a.activePayMethods.firstWhere((x) => x['name_ar'] == 'تابي $stamp');
      final svc = a.branchServices.first;
      final staff = a.staffFor(svc['id'] as int);
      final body = {'branch_id': a.branch!['id'], 'customer_id': null, 'beneficiary_id': null, 'coupon_code': '',
        'lines': [{'service_id': svc['id'], 'qty': 1, 'discount': '0', 'staff_id': staff.isEmpty ? null : staff.first['id']}], 'tip': '0', 'tip_staff_id': null};
      final total = asJ(await a.api.post('/pos/quote', body))['total'];
      inv = asJ(await a.api.post('/pos/checkout', {...body, 'payments': [{'method': 'custom', 'method_id': m['id'], 'amount': total}]}));
    });
    final rows = invoiceRows(a, inv);
    expect(rows.any((r) => r.left.contains('تابي $stamp')), isTrue, reason: 'receipt names the method');

    await tester.binding.setSurfaceSize(const Size(1280, 1000));
    var saved = false;
    await tester.pumpWidget(MaterialApp(home: Builder(builder: (c) => Scaffold(body: Center(child: ElevatedButton(
        onPressed: () async => saved = await Navigator.push<bool>(c, MaterialPageRoute(builder: (_) => NewPurchaseScreen(app: a))) == true,
        child: const Text('go')))))));
    await tester.tap(find.text('go'));
    for (var i = 0; i < 20; i++) { await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 100))); await tester.pump(); }
    final fields = find.byType(TextField);
    await tester.enterText(fields.at(0), 'مورد التجربة $stamp');
    await tester.enterText(find.widgetWithText(TextField, 'المنتج'), 'صبغة تجربة $stamp');
    await tester.pump();
    expect(find.text('مستلزمات خدمات'), findsOneWidget); // asked what kind the new product is
    await tester.tap(find.text('مستلزمات خدمات'));
    await tester.enterText(find.widgetWithText(TextField, 'الكمية'), '6');
    await tester.enterText(find.widgetWithText(TextField, 'سعر الشراء'), '1.250');
    await tester.pump();
    expect(find.textContaining('7.500'), findsWidgets);
    await tester.tap(find.textContaining('حفظ المشتريات'));
    for (var i = 0; i < 40 && !saved; i++) { await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 200))); await tester.pump(); }
    expect(saved, isTrue);
    await tester.runAsync(() async {
      final list = asList(await a.api.get('/inventory/purchases?branch_id=${a.branch!['id']}'));
      final p = list.firstWhere((x) => x['supplier_name'] == 'مورد التجربة $stamp');
      expect(p['total'], '7.500');
      expect(asJ(p['bill'])['balance'], '0.000');
      // ignore: avoid_print
      print('sold with ${inv['payments'][0]['name_ar']} on ${inv['number']}; purchase ${p['number']} paid');
    });
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 30)); // past the message and the request timeout timers
  }, skip: url == null);
}
