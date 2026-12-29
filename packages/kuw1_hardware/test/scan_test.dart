import 'package:flutter_test/flutter_test.dart';
import 'package:kuw1_hardware/kuw1_hardware.dart';

void main() {
  test('a code is cleaned, and an empty or endless one refused', () {
    expect(cleanCode(' 123\r\n'), '123');
    expect(cleanCode('\n'), isNull);
    expect(cleanCode('9' * 65), isNull);
  });
}
