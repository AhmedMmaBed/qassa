import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:qassa_retail/core/api.dart' show J;
import 'package:qassa_retail/core/l10n.dart';
import 'package:qassa_retail/manage/common.dart';
import 'package:qassa_retail/ui/look.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'screens_test.dart' show me, open, sent;

const on = ['management_app', 'appointments', 'retail_reports'];
final desk = me(['booking.view', 'booking.manage', 'customers.view', 'customers.manage', 'staff.view', 'catalog.view', 'pos.invoices.view']);
Map<String, dynamic> work(List<String> items) => {'workspaces': [{'code': 'reception', 'items': items}]};
final org = {'branches': [
  {'id': 1, 'name_ar': 'الرئيسي', 'name_en': 'Main', 'is_active': true, 'business_type': 'kids'},
  {'id': 2, 'name_ar': 'فرع باسم طويل جداً في مجمع تجاري بعيد', 'name_en': 'A branch with a very long name far away', 'is_active': true, 'business_type': 'men'}]};
J visit(int id, String status, {String who = 'Huda'}) => {
      'id': id, 'branch': 1, 'customer': 4, 'beneficiary': 9, 'walk_in_name': '', 'customer_name': who, 'beneficiary_name': 'Little Omar', 'customer_phone': '96555512345', 'status': status, 'source': 'reception',
      'starts_at': '2026-12-29T07:00:00Z', 'ends_at': '2026-12-29T07:30:00Z', 'notes': '', 'status_reason': '', 'invoice_id': null,
      'items': [{'service_id': 1, 'staff_id': 6, 'service_name_ar': 'قص شعر الأطفال', 'service_name_en': 'Children’s haircut', 'starts_at': '2026-12-29T07:00:00Z', 'ends_at': '2026-12-29T07:30:00Z'}]};
final huda = {'id': 4, 'full_name': 'Huda', 'phone': '96555512345', 'company_name': '', 'notes': 'Allergic to perfume', 'tags': ['VIP'], 'whatsapp_opt_in': true, 'marketing_opt_in': false, 'merged_into': null,
  'beneficiaries': [{'id': 8, 'full_name': 'Huda', 'relation': 'self', 'notes': ''}, {'id': 9, 'full_name': 'Little Omar', 'relation': 'child', 'birth_date': '2021-02-03', 'notes': ''}]};
final staff = [
  {'id': 6, 'full_name_ar': 'منى', 'full_name_en': 'Mona', 'phone': '555', 'is_active': true, 'branch_ids': [1], 'service_ids': [1]},
  {'id': 7, 'full_name_ar': 'نورة', 'full_name_en': 'Nora', 'phone': '', 'is_active': true, 'branch_ids': [2], 'service_ids': [1]}];
final services = [{'id': 1, 'name_ar': 'قص شعر الأطفال', 'name_en': 'Children’s haircut', 'duration_minutes': 30, 'is_active': true, 'business_type': 'kids'}, {'id': 2, 'name_ar': 'حلاقة', 'name_en': 'Shave', 'duration_minutes': 15, 'is_active': true, 'business_type': 'men'}];
final bill = {
  'id': 31, 'number': 'INV-31', 'branch': 1, 'customer': 4, 'customer_name': 'Huda', 'customer_phone': '96555512345', 'issued_by_name': 'Sara', 'issued_at': '2026-12-29T08:00:00Z', 'business_date': '2026-12-29',
  'subtotal': '12.000', 'discount_total': '2.000', 'total': '10.000', 'tax_total': '0.000', 'tip': '0.500', 'note': '', 'offline_ref': '', 'is_credit': true,
  'state': {'paid': '4.500', 'credited': '1.000', 'balance': '5.000', 'refundable': '4.500'},
  'lines': [{'id': 1, 'name_ar': 'قص', 'name_en': 'Cut', 'quantity': '1', 'unit_name': '', 'unit_price': '12.000', 'discount': '2.000', 'line_total': '10.000', 'returned': '1.000', 'staff_name_ar': 'منى', 'staff_name_en': 'Mona'}],
  'payments': [{'id': 1, 'direction': 'in', 'method': 'knet', 'amount': '5.500', 'received_at': '2026-12-29T08:00:00Z'}, {'id': 2, 'direction': 'out', 'method': 'cash', 'amount': '1.000', 'received_at': '2026-12-29T09:00:00Z'}],
  'credit_notes': [{'id': 1, 'number': 'CN-1', 'reason': 'Not happy', 'total': '1.000', 'issued_at': '2026-12-29T09:00:00Z'}]};
