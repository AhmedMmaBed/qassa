// Against a server (QASSA_TEST_URL) with a salon in training: the till says so and prints it on the receipt; once the
// owner goes live, the till stops saying it without signing in again.
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:package_info_plus/package_info_plus.dart';
import 'package:qassa_pos/api.dart';
import 'package:qassa_pos/l10n.dart' as l10n;
import 'package:qassa_pos/receipts.dart';
import 'package:qassa_pos/screens/home.dart';
import 'package:qassa_pos/state.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  final url = Platform.environment['QASSA_TRAINING_URL'];
  testWidgets('training shows until the salon goes live', (tester) async {
    HttpOverrides.global = null;
    l10n.lang.value = 'ar';
    SharedPreferences.setMockInitialValues({});
    PackageInfo.setMockInitialValues(appName: 'Qassa POS', packageName: 'x', version: '99.0.0', buildNumber: '9999', buildSignature: '');
    final a = AppState(Api(url!));
    final pass = Platform.environment['QASSA_TEST_PASS']!;
    late J inv;
    await tester.runAsync(() async {
      expect(await a.login(Platform.environment['QASSA_TEST_USER']!, pass), isNull);
      expect(a.training, isTrue);
      if (a.shift == null) await a.api.post('/pos/sessions', {'branch_id': a.branch!['id'], 'opening_float': '50'});
      final svc = a.branchServices.first;
      final body = {'branch_id': a.branch!['id'], 'customer_id': null, 'beneficiary_id': null, 'coupon_code': '',
        'lines': [{'service_id': svc['id'], 'qty': 1, 'discount': '0', 'staff_id': a.staffFor(svc['id'] as int).first['id']}], 'tip': '0', 'tip_staff_id': null};
      final total = asJ(await a.api.post('/pos/quote', body))['total'];
      inv = asJ(await a.api.post('/pos/checkout', {...body, 'payments': [{'method': 'cash', 'amount': total}]}));
    });
    expect(invoiceRows(a, inv).any((r) => r.text == l10n.tr('trainingReceipt')), isTrue);
    await tester.binding.setSurfaceSize(const Size(1180, 800));
    await tester.pumpWidget(MaterialApp(home: Home(app: a, onSignedOut: () {}, onChangeSalon: () {}, onLock: () {})));
    await tester.pump(const Duration(milliseconds: 200));
    expect(find.text(l10n.tr('trainingBanner')), findsOneWidget);
    await tester.runAsync(() async {
      await a.api.post('/training/go-live', {'password': pass});
      await a.refreshSettings();
    });
    await tester.pump(const Duration(milliseconds: 200));
    expect(a.training, isFalse);
    expect(find.text(l10n.tr('trainingBanner')), findsNothing);
    expect(invoiceRows(a, inv).any((r) => r.text == l10n.tr('trainingReceipt')), isFalse);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 30));
  }, skip: url == null);
}
