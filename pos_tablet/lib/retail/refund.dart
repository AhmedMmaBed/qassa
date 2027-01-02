// What a return gives back, by the same rules as the web dashboard (frontend/src/refund.ts). The server checks it again.
import '../state.dart';
import 'money.dart';
import 'rounding.dart' show settled;

BigInt _pos(BigInt a) => a > zero ? a : zero;

/// How much of a line its returned quantity is worth: what was really paid for it, halves up, never more than what is left of it.
BigInt lineWorth(J l, String qty) {
  final want = safe(qty), all = safe(l['quantity'] ?? l['qty']), sold = safe(l['line_total']), left = _pos(sold - safe(l['returned']));
  if (want <= zero || all <= zero) return zero;
  return least(want >= all ? left : half(sold * want, all), left);
}

/// The goods a returned amount stands for: the whole line, or a whole number of its pieces. '' when it stands for neither: then the
/// employee says how much came back. The same rule as the web dashboard (frontend/src/till/goodsBack.ts).
String goodsOf(J l, String amount) {
  final back = safe(amount), sold = safe(l['line_total']), all = safe(l['quantity'] ?? l['qty']);
  if (back <= zero || sold <= zero || all <= zero) return '';
  if (back == sold) return trimQty(fromFils(all));
  final n = half(back * all, sold * k), off = (half(sold * n * k, all) - back).abs();
  return n > zero && n * k <= all && off <= BigInt.one ? '$n' : '';   // one fils: the last of three pieces sold for 10.000
}

/// What goes back to stock with a returned line; null: still to be answered. [typed] null: nobody changed it.
String? restockOf(J l, String amount, String? typed, bool notBack, List<String> pieces) {
  if (l['kind'] != 'product' || notBack) return '0';
  if (asList(l['serials'] ?? []).isNotEmpty) return pieces.isEmpty ? null : '${pieces.length}';
  final v = plain(typed ?? goodsOf(l, amount));
  return safe(v) > zero ? v : null;
}

/// `now`: what the customer is owed by this return; `byHand`: the part that leaves the drawer or becomes store credit; `toCard`: what
/// goes back to the gift card that paid; `cardMost`: the most a card may take.
typedef Due = ({BigInt now, BigInt byHand, BigInt toCard, BigInt cardMost});

Due refundDue(Object? balance, BigInt returned, List<J> payments) {
  BigInt paid(bool gift) => _pos(payments.where((p) => (p['method'] == 'gift') == gift).fold(zero, (a, p) => p['direction'] == 'out' ? a - settled(p) : a + settled(p)));
  final now = least(_pos(returned - safe(balance)), returned), byHand = least(now, paid(false));
  return (now: now, byHand: byHand, toCard: least(now - byHand, paid(true)), cardMost: least(now, paid(true)));
}

BigInt suggested(String way, Due d) => way == 'gift' ? d.cardMost : way == 'cash' || way == 'store' ? d.byHand : zero;

/// The refund to send. `missing`: still to be chosen or typed; a null body: nothing goes back now.
({bool missing, J? body}) refundBody(String way, String typed, Due d) {
  J send(String m, BigInt v) => {'method': m, 'amount': fromFils(v), 'reference': ''};
  if (d.now <= zero) return (missing: false, body: null);
  // what a card paid goes back to it by itself, whatever is decided about the rest
  if (d.byHand <= zero || way == 'none') return (missing: false, body: d.toCard > zero ? send('gift', d.toCard) : null);
  final v = safe(typed);
  if (way.isEmpty || v <= zero) return (missing: true, body: null);
  return (missing: false, body: send(way, way != 'gift' && v == d.byHand ? d.now : v)); // the server splits it between the drawer and the card
}