Map<String, dynamic> server(List<String> items, [Map<String, dynamic> more = const {}]) => {
      '/workspaces': work(items), '/org': org, '/booking/appointments': [visit(1, 'booked'), visit(2, 'arrived', who: 'Reem'), visit(3, 'completed', who: 'Amal')], '/booking/appointments/1/status': visit(1, 'arrived'),
      '/customers': [huda], '/customers/4': huda, '/customers/4/wallet': {'points': 120, 'packages': [], 'history': []}, '/staff': staff, '/catalog/services': services, '/pos/invoices': [bill, {...bill, 'id': 32, 'number': 'INV-32', 'customer': 77}], '/pos/invoices/31': bill, ...more};

/// The screens at the narrowest phone, in both languages and dark: nothing may run over.
Future<void> everywhere(WidgetTester t, J who, Map<String, dynamic> s, [Future<void> Function()? inside, List<String> features = on]) async {
  for (final (l, m) in [('ar', ThemeMode.dark), ('en', ThemeMode.light)]) {
    lang.value = l;
    look.value = m;
    await t.pumpWidget(const SizedBox());
    await open(t, who, features, s);
    expect(t.takeException(), isNull);
    if (inside != null) await inside();
    expect(t.takeException(), isNull);
  }
}

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({'host': 'shop.test'});
    lang.value = 'en';
    look.value = ThemeMode.light;
    final m = TestWidgetsFlutterBinding.ensureInitialized().defaultBinaryMessenger;
    m.setMockMethodCallHandler(const MethodChannel('qassa/device'), (_) async => 'Phone');
    m.setMockMethodCallHandler(const MethodChannel('dev.fluttercommunity.plus/package_info'), (_) async => {'appName': 'KUW1', 'packageName': 'x', 'version': '1.2.0', 'buildNumber': '3'});
  });

  testWidgets('more than five screens: four at the bottom, the rest behind More, and back again', (t) async {
    await open(t, desk, on, server(['appointments', 'customers', 'invoices', 'reports', 'team', 'ratings', 'day']));
    expect(find.byType(NavigationDestination), findsNWidgets(5));
    expect(find.text('Ratings'), findsNothing);
    await t.tap(find.text('More'));
    await t.pumpAndSettle();
    await t.tap(find.text('Staff'));
    await t.pumpAndSettle();
    expect(find.text('Mona'), findsOneWidget);
    expect(find.text('Nora'), findsNothing); // the other branch's
    await t.binding.handlePopRoute();
    await t.pumpAndSettle();
    expect(find.text('Ratings'), findsOneWidget);
    await t.binding.handlePopRoute();
    await t.pumpAndSettle();
    expect(find.text('Little Omar (Huda)'), findsOneWidget);
  });

  testWidgets('a visit moves on with one touch; ending one asks why', (t) async {
    await open(t, desk, on, server(['appointments']));
    expect(find.text('Children’s haircut · Mona'), findsWidgets);
    expect(find.textContaining('10:00 – 10:30'), findsWidgets); // Kuwait, not the device
    await t.tap(find.text('Arrived').first);
    await t.pumpAndSettle();
    var p = sent.lastWhere((r) => r.method == 'POST');
    expect((p.url.path, jsonDecode(p.body)['status']), ('/api/v1/booking/appointments/1/status', 'arrived'));
    sent.clear();
    await t.tap(find.byIcon(Icons.more_vert).first);
    await t.pumpAndSettle();
    await t.tap(find.text('No-show').last);
    await t.pumpAndSettle();
    expect(sent.where((r) => r.method == 'POST'), isEmpty);
    await t.enterText(find.byType(TextField).last, 'Did not answer');
    await t.pump();
    await t.tap(find.text('Confirm'));
    await t.pumpAndSettle();
    p = sent.lastWhere((r) => r.method == 'POST');
    expect(jsonDecode(p.body), {'status': 'no_show', 'reason': 'Did not answer'});
    await t.tap(find.text('Queue'));
    await t.pumpAndSettle();
    expect(find.textContaining('(Reem)'), findsOneWidget);
    expect(find.textContaining('(Huda)'), findsNothing);
  });

  testWidgets('who may only look gets no buttons', (t) async {
    await open(t, me(['booking.view']), on, server(['appointments']));
    expect(find.textContaining('(Huda)'), findsOneWidget);
    expect(find.text('Arrived'), findsNothing);
    expect(find.byType(FloatingActionButton), findsNothing);
    expect(sent.where((r) => r.url.path.endsWith('/staff')), isEmpty); // not even asked for
  });

  testWidgets('a new booking sends the branch, Kuwait’s time, the child and one key', (t) async {
    await open(t, desk, on, server(['appointments']));
    await t.tap(find.text('New appointment'));
    await t.pumpAndSettle();
    await t.tap(find.text('Choose a customer'));
    await t.pumpAndSettle();
    await t.tap(find.text('Huda'));
    await t.pumpAndSettle();
    expect(find.textContaining('Little Omar'), findsOneWidget); // the child first
    await t.tap(find.text('Service'));
    await t.pumpAndSettle();
    expect(find.textContaining('Shave'), findsNothing); // another kind of branch
    await t.tap(find.textContaining('haircut').last);
    await t.pumpAndSettle();
    expect(find.text('Mona'), findsOneWidget); // the only one who can
    await t.scrollUntilVisible(find.text('Save'), 200, scrollable: find.byType(Scrollable).last);
    await t.tap(find.text('Save'));
    await t.pumpAndSettle();
    final p = sent.lastWhere((r) => r.method == 'POST'), b = jsonDecode(p.body) as Map;
    expect((b['branch_id'], b['customer_id'], b['beneficiary_id'], b['source']), (1, 4, 9, 'reception'));
    expect(b['starts_at'], '${iso(shopToday())}T10:00:00+03:00');
    expect(b['items'], [{'service_id': 1, 'staff_id': 6}]);
    expect(p.headers['Idempotency-Key'], isNotEmpty);
  });

  testWidgets('a customer’s file: the parts allowed, and only their own invoices', (t) async {
    await open(t, desk, on, server(['customers']));
    await t.tap(find.text('Huda'));
    await t.pumpAndSettle();
    expect(find.text('Allergic to perfume'), findsOneWidget);
    expect(find.textContaining('Owes'), findsNothing);
    await t.scrollUntilVisible(find.textContaining('INV-31'), 200, scrollable: find.byType(Scrollable).last);
    expect(find.textContaining('INV-32'), findsNothing); // found by the same number, someone else's
    expect(sent.where((r) => r.url.path.endsWith('/account')), isEmpty);
    final kept = (await SharedPreferences.getInstance()).getKeys().map((k) => '${SharedPreferences.getInstance()}$k').join();
    expect(kept.contains('customers'), isFalse); // nothing about them stays on the device
  });

  testWidgets('an invoice tells what was paid, returned and is left', (t) async {
    await open(t, desk, on, server(['invoices']));
    await t.tap(find.textContaining('INV-31'));
    await t.pumpAndSettle();
    await t.scrollUntilVisible(find.textContaining('CN-1'), 200, scrollable: find.byType(Scrollable).last);
    expect(find.textContaining('5.000'), findsWidgets);
    expect(find.textContaining('-1.000'), findsOneWidget);
    expect(find.textContaining('Refund · Cash'), findsOneWidget);
    expect(sent.every((r) => r.method == 'GET' || r.url.path.contains('app-devices')), isTrue);
  });

  final report = {'code': 'sales_daily', 'columns': [{'key': 'name', 'type': 'name', 'ar': 'المنتج', 'en': 'Product'}, {'key': 'qty', 'type': 'qty', 'ar': 'الكمية', 'en': 'Quantity'}, {'key': 'net', 'type': 'money', 'ar': 'صافي المبيعات', 'en': 'Net sales'}],
    'rows': [{'name': ['منتج باسم طويل جداً جداً لا يكفيه سطر واحد', 'A product whose name is far too long for one line of a phone'], 'qty': '3', 'net': '12345.250'}], 'totals': {'net': '12345.250'}, 'facts': [], 'count': 1, 'page': 1, 'pages': 1, 'sortable': true};
  testWidgets('a shop’s report as cards and as a table, sorted by the server', (t) async {
    final s = server(['reports'], {'/reports/retail': [{'code': 'sales_daily', 'group': 'sales', 'ar': 'المبيعات', 'en': 'Daily sales', 'note_ar': '', 'note_en': '', 'filters': ['period', 'branch']}], '/reports/retail/sales_daily': report});
    await open(t, desk, on, s);
    await t.tap(find.text('Daily sales'));
    await t.pumpAndSettle();
    expect(find.textContaining('12,345.250'), findsWidgets);
    await t.tap(find.text('Table'));
    await t.pumpAndSettle();
    final head = find.descendant(of: find.byType(DataTable).last, matching: find.text('Net sales'));
    await t.ensureVisible(head);
    await t.pumpAndSettle();
    await t.tap(head);
    await t.pumpAndSettle();
    expect(sent.last.url.queryParameters['sort'], '-net');
    expect(find.text('Net sales ↓'), findsOneWidget);
  });

  final sales = {'from': '2026-12-01', 'to': '2026-12-29', 'stats': {'sales': '900.000', 'invoices': 9, 'average': '100.000', 'discounts': '1.000', 'returns': '0.000', 'tips': '0.000', 'customers': 4, 'gift_cards': '0.000'},
    'days': [{'date': '2026-12-01', 'total': '100.000'}, {'date': '2026-12-02', 'total': '800.000'}, {'date': '2026-12-03', 'total': '-5.000'}], 'items': [], 'staff': [], 'methods': [{'method': 'cash', 'name_ar': '', 'name_en': '', 'total': '900.000'}], 'hours': [{'hour': 9, 'invoices': 9}]};
  testWidgets('the sales report shows profit only when the server sends it', (t) async {
    final s = server(['reports'], {'/reports/sales': sales, '/reports/retail': []});
    await open(t, desk, on, s);
    await t.tap(find.text('Sales report'));
    await t.pumpAndSettle();
    expect(find.textContaining('2026-12-02'), findsOneWidget); // the best day until one is touched
    expect(find.text('Profit in the books'), findsNothing);
    await t.pumpWidget(const SizedBox());
    await open(t, desk, on, {...s, '/reports/sales': {...sales, 'profit': {'revenue': '1.000', 'cogs': '1.000', 'gross': '0.000', 'commissions': '0.000', 'expenses': '0.000', 'net': '0.000'}, 'money': {'received': '3.000', 'refunded': '0.000'}, 'deferred': {'packages_balance': '7.000', 'deposits_balance': '0.000'}}});
    await t.tap(find.text('Sales report'));
    await t.pumpAndSettle();
    await t.scrollUntilVisible(find.text('Paid, not delivered yet'), 300, scrollable: find.byType(Scrollable).last);
    expect(find.text('Money refunded'), findsOneWidget);
  });

  final mine = {'today': '2026-12-29', 'date': '2026-12-29', 'name_ar': 'منى', 'name_en': 'Mona', 'hours': [for (var d = 0; d < 7; d++) {'weekday': d, 'starts_at': '10:00', 'ends_at': '22:00', 'branch_name': 'الرئيسي', 'branch_name_en': 'Main'}],
    'time_off': [{'starts_at': '2027-01-02T21:00:00Z', 'ends_at': '2027-01-04T21:00:00Z', 'reason': ''}], 'commission': null,
    'appointments': [{'id': 1, 'starts_at': '2026-12-29T07:00:00Z', 'ends_at': '2026-12-29T07:30:00Z', 'service_name_ar': 'قص', 'service_name_en': 'Cut', 'who': 'Little Omar', 'status': 'booked', 'branch_name': 'الرئيسي', 'branch_name_en': 'Main'}]};
  testWidgets('an employee’s own page sends no name, and shows a commission only when allowed', (t) async {
    await open(t, me([]), on, server(['my_work'], {'/staff/me': mine}));
    expect(find.textContaining('Little Omar'), findsOneWidget);
    expect(find.text('My commission'), findsNothing);
    expect(sent.lastWhere((r) => r.url.path.endsWith('/staff/me')).url.queryParameters.keys, ['date']);
    await t.scrollUntilVisible(find.textContaining('2027-01-03 – 2027-01-04'), 200, scrollable: find.byType(Scrollable).last); // whole days, the last one included
  });

  final ratings = {'sent': 10, 'rated': 2, 'average': 3.5, 'low': 1, 'distribution': {'1': 0, '2': 1, '3': 0, '4': 0, '5': 1}, 'items': [
    {'id': 1, 'rating': 5, 'comment': '', 'rated_at': '2026-12-29T07:00:00Z', 'customer': 'Huda', 'phone': '96555512345', 'branch_ar': 'الرئيسي', 'branch_en': 'Main', 'invoice': 'INV-31'},
    {'id': 2, 'rating': 2, 'comment': 'Waited long', 'rated_at': '2026-12-29T07:00:00Z', 'customer': 'A customer with a very long name indeed', 'phone': '96555512345', 'branch_ar': 'الرئيسي', 'branch_en': 'Main', 'invoice': 'INV-32'}]};
  testWidgets('ratings, and the low ones alone', (t) async {
    await open(t, desk, on, server(['ratings'], {'/feedback': ratings}));
    await t.tap(find.text('3 or less (1)'));
    await t.pumpAndSettle();
    expect(find.text('Huda'), findsNothing);
    expect(find.textContaining('Waited long'), findsOneWidget);
  });

  final boss = me(['staff.view', 'staff.manage', 'users.manage', 'commission.view.all']);
  final team = server(['team'], {
    '/commissions': [{'staff_id': 6, 'name_ar': 'منى', 'name_en': 'Mona', 'rate': '10', 'balance': '40.500', 'month': '12.250', 'recent': [{'kind': 'accrual', 'amount': '1.250', 'reference': 'INV-31', 'created_at': '2026-12-29T07:00:00Z'}]}],
    '/staff/6/schedule': {'hours': [{'branch_id': 1, 'weekday': 5, 'starts_at': '10:00', 'ends_at': '22:00'}], 'time_off': []}, '/staff/tips': [{'staff_id': 6, 'owed': '3.000'}],
    '/staff/6/login': {'user_id': null, 'choices': [{'user_id': 5, 'name': 'Sara', 'email': 'sara@shop.test'}]}});
  testWidgets('a person: this month apart from what was never paid out, and their login', (t) async {
    await open(t, boss, on, team);
    await t.tap(find.text('Mona'));
    await t.pumpAndSettle();
    expect(find.textContaining('40.500'), findsOneWidget);
    expect(find.textContaining('12.250'), findsOneWidget);
    await t.scrollUntilVisible(find.text('Not tied to a login'), 200, scrollable: find.byType(Scrollable).last);
    await t.tap(find.text('Not tied to a login'));
    await t.pumpAndSettle();
    await t.tap(find.text('Sara'));
    await t.pumpAndSettle();
    final p = sent.lastWhere((r) => r.method == 'PUT');
    expect((p.url.path, jsonDecode(p.body)['user_id']), ('/api/v1/staff/6/login', 5));
  });

  testWidgets('narrow phone, both languages, light and dark', (t) async {
    Future<void> tapFirst(Finder f) async {
      await t.tap(f.first);
      await t.pumpAndSettle();
    }

    await everywhere(t, desk, server(['appointments', 'customers', 'invoices', 'reports', 'team', 'ratings', 'day']), () => tapFirst(find.byIcon(Icons.menu)));
    await everywhere(t, desk, server(['appointments']), () => tapFirst(find.byType(FloatingActionButton)));
    await everywhere(t, desk, server(['customers']), () => tapFirst(find.byType(ListTile)));
    await everywhere(t, desk, server(['invoices']), () => tapFirst(find.textContaining('INV-31')));
    await everywhere(t, desk, server(['reports'], {'/reports/sales': sales, '/reports/retail': []}), () => tapFirst(find.byIcon(Icons.insights)));
    await everywhere(t, desk, server(['ratings'], {'/feedback': ratings}));
    await everywhere(t, boss, team, () => tapFirst(find.byType(ListTile)));
    await everywhere(t, me([]), server(['my_work'], {'/staff/me': {...mine, 'commission': {'month': '1.000', 'balance': '2.000', 'recent': []}}}));
  });

  testWidgets('no connection and no permission are told, with a way to try again', (t) async {
    await open(t, desk, on, server(['customers'], {'/customers': 403}));
    expect(find.text(tr('retry')), findsOneWidget);
  });
}
