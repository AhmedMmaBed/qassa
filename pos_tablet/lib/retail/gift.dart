// Selling a gift card at the till: what the buyer asks for. The server makes the card once it is paid for.
import '../l10n.dart';
import '../state.dart';
import 'money.dart';

class NewCard {
  NewCard({required this.amount, this.code = '', this.until, this.name = '', this.message = ''});
  final String amount, code, name, message; // code: of a card already printed; empty when the server makes one
  final String? until;
  J body() => {'gift_card': {'amount': amount, 'code': code, 'expires_on': until, 'recipient': name, 'message': message}};
}

/// The new cards in a cart as it was sent.
List<J> cardsIn(Object? lines) => [for (final l in asList(lines)) if (l['gift_card'] != null) asJ(l['gift_card'])];

String cardWords(Object? amount) => '${tr('m_gift')} · ${show(amount)}';
