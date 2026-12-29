// The tablet's return screen against a server (QASSA_TEST_URL): sell, return everything, check the credit note.
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:qassa_pos/api.dart';
import 'package:qassa_pos/l10n.dart' as l10n;
import 'package:qassa_pos/receipts.dart';
import 'package:qassa_pos/screens/return.dart';
import 'package:qassa_pos/state.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  final url = Platform.environment['QASSA_TEST_URL'];
  testWidgets('return from the tablet', (tester) async {
    HttpOverrides.global = null; // this test talks to a real server
    l10n.lang.value = 'ar';
    SharedPreferences.setMockInitialValues({});
    final a = AppState(Api(url!));
    late J inv;
    await tester.runAsync(() async {
      expect(await a.login(Platform.environment['QASSA_TEST_USER']!, Platform.environment['QASSA_TEST_PASS']!), isNull);
      if (a.shift == null) {
        await a.api.post('/pos/sessions', {'branch_id': a.branch!['id'], 'opening_float': '0'});
        await a.refreshShift();
      }
      final svc = a.branchServices.first;
      final staff = a.staffFor(svc['id'] as int);
      final body = {'branch_id': a.branch!['id'], 'customer_id': null, 'beneficiary_id': null, 'coupon_code': '',
        'lines': [{'service_id': svc['id'], 'qty': 1, 'discount': '0', 'staff_id': staff.isEmpty ? null : staff.first['id']}],
        'tip': '0', 'tip_staff_id': null};
      final total = asJ(await a.api.post('/pos/quote', body))['total'];
      inv = asJ(await a.api.post('/pos/checkout', {...body, 'payments': [{'method': 'cash', 'amount': total}]}));
    });
    J? result;
    await tester.binding.setSurfaceSize(const Size(1280, 900));
    await tester.pumpWidget(MaterialApp(home: Builder(builder: (c) => Scaffold(body: Center(child: ElevatedButton(
        onPressed: () async => result = await showReturn(c, a, inv), child: const Text('go')))))));
    await tester.tap(find.text('go'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('إرجاع الكل'));
    await tester.pump();
    expect(find.textContaining(kd(fils('${inv['total']}'))), findsWidgets);
    await tester.enterText(find.widgetWithText(TextField, 'السبب'), 'تجربة مرتجع');
    await tester.tap(find.text('تأكيد المرتجع'));
    for (var i = 0; i < 40 && find.textContaining('تم المرتجع').evaluate().isEmpty; i++) {
      await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 200)));
      await tester.pump();
    }
    expect(find.textContaining('تم المرتجع'), findsOneWidget);
    await tester.tap(find.text('تم'));
    await tester.pumpAndSettle();
    expect(result, isNotNull);
    final cn = asList(result!['credit_notes']).last;
    expect(cn['total'], inv['total']);
    expect(asJ(result!['state'])['balance'], '0.000');
    final slip = returnRows(a, result!, cn, [('x', '4.000')], {'method': 'cash', 'amount': '4.000'});
    expect(slip.any((r) => r.text == 'إيصال مرتجع'), isTrue);
    // the invoice receipt now lists the return
    expect(invoiceRows(a, result!).any((r) => r.left.startsWith('مرتجع')), isTrue);
    // ignore: avoid_print
    print('return ${cn['number']} on ${inv['number']}');
    await tester.pump(const Duration(seconds: 20)); // the kept-open connection's own timer
  }, skip: url == null);
}
