// Exact amounts: money and quantities are whole thousandths (fils, grams), never floating point.
import '../l10n.dart';

final _amount = RegExp(r'^(-)?(\d+)(?:\.(\d{0,3}))?$');
final k = BigInt.from(1000), zero = BigInt.zero;

/// Thousandths of "1.250"; null when it is not an amount.
BigInt? toFils(Object? v) {
  final s = plain('${v ?? ''}');
  if (s.isEmpty) return zero;
  final m = _amount.firstMatch(s);
  if (m == null) return null;
  final f = BigInt.parse(m[2]!) * k + BigInt.parse((m[3] ?? '').padRight(3, '0'));
  return m[1] == null ? f : -f;
}

/// Digits typed on an Arabic keyboard, and a comma for the point.
String plain(String v) => v.trim().replaceAll(',', '.').replaceAll('٫', '.').replaceAllMapped(RegExp('[٠-٩]'), (m) => '${m[0]!.codeUnitAt(0) - 0x660}');

BigInt safe(Object? v) => toFils(v) ?? zero;

String fromFils(BigInt f) {
  final a = f.abs();
  return '${f.isNegative ? '-' : ''}${a ~/ k}.${'${a.remainder(k)}'.padLeft(3, '0')}';
}

/// "1,250.000 KWD" from the text of an amount.
String show(Object? v) {
  final f = v is BigInt ? v : safe(v), s = fromFils(f.abs()).split('.');
  return '${f.isNegative ? '-' : ''}${s[0].replaceAllMapped(RegExp(r'\B(?=(\d{3})+(?!\d))'), (_) => ',')}.${s[1]} ${isAr ? 'د.ك' : 'KWD'}';
}

/// a / b, halves up, for amounts that are not negative.
BigInt half(BigInt a, BigInt b) => (a * BigInt.two + b) ~/ (BigInt.two * b);
BigInt up(BigInt a, BigInt b) => (a + b - BigInt.one) ~/ b;
BigInt least(BigInt a, BigInt b) => a < b ? a : b;

/// An amount × a rate written as text ("12.500"), over [divisor], halves up.
BigInt mulRate(BigInt f, String rate, int divisor) {
  final p = rate.split('.'), d = p.length > 1 ? p[1] : '';
  return half(f * BigInt.parse('${p[0]}$d'), BigInt.from(10).pow(d.length) * BigInt.from(divisor));
}

String trimQty(String v) => v.contains('.') ? v.replaceFirst(RegExp(r'\.?0+$'), '') : v;
String addQty(String a, String b) => trimQty(fromFils(safe(a) + safe(b)));
bool goodQty(String v, int decimals) => RegExp(decimals > 0 ? '^\\d{1,9}(\\.\\d{1,$decimals})?\$' : r'^\d{1,9}$').hasMatch(v) && safe(v) > zero;
