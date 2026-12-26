import 'package:flutter_test/flutter_test.dart';
import 'package:qassa_pos/api.dart';
import 'package:qassa_pos/l10n.dart';
import 'package:qassa_pos/state.dart';

void main() {
  test('a sale above the cash limit is recognised, and no limit means any amount', () {
    final a = AppState(Api('http://x.test'));
    expect(a.overCashLimit('500.000'), false);
    a.salonSettings = {'cash_limit': '0.000'};
    expect(a.overCashLimit('500.000'), false);
    a.salonSettings = {'cash_limit': '10.000'};
    expect(a.overCashLimit('10.000'), false);
    expect(a.overCashLimit('10.001'), true);
    expect(a.overCashLimit(null), false);
    expect(errText('cash_over_limit'), contains('KNET'));
  });
}
