import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:qassa_retail/core/api.dart' show J;
import 'package:qassa_retail/core/l10n.dart';
import 'package:qassa_retail/money/buying.dart' show cost;
import 'package:qassa_retail/money/entry.dart';
import 'package:qassa_retail/ui/look.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'daily_test.dart' show everywhere;
import 'screens_test.dart' show me, open, sent;

const on = ['management_app', 'retail_accounting', 'purchase_orders', 'product_catalogue'];
final books = me(['accounting.view', 'accounting.journal.post', 'accounting.journal.reverse', 'cash.variance.approve', 'inventory.purchase', 'inventory.order', 'inventory.order.approve', 'report.view.cost_profit']);
final reader = me(['accounting.view']);
const long = 'اسم طويل جداً لا يكفيه سطر واحد في شاشة هاتف صغير';
J acc(int id, String code, String en, [J more = const {}]) => {'account_id': id, 'code': code, 'name_ar': long, 'name_en': en, ...more};
J expense(int id, String from, {bool gone = false}) => {
      'id': id, 'branch': 1, 'expense_date': '2026-12-20', 'account_code': '6100', 'account_name_ar': long, 'account_name_en': 'Rent', 'description': 'Rent of December $id', 'amount': '1250.500', 'paid_from': from, 'reference': 'TR-9', 'paid_on': null, 'cancelled': gone};
J move(int id, String status, {int? opening}) => {
      'id': id, 'from_kind': 'drawer', 'from_branch': 1, 'from_register': 7, 'to_kind': 'bank', 'to_branch': null, 'to_register': null, 'amount': '300.000', 'moved_on': '2026-12-20', 'status': status, 'reference': '', 'note': '',
      'created_by': 9, 'created_by_name': 'Mona', 'approved_by_name': '', 'opening_session': opening, 'cancel_reason': '', 'created_at': '2026-12-20T08:00:00Z'};
final bill = {'bill_id': 5, 'receipt_id': 8, 'number': 'GR-8', 'supplier_ref': 'S-77', 'bill_date': '2026-11-01', 'due_date': '2026-12-01', 'amount': '500.000', 'balance': '200.250', 'overdue_days': 28, 'bucket': 'd0_30'};
final order = {
  'id': 3, 'number': 'PO-3', 'supplier': 'Dairy', 'supplier_id': 2, 'status': 'draft', 'late': true, 'total': '99.000', 'at': '2026-12-20T08:00:00Z', 'match': {'state': 'different', 'ordered': '99.000', 'received': '50.000', 'billed': '60.000'}, 'branch': 'الرئيسي', 'branch_en': 'Main',
  'warehouse': null, 'expected_on': '2026-12-25', 'note': '', 'reason': '', 'created': {'by': 'Mona'},
  'lines': [{'id': 1, 'name_ar': long, 'name_en': 'Milk', 'qty': '10', 'unit_name': 'box', 'unit_cost': '9.900000', 'received': '5', 'base_qty': '10', 'net': '99.000'}],
  'receipts': [{'id': 8, 'number': 'GR-8', 'received_on': '2026-12-21', 'total': '50.000', 'bill': null}]};

