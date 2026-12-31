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
