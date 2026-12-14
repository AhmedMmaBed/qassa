// Runs the till's real API calls against a server (QASSA_TEST_URL, e.g. http://localhost:8000); skipped without it.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:qassa_pos/api.dart';
import 'package:qassa_pos/receipts.dart';
import 'package:qassa_pos/state.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  final url = Platform.environment['QASSA_TEST_URL'];
  test('sign in, open shift, sell with an open price, close the shift, read the report', () async {
    SharedPreferences.setMockInitialValues({});
    final a = AppState(Api(url!));
    expect(await a.login(Platform.environment['QASSA_TEST_USER']!, Platform.environment['QASSA_TEST_PASS']!), isNull);
    expect(a.branch, isNotNull);
    expect(a.branchServices, isNotEmpty);
    if (a.shift != null) {
      await a.api.post('/pos/sessions/${a.shift!['id']}/close', {'counted_cash': a.shift!['expected_now'] ?? '0', 'denominations': {}, 'notes': 'test'});
    }
    await a.api.post('/pos/sessions', {'branch_id': a.branch!['id'], 'opening_float': '0'});
    await a.refreshShift();
    expect(a.shift, isNotNull);
    final svc = a.branchServices.firstWhere((s) => s['open_price'] == true, orElse: () => a.branchServices.first);
    final staff = a.staffFor(svc['id'] as int);
    final line = {'service_id': svc['id'], 'qty': 1, 'discount': '0', 'staff_id': staff.isEmpty ? null : staff.first['id'],
      if (svc['open_price'] == true) 'unit_price': '7.250'};
    final q = asJ(await a.api.post('/pos/quote', {'branch_id': a.branch!['id'], 'lines': [line]}));
    final inv = asJ(await a.api.post('/pos/checkout', {'branch_id': a.branch!['id'], 'lines': [line],
      'payments': [{'method': 'knet', 'amount': q['total'], 'reference': 'T1'}], 'expected_total': q['total']}));
    expect(inv['total'], q['total']);
    final rows = invoiceRows(a, inv);
    expect(rows.any((r) => r.right.contains(q['total'] as String)), isTrue);
    final sid = a.shift!['id'];
    await a.api.post('/pos/sessions/$sid/close', {'denominations': {}, 'notes': ''});   // knet only: nothing to count
    final rep = asJ(await a.api.get('/pos/sessions/$sid/report'));
    expect(rep['invoices'], 1);
    expect(shiftRows(a, rep).length, greaterThan(10));
    print('OK ${inv['number']} ${inv['total']} ${svc['name_ar']} open=${svc['open_price']}');
  }, skip: url == null ? 'set QASSA_TEST_URL' : false);
}