Map<String, dynamic> server(String item, [Map<String, dynamic> more = const {}]) => {
      '/workspaces': {'workspaces': [{'code': 'accounting', 'items': [item, 'approvals']}]},
      '/org': {'branches': [
        {'id': 1, 'legal_entity': 4, 'name_ar': 'الرئيسي', 'name_en': 'Main', 'is_active': true},
        {'id': 2, 'legal_entity': 4, 'name_ar': long, 'name_en': 'A branch with a very long name', 'is_active': true}]},
      '/accounting/expenses': [expense(1, 'bank'), expense(2, 'accrued'), expense(3, 'petty', gone: true)],
      '/accounting/accounts': [
        {'id': 61, 'code': '6100', 'name_ar': long, 'name_en': 'Rent', 'type': 'expense', 'is_postable': true, 'is_control': false},
        {'id': 60, 'code': '6000', 'name_ar': 'x', 'name_en': 'Heading', 'type': 'expense', 'is_postable': false, 'is_control': false}],
      '/accounting/treasury': {
        'places': [{'kind': 'drawer', 'branch': 1, 'register': 7, 'name': 'Till 1', 'amount': '75.250'}, {'kind': 'safe', 'branch': 1, 'register': null, 'name': '', 'amount': '900.000'}, {'kind': 'bank', 'branch': null, 'register': null, 'name': '', 'amount': '12000.000'}],
        'transfers': [move(1, 'pending'), move(2, 'in_transit'), move(3, 'done', opening: 44)]},
      '/accounting/settlements': {
        'status': [{'channel': 'knet', 'open_balance': '734.500', 'last_settlement': '2026-12-19'}, {'channel': 'gateway', 'open_balance': '0.000', 'last_settlement': null}],
        'settlements': [{'id': 1, 'channel': 'knet', 'settled_on': '2026-12-19', 'gross': '100.000', 'fees': '1.500', 'net': '98.500', 'reference': 'K-1', 'cancelled': false}]},
      '/accounting/method-settlements': {'methods': [{'id': 2, 'name_ar': 'تابي', 'name_en': 'Tabby', 'open': '40.000'}], 'rows': []},
      '/accounting/income-statement': {
        'revenue': [acc(1, '4000', 'Sales', {'amount': '1000.000'})], 'expenses': [acc(2, '6100', 'Rent', {'amount': '1250.500'})], 'total_revenue': '1000.000', 'gross_profit': '800.000', 'total_expenses': '1250.500', 'net_profit': '-250.500'},
      '/accounting/balance-sheet': {
        'assets': [acc(3, '1000', 'Cash', {'amount': '10.000'})], 'liabilities': [], 'equity': [], 'total_assets': '10.000', 'total_liabilities': '0.000', 'total_equity': '9.000', 'unclosed_profit': '9.000', 'balanced': false},
      '/accounting/trial-balance': {'rows': [acc(3, '1000', 'Cash', {'opening': '1.000', 'debit': '12.000', 'credit': '3.000', 'closing': '10.000'})], 'total_debit': '12.000', 'total_credit': '12.000', 'balanced': true},
      '/accounting/cash-flow': {'opening': '1.000', 'closing': '10.000', 'net': '9.000', 'balanced': true, 'groups': [{'key': 'customers', 'section': 'operating', 'amount': '9.000', 'accounts': [acc(1, '4000', 'Sales', {'amount': '9.000'})]}]},
      '/accounting/account-ledger': {'count': 1, 'opening': '5.000', 'closing': '6005.000', 'account': {'id': 1}, 'results': [{'date': '2026-12-20', 'number': 'JE-9', 'memo': 'Sale', 'description': '', 'debit': '0.000', 'credit': '6000.000', 'balance': '6005.000', 'branch_ar': 'الرئيسي', 'branch_en': 'Main'}]},
      '/inventory/payables': {'suppliers': [{'supplier_id': 2, 'supplier': 'Dairy', 'total': '200.250', 'bills': [bill]}], 'totals': {'not_due': '0.000', 'd0_30': '200.250', 'd31_60': '0.000', 'd61_90': '0.000', 'd90_plus': '0.000'}, 'grand_total': '200.250'},
      '/purchasing/accounts': {'suppliers': [{'id': 2, 'name': 'Dairy', 'code': 'D', 'phone': '', 'balance': '200.250', 'unbilled': '50.000'}]},
      '/purchasing/accounts/2': {
        'opening': '0.000', 'closing': '200.250', 'entities': [], 'totals': {'goods': '500.000', 'cost': '0.000', 'return': '0.000', 'payment': '299.750', 'refund': '0.000'}, 'clearance': {'clear': false, 'why': 'owed'},
        'rows': [{'date': '2026-12-20', 'kind': 'payment', 'number': '', 'reference': 'TR-1', 'amount': '-299.750', 'balance': '200.250', 'branch_ar': 'الرئيسي', 'branch_en': 'Main', 'note': ''}], 'unbilled': [{'number': 'GR-8', 'date': '2026-12-21', 'value': '50.000'}]},
      '/inventory/suppliers': [{'id': 2, 'name': 'Dairy', 'is_active': true}],
      '/purchasing/orders': {'count': 1, 'results': [order]}, '/purchasing/orders/3': order, '/purchasing/receipts/8': {'id': 8, 'expected_bill': '50.000'}, ...more};

Future<void> tap(WidgetTester t, Finder f) async {
  await t.ensureVisible(f.first);
  await t.pumpAndSettle();
  await t.tap(f.first);
  await t.pumpAndSettle();
}

