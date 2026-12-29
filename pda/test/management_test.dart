import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kuw1_ui/kuw1_ui.dart';
import 'package:qassa_retail/core/l10n.dart';
import 'package:qassa_retail/main.dart';
import 'package:qassa_retail/ui/kit.dart';
import 'package:qassa_retail/ui/look.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'screens_test.dart' show me, open, sent;

final owner = me(['pos.invoices.view', 'inventory.view', 'inventory.order.approve', 'cash.session.open', 'report.view.cost_profit']);
const both = {'workspaces': [
  {'code': 'owner', 'items': ['day', 'approvals', 'shifts', 'suppliers_owed', 'something_new']},
  {'code': 'inventory', 'items': ['stock_work', 'stock_history']},
]};
final summary = {
  'date': '2026-12-28', 'from': '2026-12-28', 'days': 1, 'as_of': '2026-12-28T09:00:00Z',
  'sales': {'sales': '1234.500', 'invoices': 12, 'average': '102.875', 'returns': '3.250'},
  'compare': {'today': '1234.500', 'before': '1000.000', 'week_ago': '1300.000'},
  'branches': [{'id': 1, 'name_ar': 'الرئيسي', 'name_en': 'Main', 'today': '900.000', 'before': '800.000', 'week_ago': '1.000'}, {'id': 2, 'name_ar': 'فرع باسم طويل جداً في مجمع تجاري بعيد', 'name_en': 'A branch with a very long name in a faraway mall', 'today': '334.500', 'before': '200.000', 'week_ago': '0.000'}],
  'methods': [{'method': 'cash', 'total': '500.000'}, {'method': 'knet', 'total': '734.500'}], 'items': [{'name_ar': 'كولا', 'name_en': 'Cola', 'total': '12.500'}], 'hours': [],
  'shifts': [{'id': 1, 'branch_name': 'الرئيسي', 'branch_name_en': 'Main', 'register': 'Till 1', 'cashier': 'Mona', 'opened_at': '2026-12-28T05:00:00Z', 'cash': '75.250'}],
  'stock': {'low': 3, 'out': 1}, 'suppliers_owed': {'total': '90.000', 'overdue': '10.000'},
};
J alert(int id, String kind, {bool read = false, bool settled = false}) => {
      'id': id, 'kind': kind, 'severity': 'action', 'object_id': 4, 'data': {'number': 'PR-$id'}, 'created_at': '2026-12-28T08:00:00Z', 'read': read, 'settled': settled, 'branch_name': 'الرئيسي', 'branch_name_en': 'Main'};
Map<String, dynamic> server([Map<String, dynamic> more = const {}]) => {
      '/workspaces': both, '/manage/summary': summary, '/alerts/unread': {'unread': 2}, '/inventory/payables': {'suppliers': [], 'totals': {}, 'grand_total': '0.000'}, '/auth/app-devices': {'id': 1, 'supported': true, 'devices': []},
      '/alerts': {'count': 2, 'unread': 2, 'results': [alert(1, 'approval.request'), alert(2, 'approval.order', read: true, settled: true)]}, '/alerts/read': {'unread': 1}, ...more};
