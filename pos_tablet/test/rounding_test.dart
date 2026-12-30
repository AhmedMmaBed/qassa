// The same cases as the web dashboard's frontend/src/till/rounding.test.ts, so both take and give back the same cash.
import 'package:flutter_test/flutter_test.dart';
import 'package:qassa_pos/api.dart';
import 'package:qassa_pos/l10n.dart';
import 'package:qassa_pos/receipts.dart';
import 'package:qassa_pos/retail/money.dart';
import 'package:qassa_pos/retail/refund.dart';
import 'package:qassa_pos/retail/rounding.dart';
import 'package:qassa_pos/state.dart';

J row(String amount, [String method = 'cash']) => {'method': method, 'amount': amount};
J paid(String direction, String amount, [String rounding = '0.000', String method = 'cash']) => {'direction': direction, 'amount': amount, 'rounding': rounding, 'method': method};
BigInt f(String v) => toFils(v)!;
String back(List<J> payments, String due, bool on) => fromFils(cashBack(payments, f(due), '0.000', on));

void main() {
  test('every ending', () {
    final ends = [for (var i = 0; i < 10; i++) roundCash([row('1.00$i')], f('1.00$i'), true).single['amount']];
    expect(ends, ['1.000', '1.000', '1.000', '1.005', '1.005', '1.005', '1.005', '1.005', '1.010', '1.010']);
    expect(roundCash([row('1.003')], f('1.003'), true), [{...row('1.005'), 'rounding': '0.002'}]);
    expect(roundCash([row('1.001')], f('1.001'), true).single['rounding'], '-0.001');
  });

  test('only when switched on, only cash, only when it finishes the invoice', () {
    expect(roundCash([row('1.003')], f('1.003'), false), [row('1.003')]);
    expect(roundCash([row('1.003')], f('2'), true), [row('1.003')]);
    expect(roundCash([row('1.003', 'knet')], f('1.003'), true), [row('1.003', 'knet')]);
    expect(cashExtra([row('0.002')], f('0.002'), true), zero);
    expect([for (final r in roundCash([row('3.000', 'knet'), row('2.003')], f('5.003'), true)) r['amount']], ['3.000', '2.005']);
    expect([for (final r in roundCash([row('1.001'), row('2.002')], f('3.003'), true)) r['amount']], ['1.001', '2.004']);
  });

  test('goes back as it came, in one return or in several', () {
    final pay = [paid('in', '1.000', '-0.002')];
    expect(refundDue('0.000', f('1.002'), pay).byHand, f('1.002'));
    expect(back(pay, '1.002', false), '1.000');
    expect(back([paid('in', '1.005', '0.002')], '0.501', true), '0.500');
    expect(back([paid('in', '1.005', '0.002'), paid('out', '0.500', '-0.001')], '0.502', true), '0.505');
    expect(back([paid('in', '1.000', '-0.002'), paid('out', '1.000')], '0.002', true), '0.000');
  });

  test('a card sale given back in cash, and a company that does not round', () {
    final card = [paid('in', '2.004', '0.000', 'knet')];
    expect([back(card, '2.004', true), back(card, '2.004', false)], ['2.005', '2.004']);
    expect(back([paid('in', '1.003')], '1.003', true), '1.003');
  });

  test('the return slip shows the cash that was handed over, and why it can be nothing', () {
    final a = AppState(Api('salon.test'))..membership = {'tenant_name': 'x'};
    final inv = {'number': 'INV-1', 'payments': [paid('in', '1.000', '-0.002'), {...paid('out', '1.000'), 'credit_note_id': 1}, {...paid('out', '0.000', '-0.002'), 'credit_note_id': 2}]};
    List<String> slip(int id, String total) => [for (final r in returnRows(a, inv, {'id': id, 'number': 'CN-$id', 'total': total}, [])) '${r.left}=${r.right}'];
    final back = '${tr('refund')} · ${method('cash')}', fils = tr('rounding');
    expect(slip(1, '1.000').where((r) => r.startsWith(back) || r.startsWith(fils)), ['$back=${kwd('1.000')}']);
    expect(slip(2, '0.002').where((r) => r.startsWith(back) || r.startsWith(fils)), ['$back=${kwd('0.000')}', '$fils=${kwd('-0.002')}']);
  });

  test('what a receipt shows', () {
    expect(fromFils(roundingOf([paid('in', '1.005', '0.002')])), '0.002');
    expect(roundingOf([paid('in', '1.005', '0.002'), paid('out', '1.005', '0.002')]), f('0.002'));
  });
}
