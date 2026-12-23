// Quantities as whole thousandths, so 0.1 + 0.2 is 0.3. Money is never added up here: the server does that and sends text.
import '../core/l10n.dart';

/// "1.5" → 1500; null for anything that is not a quantity of at most three decimals. Arabic digits are read as digits.
int? milli(String? text) {
  final s = latin(text ?? '').trim().replaceAll('٫', '.');
  final m = RegExp(r'^([+-]?)(\d{1,9})?(?:\.(\d{0,3})0*)?$').firstMatch(s);
  if (m == null || (m[2] == null && (m[3] ?? '').isEmpty)) return null;
  final v = int.parse(m[2] ?? '0') * 1000 + int.parse((m[3] ?? '').padRight(3, '0'));
  return m[1] == '-' ? -v : v;
}

/// 1500 → "1.5"
String qtyText(int v) {
  final a = v.abs(), frac = (a % 1000).toString().padLeft(3, '0').replaceAll(RegExp(r'0+$'), '');
  return '${v < 0 ? '-' : ''}${a ~/ 1000}${frac.isEmpty ? '' : '.$frac'}';
}

/// a × b, both in thousandths (a carton of 24 scanned with quantity 2).
int times(int a, int b) => (a * b / 1000).round();
