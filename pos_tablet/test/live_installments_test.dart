// Against a server (QASSA_TEST_URL): a credit visit for a customer is split into 3 monthly instalments from the
// tablet, one is collected in cash, and the instalments list shows what is left.
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:qassa_pos/api.dart';
import 'package:qassa_pos/l10n.dart' as l10n;
import 'package:qassa_pos/receipts.dart';
import 'package:qassa_pos/screens/installments.dart';
import 'package:qassa_pos/state.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  final url = Platform.environment['QASSA_TEST_URL'];
  testWidgets('instalments from the tablet', (tester) async {
    HttpOverrides.global = null;
    l10n.lang.value = 'ar';
    SharedPreferences.setMockInitialValues({});
    final a = AppState(Api(url!));
    final stamp = DateTime.now().millisecondsSinceEpoch % 100000;
    late J inv;
    late String total;
    await tester.runAsync(() async {
      expect(await a.login(Platform.environment['QASSA_TEST_USER']!, Platform.environment['QASSA_TEST_PASS']!), isNull);
      if (a.shift == null) {
        await a.api.post('/pos/sessions', {'branch_id': a.branch!['id'], 'opening_float': '50'});
        await a.refreshShift();
      }
      final c = asJ(await a.api.post('/customers', {'full_name': 'عميلة أقساط $stamp', 'phone': '5${stamp.toString().padLeft(7, '0')}'}));
      final svc = a.branchServices.first;
      final staff = a.staffFor(svc['id'] as int);
      final body = {'branch_id': a.branch!['id'], 'customer_id': c['id'], 'beneficiary_id': null, 'coupon_code': '',
        'lines': [{'service_id': svc['id'], 'qty': 3, 'discount': '0', 'staff_id': staff.isEmpty ? null : staff.first['id']}], 'tip': '0', 'tip_staff_id': null};
      total = '${asJ(await a.api.post('/pos/quote', body))['total']}';
      inv = asJ(await a.api.post('/pos/checkout', {...body, 'payments': []}));   // all on credit
    });
    await tester.binding.setSurfaceSize(const Size(1280, 1000));
    await tester.pumpWidget(MaterialApp(home: Builder(builder: (c) => Scaffold(body: Center(child: ElevatedButton(
        onPressed: () => showPlan(c, a, inv), child: const Text('go')))))));
    Future<void> settle([int n = 15]) async { for (var i = 0; i < n; i++) { await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 100))); await tester.pump(); } }
    await tester.tap(find.text('go'));
    await settle();
    await tester.tap(find.text('تقسيط المتبقي'));
    await tester.pump();
    await tester.tap(find.text('3'));
    await tester.pump();
    expect(find.textContaining('القسط 3'), findsOneWidget);
    await tester.tap(find.text('حفظ التقسيط'));
    await settle(25);
    expect(find.text('قادم'), findsNWidgets(3));
    await tester.tap(find.text('تحصيل'));
    await settle(5);
    await tester.tap(find.widgetWithText(FilledButton, 'تحصيل').last);
    await settle(25);
    expect(find.text('مسدَّد'), findsOneWidget, reason: 'the first part is paid');
    await tester.runAsync(() async {
      final p = asJ(asJ(await a.api.get('/pos/invoices/${inv['id']}/installments'))['plan']);
      final items = asList(p['items']);
      expect(items.map((i) => i['status']).toList(), ['paid', 'due', 'due']);
      final list = asList(await a.api.get('/pos/installments?branch_id=${a.branch!['id']}'));
      expect(list.any((r) => r['invoice_id'] == inv['id']), isTrue);
      // ignore: avoid_print
      print('${inv['number']}: $total in 3, left ${p['left']}');
    });
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 30));
  }, skip: url == null);
}
