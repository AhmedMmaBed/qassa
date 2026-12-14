import 'package:flutter_test/flutter_test.dart';
import 'package:qassa_pos/receipts.dart';

void main() {
  test('receipt text fills known fields and keeps unknown ones', () {
    expect(fillReceipt('أهلًا {customer} في {salon} {x}', {'customer': 'نورة', 'salon': 'قصّة'}), 'أهلًا نورة في قصّة {x}');
    expect(fillReceipt('', {}), '');
  });
}
