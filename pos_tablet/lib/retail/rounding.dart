// Cash to the nearest 5 fils (D-024), by the same rules as the web dashboard (frontend/src/till/rounding.ts). The server works it out again.
import '../l10n.dart';
import '../state.dart';
import 'money.dart';

final _five = BigInt.from(5);
BigInt _nearest(BigInt v) => (v + BigInt.two) ~/ _five * _five;
BigInt _sum(Iterable<J> rows, BigInt Function(J) of) => rows.fold(zero, (a, r) => a + of(r));
BigInt _amount(J p) => safe(p['amount']);

/// Whether the company rounds its cash.
bool rounds(AppState a) => a.salonSettings?['cash_rounding'] == true;

/// What rounding adds to (or takes from) the cash of these rows. Nothing unless they pay all of what is due.
BigInt cashExtra(List<J> rows, BigInt due, bool on) {
  final cash = _sum(rows.where((r) => r['method'] == 'cash'), _amount);
  return on && cash >= _five && _sum(rows, _amount) == due ? _nearest(cash) - cash : zero;
}

/// The rows as they are sent: the largest cash row carries the rounding.
List<J> roundCash(List<J> rows, BigInt due, bool on) {
  final extra = cashExtra(rows, due, on);
  if (extra == zero) return rows;
  final big = rows.where((r) => r['method'] == 'cash').reduce((a, r) => _amount(r) > _amount(a) ? r : a);
  return [for (final r in rows) identical(r, big) ? {...r, 'amount': fromFils(_amount(r) + extra), 'rounding': fromFils(extra)} : r];
}

/// What a payment settles of its invoice.
BigInt settled(J p) => _amount(p) - safe(p['rounding']);

/// The rounding of what was paid, one line of a receipt. A refund shows its own, next to the cash given back.
BigInt roundingOf(List<J> payments) => _sum(payments.where((p) => p['direction'] != 'out'), (p) => safe(p['rounding']));

/// The cash to hand over when [due] goes back in cash: the server's own rule, so that the cashier sees it before pressing.
BigInt cashBack(List<J> payments, BigInt due, Object? tip, bool on) {
  if (due <= zero || (!on && payments.every((p) => safe(p['rounding']) == zero))) return due;
  final came = payments.where((p) => p['direction'] != 'out'), went = payments.where((p) => p['direction'] == 'out' && p['method'] == 'cash');
  final given = _sum(went, _amount), all = _sum(went, settled) + due;
  var cash = _nearest(all) - given;
  if (payments.every((p) => p['method'] == 'cash')) {
    final left = _sum(came, _amount) - given;
    cash = safe(tip) == zero && all == _sum(came, settled) ? left : least(cash, left);
  }
  if (cash < zero) cash = zero;
  return (cash - due).abs() < _five ? cash : due;
}

/// "Cash rounding 0.002 · Cash to take 1.005", or null when nothing is rounded.
String? roundingText(BigInt extra, BigInt cash, {bool back = false}) =>
    extra == zero ? null : '${tr('rounding')} \u2066${show(extra)}\u2069 · ${tr(back ? 'cashOut' : 'cashIn')} \u2066${show(cash)}\u2069';

/// The one-press cash button: when the cash is rounded it says what to take.
String oneCashText(BigInt due, bool on) {
  final extra = cashExtra([{'method': 'cash', 'amount': fromFils(due)}], due, on);
  return extra == zero ? tr('oneCash') : '${tr('m_cash')} \u2066${show(due + extra)}\u2069';
}
