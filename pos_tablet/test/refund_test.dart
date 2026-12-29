// The same cases as the web dashboard's frontend/src/refund.test.ts, so both give the same money back.
import 'package:flutter_test/flutter_test.dart';
import 'package:qassa_pos/l10n.dart';
import 'package:qassa_pos/receipts.dart';
import 'package:qassa_pos/retail/money.dart';
import 'package:qassa_pos/retail/refund.dart';
import 'package:qassa_pos/state.dart';

J paid(String method, String amount, [String direction = 'in']) => {'method': method, 'direction': direction, 'amount': amount};
J sent(String method, String amount) => {'method': method, 'amount': amount, 'reference': ''};
BigInt f(String v) => toFils(v)!;

void main() {
  test('fills in what was paid, and never sends an empty amount silently', () {
    final due = refundDue('0.000', f('10'), [paid('cash', '10.000'), paid('knet', '10.000')]);
    expect(suggested('cash', due), f('10'));
    expect(refundBody('cash', '10.000', due).body, sent('cash', '10.000'));
    expect(refundBody('cash', '4', due).body, sent('cash', '4.000'));
    for (final x in ['', '0', '-1', 'x']) { expect(refundBody('cash', x, due).missing, true); }
    expect(refundBody('', '10.000', due).missing, true);
    expect(refundBody('none', '', due), (missing: false, body: null));
  });

  test('gives nothing back on what was never paid', () {
    expect(refundBody('cash', '', refundDue('20.000', f('5'), [])), (missing: false, body: null));
    expect(suggested('cash', refundDue('2.000', f('5'), [paid('cash', '18.000')])), f('3'));
  });

  test('keeps the gift card part out of the drawer', () {
    final mixed = refundDue('0.000', f('20'), [paid('gift', '15.000'), paid('cash', '5.000')]);
    expect(suggested('cash', mixed), f('5'));
    expect(refundBody('cash', '5.000', mixed).body, sent('cash', '20.000'));
    expect(refundBody('none', '', mixed).body, sent('gift', '15.000'));
    expect(refundBody('cash', '', refundDue('0.000', f('3'), [paid('gift', '15.000')])).body, sent('gift', '3.000'));
  });

  test('an earlier debt is not mixed with this return', () {
    expect(suggested('cash', refundDue('-10.000', f('4'), [paid('cash', '20.000')])), f('4'));
  });

  test('a part of a line is worth its share, and the last part takes what is left', () {
    final l = <String, dynamic>{'quantity': '3.000', 'line_total': '1.000', 'returned': '0.000'};
    expect(fromFils(lineWorth(l, '1')), '0.333');
    expect(fromFils(lineWorth(l, '3')), '1.000');
    expect(fromFils(lineWorth({...l, 'returned': '0.667'}, '3')), '0.333');
    expect(lineWorth(l, 'x'), zero);
  });

  test('receipts name the exact quantity', () {
    lang.value = 'ar';
    expect(times({'quantity': '1.000'}), '');
    expect(times({'quantity': '10.000'}), '10× ');
    expect(times({'quantity': '0.750', 'unit_name': 'كيلو'}), '0.750 كيلو × '.replaceFirst('0.750', '0.75'));
    expect(times({'qty': 2}), '2× ');
  });
}
