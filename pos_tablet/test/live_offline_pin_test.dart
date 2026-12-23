// Offline receipts signed on the tablet are accepted by the server, and a cashier signs in with a PIN.
// Runs against a server (QASSA_TEST_URL); skipped without it.
import 'dart:io';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:qassa_pos/api.dart';
import 'package:qassa_pos/state.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  final url = Platform.environment['QASSA_TEST_URL'];
  test('offline receipt syncs; PIN sign-in works', () async {
    SharedPreferences.setMockInitialValues({});
    FlutterSecureStorage.setMockInitialValues({});   // the tablet's keystore: not there outside a device
    final a = AppState(Api(url!));
    expect(await a.login(Platform.environment['QASSA_TEST_USER']!, Platform.environment['QASSA_TEST_PASS']!), isNull);
    expect(a.api.device, isNotNull); // registered on sign-in
    if (a.shift == null) {
      await a.api.post('/pos/sessions', {'branch_id': a.branch!['id'], 'opening_float': '0'});
      await a.refreshShift();
    }
    final svc = a.branchServices.first;
    final staff = a.staffFor(svc['id'] as int);
    final body = {'branch_id': a.branch!['id'], 'customer_id': null, 'beneficiary_id': null, 'coupon_code': '',
      'lines': [{'service_id': svc['id'], 'qty': 1, 'discount': '0', 'staff_id': staff.isEmpty ? null : staff.first['id'], 'unit_price': svc['current_price']}],
      'tip': '0', 'tip_staff_id': null, 'payments': [{'method': 'cash', 'amount': svc['current_price']}], 'name': 'عربي "quoted"'};
    final p = await a.store.add(body, '${svc['current_price']}');
    expect((await a.store.queue()).length, 1);
    await a.syncNow();
    expect(a.pending, 0);
    expect(await a.store.failedCount(), 0);
    final sales = await a.api.get('/pos/offline/sales');
    final mine = (sales as List).firstWhere((x) => x['uuid'] == p['uuid']);
    print('offline sale ${mine['ref']} ${mine['status']} ${mine['flags']} ${mine['error']}');
    expect(mine['status'], isNot('conflict'));

    final name = a.me!['full_name'];
    await a.setPin('4321');
    final dev = a.api.device;
    await a.logout();
    a.api.device = dev;
    final list = await a.pinStaff();
    final me = list.firstWhere((m) => m['name'] == name);   // the owner: a manager may use a PIN too
    await a.pinLogin(me['id'] as int, '4321');
    expect(a.can('pos.sell') && a.can('pos.return'), isTrue);
    expect(a.can('org.manage') || a.can('users.manage') || a.can('accounting.view'), isFalse, reason: 'a PIN only runs the till');
    print('PIN ok as ${a.me!['email']}');
  }, skip: url == null ? 'set QASSA_TEST_URL' : false);
}