typedef J = Map<String, dynamic>;
const on = ['pda', 'management_app'];

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({'host': 'shop.test'});
    lang.value = 'en';
    look.value = ThemeMode.light;
    final m = TestWidgetsFlutterBinding.ensureInitialized().defaultBinaryMessenger;
    m.setMockMethodCallHandler(const MethodChannel('qassa/device'), (_) async => 'Zebra TC21');
    m.setMockMethodCallHandler(const MethodChannel('dev.fluttercommunity.plus/package_info'), (_) async => {'appName': 'KUW1', 'packageName': 'x', 'version': '1.1.0', 'buildNumber': '2'});
  });

  testWidgets('starts in the first workspace, changes without signing out, and comes back to it', (t) async {
    final app = await open(t, owner, on, server());
    expect(find.text('Net sales'), findsOneWidget);
    expect(find.descendant(of: find.byType(NavigationBar), matching: find.text('Stock')), findsNothing); // the other workspace's
    expect(app.items, contains('something_new')); // not known here, and nothing breaks
    await t.tap(find.text('Shop'));
    await t.pumpAndSettle();
    await t.tap(find.widgetWithText(ChoiceChip, 'Stock'));
    await t.pumpAndSettle();
    await t.tap(find.text('Close'));
    await t.pumpAndSettle();
    expect(find.text('Product lookup'), findsOneWidget);
    expect(sent.where((r) => r.url.path.contains('/auth/log')), isEmpty);
    expect((await SharedPreferences.getInstance()).getString('workspace:shop.test:7:5'), 'inventory');
    await t.pumpWidget(const SizedBox());
    final again = await open(t, owner, on, server());
    expect(again.workspace, 'inventory');
  });

  testWidgets('a workspace that was taken away is not opened from memory', (t) async {
    SharedPreferences.setMockInitialValues({'host': 'shop.test', 'workspace:shop.test:7:5': 'owner'});
    final app = await open(t, owner, on, server({'/workspaces': {'workspaces': [both['workspaces']![1]]}}));
    expect(app.workspace, 'inventory');
    expect(find.text('Net sales'), findsNothing);
  });

  testWidgets('an older server: everything as it was before, no bell', (t) async {
    await open(t, owner, on, {'/manage/summary': summary});
    for (final x in ['Stock', 'Manage', 'Approvals', 'History', 'Settings']) {
      expect(find.descendant(of: find.byType(NavigationBar), matching: find.text(x)), findsOneWidget);
    }
    expect(find.byIcon(Icons.notifications_none), findsNothing);
  });

  testWidgets('notifications: counted, read when opened, leading to the decision', (t) async {
    await open(t, owner, on, server());
    expect(find.descendant(of: find.byType(Badge), matching: find.text('2')), findsOneWidget);
    await t.tap(find.byIcon(Icons.notifications_none));
    await t.pumpAndSettle();
    expect(find.text('A purchase request waits for approval'), findsOneWidget);
    expect(find.text('Settled'), findsOneWidget);
    await t.tap(find.text('A purchase request waits for approval'));
    await t.pumpAndSettle();
    expect(jsonDecode(sent.lastWhere((r) => r.url.path.endsWith('/alerts/read')).body), {'ids': [1]});
    expect(find.text('Nothing waits for your decision'), findsOneWidget);
  });

  testWidgets('a notification does not open a screen this person is not offered', (t) async {
    await open(t, owner, on, server({'/workspaces': {'workspaces': [both['workspaces']![1]]}}));
    await t.tap(find.byIcon(Icons.notifications_none));
    await t.pumpAndSettle();
    await t.tap(find.text('A purchase request waits for approval'));
    await t.pumpAndSettle();
    expect(find.text('Notifications'), findsOneWidget);
    expect(sent.where((r) => r.url.path.endsWith('/manage/approvals')), isEmpty);
  });

  testWidgets('longer periods are asked of the server, not added up here', (t) async {
    await open(t, owner, on, server());
    await t.tap(find.text('Last 7 days'));
    await t.pumpAndSettle();
    expect(sent.lastWhere((r) => r.url.path.endsWith('/manage/summary')).url.query, 'days=7');
  });

  testWidgets('a version the server refuses stops with an explanation', (t) async {
    await open(t, owner, on, server({'/auth/app-devices': {'id': 1, 'supported': false, 'min_version': '9.0.0'}}));
    expect(find.textContaining('no longer supported'), findsOneWidget);
    expect(find.text('Net sales'), findsNothing);
    final said = jsonDecode(sent.firstWhere((r) => r.url.path.endsWith('/auth/app-devices')).body) as Map;
    expect((said['app'], said['name'], said['app_version'], said['platform']), ('kuw1', 'Zebra TC21', '1.1.0+2', 'android'));
  });

  testWidgets('a lost device is signed out after a question', (t) async {
    await open(t, owner, on, server({
      '/auth/app-devices': {'id': 1, 'supported': true, 'devices': [
        {'id': 1, 'platform': 'android', 'name': 'This one', 'app_version': '1.1.0+2', 'last_seen_at': '2026-12-28T08:00:00Z', 'signed_in': true, 'current': true},
        {'id': 9, 'platform': 'android', 'name': 'Lost', 'app_version': '1.1.0+2', 'last_seen_at': '2026-12-27T08:00:00Z', 'signed_in': true, 'current': false}]},
      '/auth/app-devices/9': {},
    }));
    await t.tap(find.text('Settings'));
    await t.pumpAndSettle();
    await t.scrollUntilVisible(find.text('Devices signed in to your account'), 200, scrollable: find.byType(Scrollable).first);
    await t.ensureVisible(find.text('Devices signed in to your account'));
    await t.pumpAndSettle();
    await t.tap(find.text('Devices signed in to your account'));
    await t.pumpAndSettle();
    await t.tap(find.text('Sign it out'));
    await t.pump(const Duration(milliseconds: 500));
    expect(sent.where((r) => r.method == 'DELETE'), isEmpty);
    await t.tap(find.widgetWithText(FilledButton, 'Sign it out'));
    await t.pumpAndSettle();
    expect(sent.singleWhere((r) => r.method == 'DELETE').url.path, '/api/v1/auth/app-devices/9');
  });

  for (final code in ['ar', 'en']) {
    for (final mode in [ThemeMode.light, ThemeMode.dark]) {
      for (final size in [const Size(320, 568), const Size(800, 1280)]) {
        testWidgets('fits: $code ${mode.name} ${size.width.toInt()}, with large text', (t) async {
          lang.value = code;
          look.value = mode;
          t.platformDispatcher.textScaleFactorTestValue = 1.3;
          addTearDown(t.platformDispatcher.clearAllTestValues);
          final app = await open(t, owner, on, server());
          t.view.physicalSize = size * 2;
          await t.pumpAndSettle();
          expect(tones, mode == ThemeMode.dark ? Tones.dark : Tones.light);
          for (final tab in [tr('shiftsTab'), tr('approvals'), tr('suppliers_owed'), tr('settings')]) {
            await t.tap(find.descendant(of: find.byType(NavigationBar), matching: find.text(tab)));
            await t.pumpAndSettle();
          }
          await app.chooseWorkspace('inventory');
          await t.pumpAndSettle();
          expect(t.takeException(), isNull);
        });
      }
    }
  }

  testWidgets('changing to dark redraws what is on the screen', (t) async {
    await open(t, owner, on, server());
    look.value = ThemeMode.dark;
    await t.pumpAndSettle();
    final updated = t.widget<Text>(find.textContaining('Updated'));
    expect(updated.style!.color, Tones.dark.muted);
  });

  testWidgets('the start is over in less than a second and does not hold the app up', (t) async {
    SharedPreferences.setMockInitialValues({});
    await t.pumpWidget(const RetailApp());
    expect(find.byType(Start), findsOneWidget);
    await t.pump(const Duration(milliseconds: 10));
    await t.pump(const Duration(milliseconds: 890));
    await t.pump();
    expect(find.byKey(const Key('kuw1-start')), findsNothing);
    await t.pumpAndSettle();
    expect(find.text('Your company’s KUW1 address'), findsOneWidget);
  });
}
