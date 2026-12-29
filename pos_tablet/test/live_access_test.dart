// Against a server (QASSA_TEST_URL): a permission given on the dashboard shows at the till with the refresh button, without
// signing in again, and the person stays on the tab they were using.
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:package_info_plus/package_info_plus.dart';
import 'package:qassa_pos/api.dart';
import 'package:qassa_pos/l10n.dart' as l10n;
import 'package:qassa_pos/screens/home.dart';
import 'package:qassa_pos/screens/pos.dart';
import 'package:qassa_pos/state.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  final url = Platform.environment['QASSA_TEST_URL'];
  final cashier = Platform.environment['QASSA_TEST_CASHIER'];
  testWidgets('a changed permission reaches the till without signing in again', (tester) async {
    HttpOverrides.global = null;
    l10n.lang.value = 'ar';
    SharedPreferences.setMockInitialValues({});
    FlutterSecureStorage.setMockInitialValues({});
    PackageInfo.setMockInitialValues(appName: 'Qassa POS', packageName: 'x', version: '99.0.0', buildNumber: '9999', buildSignature: '');
    final pass = Platform.environment['QASSA_TEST_PASS']!;
    final owner = Api(url!), a = AppState(Api(url));
    late int id;
    late List<String> all;
    Future<void> allow(bool buys) => owner.patch('/users/$id', {'permissions': [for (final p in all) if (buys || p != 'inventory.purchase') p]});
    await tester.runAsync(() async {
      final o = asJ(await owner.post('/auth/login', {'email': Platform.environment['QASSA_TEST_USER']!, 'password': pass}));
      owner.tenantId = asList(o['memberships']).first['tenant_id'] as int;
      expect(await a.login(cashier!, pass), isNull);
      all = {...(a.membership!['permissions'] as List).cast<String>(), 'inventory.purchase'}.toList();
      final users = await owner.get('/users');
      id = asList(users is List ? users : (users as Map)['users']).firstWhere((u) => '${u['email']}' == cashier)['id'] as int;
      await allow(false);
      expect(await a.refreshAll(), isTrue);
    });
    await tester.binding.setSurfaceSize(const Size(1180, 800));
    await tester.pumpWidget(MaterialApp(home: Home(app: a, onSignedOut: () {}, onChangeSalon: () {}, onLock: () {})));
    await tester.pump(const Duration(milliseconds: 200));
    Finder tab(String k) => find.descendant(of: find.byType(NavigationRail), matching: find.text(l10n.tr(k)));
    int selected() => tester.widget<NavigationRail>(find.byType(NavigationRail)).selectedIndex!;
    int count() => tester.widget<NavigationRail>(find.byType(NavigationRail)).destinations.length;
    expect(tab('purchases'), findsNothing);
    final pos = tester.state(find.byType(PosScreen, skipOffstage: false)); // holds the sale in progress
    await tester.tap(tab('settings'));
    await tester.pump(const Duration(milliseconds: 300));

    await tester.runAsync(() => allow(true));
    await tester.tap(find.byTooltip(l10n.tr('refreshData')));
    for (var i = 0; i < 40 && tab('purchases').evaluate().isEmpty; i++) {
      await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 100)));
      await tester.pump();
    }
    expect(tab('purchases'), findsOneWidget);
    expect(selected(), count() - 1, reason: 'still on Settings');
    expect(tester.state(find.byType(PosScreen, skipOffstage: false)), same(pos), reason: 'the sale in progress is kept');

    await tester.runAsync(() async { await allow(false); await a.refreshAccess(); });
    await tester.pump();
    expect(tab('purchases'), findsNothing);
    expect(selected(), count() - 1);
    await tester.runAsync(() => allow(true));
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(minutes: 3)); // let the request timeouts run out
  }, skip: url == null || cashier == null);
}
