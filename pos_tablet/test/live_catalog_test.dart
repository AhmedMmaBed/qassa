// Against a server (QASSA_TEST_URL): someone added on the dashboard while the till is open shows for their service
// without signing in again; and a return can be started from the invoices list, found by searching.
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:qassa_pos/api.dart';
import 'package:qassa_pos/l10n.dart' as l10n;
import 'package:qassa_pos/screens/invoices.dart';
import 'package:qassa_pos/screens/return.dart';
import 'package:qassa_pos/state.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  final url = Platform.environment['QASSA_TEST_URL'];
  testWidgets('new staff reach an open till; return from the list', (tester) async {
    HttpOverrides.global = null;
    l10n.lang.value = 'ar';
    SharedPreferences.setMockInitialValues({});
    final a = AppState(Api(url!));
    final stamp = DateTime.now().microsecondsSinceEpoch % 1000000;
    late J inv;
    await tester.runAsync(() async {
      expect(await a.login(Platform.environment['QASSA_TEST_USER']!, Platform.environment['QASSA_TEST_PASS']!), isNull);
      final svc = a.branchServices.first;
      final before = a.staffFor(svc['id'] as int).length;
      await a.api.post('/staff', {'full_name_ar': 'موظف $stamp', 'full_name_en': '', 'phone': '', 'commission_percent': '0', 'is_active': true,
        'branch_ids': [a.branch!['id']], 'service_ids': [svc['id']]});
      expect(a.staffFor(svc['id'] as int).length, before, reason: 'the old behaviour: the till has not heard yet');
      expect(await a.refreshCatalog(), isTrue);
      final now = a.staffFor(svc['id'] as int);
      expect(now.any((p) => p['full_name_ar'] == 'موظف $stamp'), isTrue);
      if (a.shift == null) await a.api.post('/pos/sessions', {'branch_id': a.branch!['id'], 'opening_float': '50'});
      final body = {'branch_id': a.branch!['id'], 'customer_id': null, 'beneficiary_id': null, 'coupon_code': '',
        'lines': [{'service_id': svc['id'], 'qty': 1, 'discount': '0', 'staff_id': now.last['id']}], 'tip': '0', 'tip_staff_id': null};
      final total = asJ(await a.api.post('/pos/quote', body))['total'];
      inv = asJ(await a.api.post('/pos/checkout', {...body, 'payments': [{'method': 'cash', 'amount': total}]}));
    });
    Future<void> settle() async {
      for (var i = 0; i < 15; i++) { await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 100))); await tester.pump(const Duration(milliseconds: 100)); }
    }
    await tester.binding.setSurfaceSize(const Size(1180, 800));
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: InvoicesScreen(app: a))));
    await settle();
    await tester.enterText(find.byType(TextField), '${inv['number']}');
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await settle();
    expect(find.textContaining('${inv['number']}'), findsWidgets);
    await tester.tap(find.widgetWithText(OutlinedButton, 'مرتجع').first);
    await settle();
    expect(find.byType(ReturnScreen), findsOneWidget);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 30));
  }, skip: url == null);
}