/// Presses what asks first: its spinner turns until the question is answered.
Future<void> press(WidgetTester t, String key) async {
  await t.ensureVisible(button(key).first);
  await t.pumpAndSettle();
  await t.tap(button(key).first);
  await t.pump();
  await t.pump(const Duration(milliseconds: 400));
  await t.tap(find.descendant(of: find.byType(AlertDialog), matching: button(key)));
  await t.pumpAndSettle();
}

Finder button(String key) => find.ancestor(of: find.text(tr(key)), matching: find.byWidgetPredicate((w) => w is ButtonStyleButton));
Future<void> type(WidgetTester t, String key, String text) async {
  await t.enterText(find.byWidgetPredicate((w) => w is TextField && (w.decoration?.labelText ?? '').startsWith(tr(key))).first, text);
  await t.pumpAndSettle();
}
List<Map<String, dynamic>> posted(String path) => [for (final r in sent) if (r.method == 'POST' && r.url.path == '/api/v1$path') {'body': jsonDecode(r.body), 'key': r.headers['idempotency-key'] ?? r.headers['Idempotency-Key'], 'q': r.url.query}];

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({'host': 'shop.test'});
    lang.value = 'en';
    look.value = ThemeMode.light;
    final m = TestWidgetsFlutterBinding.ensureInitialized().defaultBinaryMessenger;
    m.setMockMethodCallHandler(const MethodChannel('qassa/device'), (_) async => 'Phone');
    m.setMockMethodCallHandler(const MethodChannel('dev.fluttercommunity.plus/package_info'), (_) async => {'appName': 'KUW1', 'packageName': 'x', 'version': '1.2.0', 'buildNumber': '3'});
  });

  test('amounts are whole fils, never binary fractions', () {
    expect(money('12.5'), '12.500');
    expect(money('٠٫٠٠١'), '0.001');
    expect([money('0'), money('-1'), money('1.2345'), money('x'), money('')], everyElement(isNull));
    expect([fils(-250), fils(1000001)], ['-0.250', '1000.001']);
    expect([cost('0.123456'), cost('0.1234567'), cost('')], ['0.123456', null, null]);
  });

  testWidgets('everything fits a small phone in both languages', (t) async {
    for (final item in ['expenses', 'treasury', 'settlements', 'statements', 'suppliers_owed', 'buying']) {
      await everywhere(t, books, server(item), () async {
        expect(find.text(tr('retry')), findsNothing);
        if (item == 'statements') {
          for (final k in ['bs', 'tb', 'cf']) { await tap(t, find.text(tr('st_$k'))); }
        }
        if (item == 'suppliers_owed') {
          await tap(t, find.text('Dairy'));
          await tap(t, button('statement'));
        }
        if (item == 'buying') await tap(t, find.text('Dairy'));
        if (item == 'expenses') await tap(t, button('newExpense'));
        if (item == 'treasury') await tap(t, button('moveCash'));
        if (item == 'settlements') await tap(t, button('newSettlement'));
      }, on);
    }
  });

  testWidgets('an expense without an answer is sent again as it was, with the same key', (t) async {
    final s = server('expenses');
    await open(t, books, on, s);
    await tap(t, button('newExpense'));
    expect(t.widget<ButtonStyleButton>(button('saveIt')).onPressed, isNull); // nothing typed yet
    await type(t, 'amount', '12.5');
    await type(t, 'whatFor', 'Rent');
    await tap(t, find.byType(DropdownButtonFormField<int>));
    expect(find.textContaining('Heading'), findsNothing);
    await tap(t, find.textContaining('6100').last);
    s['/accounting/expenses'] = 502;
    await press(t, 'saveIt');
    expect(find.text(tr('unsure')), findsOneWidget);
    await t.binding.handlePopRoute(); // leaving asks first
    await t.pumpAndSettle();
    expect(find.text(tr('leaveUnsure')), findsOneWidget);
    await tap(t, find.descendant(of: find.byType(AlertDialog), matching: find.text(tr('cancel'))));
    s['/accounting/expenses'] = [expense(1, 'bank')];
    await t.pump(const Duration(seconds: 8)); // the message at the bottom goes away
    await t.pumpAndSettle();
    await tap(t, button('sendAgain'));
    final p = posted('/accounting/expenses');
    expect(p.length, 2);
    expect(p[0]['key'], isNotNull);
    expect(p[0]['key'], p[1]['key']);
    expect(p[0]['body'], p[1]['body']);
    expect(p[1]['body'], containsPair('amount', '12.500'));
    expect(p[1]['body'], containsPair('branch_id', null)); // the company's, unless the branch is chosen
    expect(p[1]['q'], 'legal_entity_id=4');
    expect(find.text(tr('sendAgain')), findsNothing);
  });

  testWidgets('a refused expense can be corrected', (t) async {
    final s = server('expenses');
    await open(t, books, on, s);
    await tap(t, button('payExpense').hitTestable().evaluate().isEmpty ? find.text('Rent of December 2') : button('payExpense'));
    await tap(t, button('payExpense'));
    await type(t, 'reference', 'TR-1');
    s['/accounting/expenses/2/pay'] = 409;
    await tap(t, button('saveIt'));
    expect(find.text(tr('unsure')), findsNothing);
    expect(button('saveIt'), findsOneWidget);
  });

  testWidgets('who may only read is offered nothing to record', (t) async {
    for (final (item, keys) in [('expenses', ['newExpense']), ('treasury', ['moveCash', 'approve', 'reachedBank', 'takeBack']), ('settlements', ['newSettlement'])]) {
      await t.pumpWidget(const SizedBox());
      await open(t, reader, on, server(item));
      for (final k in keys) { expect(button(k), findsNothing, reason: '$item $k'); }
    }
  });

  testWidgets('cash moves: what may be done follows the state', (t) async {
    await open(t, books, on, server('treasury'));
    expect(find.textContaining('75.250'), findsOneWidget);
    expect(button('approve'), findsOneWidget); // the pending one
    await t.scrollUntilVisible(find.text(tr('tr_done')), 200, scrollable: find.byType(Scrollable).last);
    expect(button('reachedBank'), findsOneWidget); // the one on its way
    final done = find.ancestor(of: find.text(tr('tr_done')), matching: find.byType(Card));
    expect(find.descendant(of: done, matching: button('takeBack')), findsNothing); // a drawer's opening float
  });

  testWidgets('statements show the server’s figures, warn when they do not agree, and open an account', (t) async {
    await open(t, books, on, server('statements'));
    expect(find.textContaining('-250.500'), findsOneWidget);
    await t.scrollUntilVisible(find.text('Sales'), 200, scrollable: find.byType(Scrollable).last);
    await tap(t, find.text('Sales'));
    expect(find.textContaining('6,005.000'), findsNWidgets(2)); // closing, and after the entry
    final q = sent.last.url.queryParameters;
    expect([q['account_id'], q['legal_entity_id'], q['page']], ['1', '4', '1']);
    await t.binding.handlePopRoute();
    await t.pumpAndSettle();
    await tap(t, find.text(tr('st_bs')));
    expect(find.text(tr('balancedNo')), findsOneWidget);
  });

  testWidgets('a supplier’s invoice is paid for its balance; a transfer needs its reference', (t) async {
    await open(t, books, on, server('suppliers_owed'));
    await tap(t, find.text('Dairy'));
    await tap(t, button('payBill'));
    expect(t.widget<ButtonStyleButton>(button('payBill')).onPressed, isNull);
    await type(t, 'reference', 'TR-5');
    await press(t, 'payBill');
    expect(posted('/inventory/bills/5/payments').single['body'], {'amount': '200.250', 'method': 'transfer', 'reference': 'TR-5'});
  });

  testWidgets('an order is written as a draft, and its goods get the supplier’s invoice', (t) async {
    await open(t, books, on, server('buying'));
    await tap(t, button('newOrder'));
    await tap(t, find.byType(DropdownButtonFormField<int>));
    await tap(t, find.text('Dairy').last);
    await tap(t, button('addItem'));
    await tap(t, find.text('Cola'));
    await type(t, 'qty', '2.5');
    await type(t, 'unitCost', '0.123456');
    await tap(t, button('saveIt'));
    final b = posted('/purchasing/orders').single['body'];
    expect(b['lines'], [{'product_id': 1, 'qty': '2.5', 'unit_cost': '0.123456'}]);
    expect([b['branch_id'], b['supplier_id']], [1, 2]);
    await tap(t, find.text('Dairy'));
    await tap(t, button('recordBill'));
    await type(t, 'billNumber', 'S-1');
    await tap(t, button('saveIt'));
    expect(posted('/inventory/receipts/8/bill').single['body'], containsPair('amount', '50.000'));
  });
}
