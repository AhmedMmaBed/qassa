// The shop till's behaviour, without its look: the cart, the server's quote, how it is paid, and what happens when an answer
// does not come. The server prices and sells; without internet the saved snapshot does, and the server checks it later.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../api.dart';
import '../secure.dart';
import '../state.dart';
import 'cart.dart';
import 'gift.dart';
import 'money.dart';
import 'rounding.dart';
import 'shop.dart';

/// What a manager may allow at this till, when the cashier may not.
const bossCodes = {'discount_over_limit', 'price_override_forbidden', 'price_below_minimum'};

/// Goods coming back in an exchange, and what they are worth.
class Exchange {
  Exchange(this.invoice, this.returns, this.reason, this.worth);
  final J invoice;
  final List<J> returns;
  final String reason;
  final BigInt worth;
}

typedef Approval = ({String token, String by, String total});

String cut(String s) => s.length > 200 ? s.substring(0, 200) : s;

/// The server may have sold it, and said nothing: the connection dropped, or something in between answered for it.
bool noAnswer(Object e) => e is ApiError && (e.status == 0 || e.status == 408 || e.status >= 500 || e.code == 'server_unreachable' || e.code == 'idempotency_in_progress');

/// The sale itself was looked at and refused, so nothing was sold under this key. A refusal at the door (signed out, no permission,
/// too many requests) says nothing about a copy that was sent before, and neither does an answer about the key.
bool refused(Object e) => e is ApiError && const {400, 409, 422}.contains(e.status) && !e.code.startsWith('idempotency_') && !noAnswer(e);

class Till extends ChangeNotifier {
  Till(this.a) {
    a.addListener(_app);
  }
  final AppState a;
  Api get api => a.api;

  final lines = <CartLine>[];
  final cards = <NewCard>[]; // gift cards being sold; never kept on the device
  bool get empty => lines.isEmpty && cards.isEmpty;
  J? customer;
  String note = '', coupon = '', tendered = '';
  int points = 0, ageOk = 0;
  List<Payment> pays = [Payment('cash')];
  Exchange? exchange;
  String leftover = 'cash';
  Approval? approval;
  J? quote;
  Bill? bill; // the same, worked out here
  String? quoteError, scanError;
  bool quoting = false, busy = false;
  int walletPoints = 0;
  BigInt credit = zero;
  String key = newKey();

  /// A sale that was sent and got no answer. Until it is settled nothing else is sold here.
  J? unfinished;
  Shop? get shop => a.snapshots.of(branch);
  int? _branch;
  Timer? _wait;
  int _asked = 0;
  bool _gone = false;

  @override
  void dispose() {
    _gone = true;
    _wait?.cancel();
    a.removeListener(_app);
    super.dispose();
  }

  void _tell() { if (!_gone) notifyListeners(); }

  int? get branch => a.branch?['id'] as int?;
  bool get offline => a.offline;
  bool get locked => unfinished != null || busy || unread;

  /// The device could not read whether a sale was left without an answer. Nothing is sold until it can, or someone has looked.
  bool unread = false;

  // ---------- kept on the device ----------
  String get _cartKey => 'till:${api.host}:$branch';
  String get _attemptKey => 'attempt:${api.host}:$branch';

  bool _was = false;
  void _app() {
    if (branch != _branch) {
      open();
    } else if (_was != a.offline) {
      changed(newSale: false); // the connection came or went: price it again the other way
    }
    _was = a.offline;
  }

  /// Opens the branch's till: the cart left on it, and a sale that was never answered.
  Future<void> open() async {
    final b = _branch = branch;
    if (b == null) return;
    _clear();
    final p = await SharedPreferences.getInstance();
    J? read(String? s) {
      try {
        return s == null ? null : jsonDecode(s) as J;
      } catch (_) {
        return null;
      }
    }

    String? kept;
    var failed = false;
    try {
      kept = await SecretStore.readOrThrow(_attemptKey);
    } catch (_) {
      failed = true;
    }
    final attempt = read(kept), cart = attempt ?? read(p.getString(_cartKey));
    if (_gone || b != branch) return;
    unfinished = attempt;
    unread = failed;
    if (cart != null) _fill(cart);
    await a.snapshots.load(b);
    if (_gone || b != branch) return;
    changed(newSale: false);
    if (customer != null) _wallet();
  }

  void _fill(J cart) {
    lines
      ..clear()
      ..addAll(asList(cart['lines']).map(CartLine.fromJson));
    customer = cart['customer'] == null ? null : asJ(cart['customer']);
    note = '${cart['note'] ?? ''}';
    if (cart['key'] is String) key = cart['key'] as String; // the same sale, whatever happened to it before
  }

  J get saved => {
        'lines': [for (final l in lines) l.toJson()],
        'customer': customer == null ? null : {for (final k in ['id', 'full_name', 'phone', 'group']) k: customer![k]}, 'note': note,
      };

  Future<void> _keep() async {
    if (unfinished != null || branch == null) return;
    final p = await SharedPreferences.getInstance();
    if (lines.isEmpty || exchange != null) {
      await p.remove(_cartKey);
    } else {
      await p.setString(_cartKey, jsonEncode({...saved, if (cards.isEmpty) 'key': key})); // without its cards it is another sale
    }
  }

  /// Someone has looked in the invoices and wants to go on without the sale that could not be read.
  Future<void> forgetUnread({Map<String, String> headers = const {}}) async {
    // the server writes down who went on; looking in the invoices needs internet anyway
    await api.post('/pos/voids', {'branch_id': branch, 'kind': 'cart', 'total': '0', 'items': ['unreadable sale: invoices checked']}, null, headers);
    unread = false;
    await _settled();
    reset();
  }

  Future<void> _settled() async {
    unfinished = null;
    try {
      await SecretStore.delete(_attemptKey);
    } catch (_) {}
  }

  // ---------- the cart ----------
  void _clear() {
    lines.clear();
    cards.clear();
    customer = null;
    note = coupon = tendered = '';
    points = ageOk = walletPoints = 0;
    credit = zero;
    pays = [Payment('cash')];
    exchange = null;
    leftover = 'cash';
    approval = null;
    quote = null;
    bill = null;
    quoteError = scanError = null;
    quoting = false;
    key = newKey();
  }

  void reset() {
    _clear();
    _keep();
    _tell();
  }

  /// Something in the cart is different: a new sale to the server, priced again, and any approval is void.
  void changed({bool newSale = true}) {
    if (newSale) {
      key = newKey();
      approval = null;
      _keep();
    }
    _wait?.cancel();
    _asked++;
    if (empty || !lines.every((l) => l.ready)) {
      quote = null;
      bill = null;
      quoteError = null;
      quoting = false;
    } else if (offline) {
      _priceHere();
    } else {
      quoting = true;
      _wait = Timer(const Duration(milliseconds: 150), _ask);
    }
    _tell();
  }

  /// A detail that does not change the price.
  void touch() => _tell();

  void add(J p, {int? unitId, String qty = '1', String? label, String? serial}) {
    if (locked) return;
    addProduct(lines, p, unitId: unitId, qty: qty, label: label, serial: serial);
    scanError = null;
    changed();
  }

  /// A new gift card is paid for now, and not with another gift card.
  void addCard(NewCard c) {
    if (locked || exchange != null) return;
    cards.add(c);
    pays = pays.where((p) => p.method != 'gift' && p.method != 'credit').toList();
    if (pays.isEmpty) pays = [Payment('cash')];
    if (pays.length == 1) pays.first.amount = null;
    changed();
  }

  void dropCard(NewCard c) {
    cards.remove(c);
    changed();
  }

  void setCustomer(J? c) {
    customer = c;
    points = walletPoints = 0;
    credit = zero;
    if (c == null) pays = pays.where((p) => p.method != 'store' && p.method != 'credit').toList();
    if (pays.isEmpty) pays = [Payment('cash')];
    changed();
    if (c != null) _wallet();
  }

  Future<void> _wallet() async {
    final id = customer?['id'];
    if (offline) {
      walletPoints = (shop?.customers.where((c) => c['id'] == id).firstOrNull?['points'] ?? 0) as int;
      return _tell();
    }
    try {
      final w = asJ(await api.get('/customers/$id/wallet'));
      if (customer?['id'] == id) walletPoints = (w['points'] ?? 0) as int;
    } catch (_) {}
    if (a.has('store_credit') && a.can('customers.view')) {
      try {
        final s = asJ(await api.get('/customers/$id/store-credit?branch_id=$branch'));
        if (customer?['id'] == id) credit = safe(s['balance']);
      } catch (_) {}
    }
    _tell();
  }

  // ---------- finding goods ----------
  Future<void> _queue = Future.value();

  /// Codes are taken one after the other, however fast they come. [ask] opens a window for a product with sizes, or one sold by
  /// piece; [good] says how the scan went.
  Future<void> scan(String raw, {required void Function(J product, {required bool model}) ask, required void Function(bool good) heard}) =>
      _queue = _queue.then((_) async {
        final code = raw.trim();
        if (code.isEmpty || branch == null || locked) return;
        try {
          if (offline) {
            _scanHere(code);
          } else {
            await _scanThere(code, ask);
          }
          scanError = null;
          heard(true);
        } catch (e) {
          scanError = e is ApiError ? e.code : 'unknown';
          heard(false);
        }
        _tell();
      });

  Future<void> _scanThere(String code, void Function(J product, {required bool model}) ask) async {
    J r;
    try {
      r = asJ(await api.get('/retail/scan?branch_id=$branch&code=${Uri.encodeQueryComponent(code)}'));
    } on ApiError catch (e) {
      if (e.status == 0) {
        a.offline = true;
        a.notify();
        return _scanHere(code);
      }
      if (e.code != 'barcode_unknown') rethrow;
      // a name typed in the box, not a code: one match is enough
      final some = asList(asJ(await search(code, size: 2))['results']);
      if (some.length != 1) rethrow;
      r = {'product': some.single};
    }
    final p = asJ(r['product']);
    if (p['type'] == 'variable') return ask(p, model: true);
    if (r['serial'] != null && r['serial_status'] != 'in_stock') throw ApiError(422, r['serial_status'] == 'sold' ? 'serial_sold' : 'serial_not_here');
    add(p, unitId: r['unit_id'] as int?, qty: '${r['qty'] ?? '1'}', label: r['label_price'] == null ? null : code, serial: r['serial'] as String?);
    if (p['track_serial'] == true && r['serial'] == null) ask(p, model: false);
  }

  void _scanHere(String code) {
    final s = shop;
    if (s == null) throw ApiError(0, 'offline_no_prices');
    final hit = s.scan(code), some = hit == null ? s.search(code, max: 2) : const <J>[];
    if (hit != null) return add(Shop.cartProduct(hit.product), unitId: hit.unitId, qty: hit.qty ?? '1', label: hit.label);
    if (some.length != 1) throw ApiError(422, 'barcode_unknown');
    add(Shop.cartProduct(some.single));
  }

  /// The goods on the wall or found by name: `{results, count}`.
  Future<J> search(String q, {int size = 60, int? category, bool favorite = false, bool models = false}) async {
    if (offline) {
      final s = shop, l = s?.search(q, max: size, category: category, favorite: favorite) ?? [];
      return {'results': [for (final p in l) Shop.cartProduct(p)], 'count': l.length};
    }
    return asJ(await api.get('/retail/products?till=true&page_size=$size&branch_id=$branch&q=${Uri.encodeQueryComponent(q.trim())}'
        '${models ? '&models=true' : ''}${favorite ? '&favorite=true' : ''}${category == null ? '' : '&category=$category'}'));
  }

  // ---------- money ----------
  J get cart => {
        'branch_id': branch, 'customer_id': customer?['id'] ?? exchange?.invoice['customer'], 'coupon_code': coupon.trim(), 'redeem_points': points,
        'lines': [for (final l in lines) l.body(), for (final c in cards) c.body()],
      };

  Future<void> _ask() async {
    final mine = ++_asked;
    J? got;
    String? err;
    try {
      got = asJ(await api.post('/pos/quote', cart));
    } on ApiError catch (e) {
      if (e.status == 0 && mine == _asked && !_gone) {
        a.offline = true;
        return a.notify(); // comes back through _app, priced here
      }
      err = e.code;
    } catch (_) {
      err = 'unknown';
    }
    if (mine != _asked || _gone) return; // the cart has changed since
    quoting = false;
    bill = null;
    quote = got;
    quoteError = err;
    _tell();
  }

  void _priceHere() {
    quoting = false;
    quote = null;
    bill = null;
    final s = shop;
    if (exchange != null) {
      quoteError = 'offline_exchange';
      return;
    }
    if (cards.isNotEmpty) {
      quoteError = 'gift_card_offline';
      return;
    }
    if (s == null) {
      quoteError = 'offline_no_prices';
      return;
    }
    final who = s.customers.where((c) => c['id'] == customer?['id']).firstOrNull;
    if (customer != null && who == null) {
      quoteError = 'offline_customer';
      return;
    }
    final b = s.bill(lines, group: who?['group'] as int?, coupon: coupon, points: points, customerPoints: (who?['points'] ?? 0) as int, boss: a.can('pos.discount.override'));
    bill = b;
    quote = b.quote();
    quoteError = b.problems.firstOrNull;
  }

  BigInt get total => safe(quote?['total']);
  BigInt get worth => exchange?.worth ?? zero;
  BigInt get due => total > worth ? total - worth : zero;
  BigInt get giveBack => worth > total ? worth - total : zero;
  List<BigInt> get shares => settle(pays, due);
  BigInt get cashDue => [for (final (i, p) in pays.indexed) if (p.method == 'cash') shares[i]].fold(zero, (x, y) => x + y);
  /// What rounding adds to the cash, and the cash to take.
  BigInt get extra => cashExtra(paymentsBody(pays, due), due, rounds(a));
  BigInt get cashIn => cashDue + extra;

  /// What is left of a return goes back in cash as the server will round it; the new goods took their part of it first.
  BigInt get backCash => exchange == null || leftover != 'cash' ? giveBack
      : cashBack([...asList(exchange!.invoice['payments']), if (total > zero) {'method': 'store', 'direction': 'out', 'amount': fromFils(total)}], giveBack, exchange!.invoice['tip'], rounds(a));
  BigInt get change => tendered.isEmpty ? zero : safe(tendered) - cashIn;
  int get age => (quote?['age_check'] ?? 0) as int;
  J? get _settings => a.salonSettings;

  bool refNeeded(String m) => m == 'transfer' || m == 'gift' || (m == 'knet' && _settings?['knet_reference'] != false) ||
      a.activePayMethods.any((x) => m == 'custom:${x['id']}' && x['needs_reference'] == true);

  /// The ways this sale can be paid now.
  List<String> get methods => [
        'cash', 'knet', 'transfer', for (final m in a.activePayMethods) 'custom:${m['id']}',
        if (!offline) ...[if (credit > zero) 'store', if (a.has('gift_cards') && cards.isEmpty) 'gift', if (a.can('pos.credit_sale') && cards.isEmpty) 'credit'],
      ];

  ({String code, String? limit})? get cashBad => quote == null ? null : cashProblem(a.cashRules, total, cashDue);

  /// Why it cannot be paid for yet: an error code, '' when there is nothing to say, null when it can.
  String? get blocker {
    if (a.mustPickRegister) return 'register_needed';
    if (a.shift == null && !a.shiftHidden) return 'no_open_session';
    if (offline && a.deviceBranch != branch) return 'offline_device_missing';
    if (empty) return '';
    if (lines.any((l) => l.unitPrice != null && safe(l.unitPrice) <= zero)) return 'price_required';
    if (quoteError != null) return quoteError;
    if (quote == null || quoting) return '';
    if (lines.any((l) => l.missing != 0)) return 'serials_required';
    if (cashBad != null) return cashBad!.code;
    if (pays.any((p) => toFils(p.amount) == null) || !balanced(pays, due)) return 'not_balanced';
    for (final (i, p) in pays.indexed) {
      if (shares[i] <= zero) continue;
      if (!methods.contains(p.method)) return 'method_needs_internet';
      if (refNeeded(p.method) && p.reference.trim().isEmpty) return 'payment_reference_required';
      if (p.method == 'credit' && customer == null) return 'credit_customer';
    }
    if (tendered.isNotEmpty && change < zero) return 'tendered_short';
    if (ageOk < age) return 'age_check';
    return null;
  }

  bool get canPay => !locked && blocker == null;

  void payBy(String m) {
    if (pays.length == 1) {
      pays = [Payment(m)];
      tendered = '';
    } else if (!pays.any((p) => p.method == m)) {
      pays = [...pays.where((p) => p.amount != null), Payment(m)];
    }
    _tell();
  }

  // ---------- one press (D-023) ----------
  /// All of it in cash, exactly, or on KNET. A number typed for another method is never taken for KNET's.
  List<Payment> _whole(String m) => [Payment(m)..reference = m == 'knet' && pays.length == 1 && pays.first.method == 'knet' ? pays.first.reference : ''];

  bool get onePress => _settings?['till_one_press'] == true && exchange == null && pays.length == 1 && due > zero;

  /// What [blocker] would say if it were paid this way.
  String? blockerFor(String m) {
    final (paid, given) = (pays, tendered);
    pays = _whole(m);
    tendered = '';
    try {
      return blocker;
    } finally {
      pays = paid;
      tendered = given;
    }
  }

  void payWhole(String m) {
    pays = _whole(m);
    tendered = '';
    _tell();
  }

  void split() {
    pays = [pays.first..amount = '', Payment(pays.first.method == 'cash' ? 'knet' : 'cash')];
    _tell();
  }

  void dropPay(Payment p) {
    pays = pays.where((x) => !identical(x, p)).toList();
    if (pays.length == 1) pays.first.amount = null;
    _tell();
  }

  /// A gift card pays what it holds; the rest is left for another way. Returns what it holds.
  Future<String> takeGift(Payment p) async {
    final c = asJ(await api.post('/gift-cards/check', {'code': p.reference.trim()}));
    if (c['status'] != 'active') throw ApiError(422, 'gift_card_not_active');
    if (c['expired'] == true) throw ApiError(422, 'gift_card_expired');
    final i = pays.indexOf(p);
    if (i >= 0 && safe(c['balance']) < shares[i]) {
      p.amount = '${c['balance']}';
      if (pays.every((x) => x.amount != null)) pays = [...pays, Payment('cash')];
    }
    _tell();
    return '${c['balance']}';
  }

  // ---------- selling ----------
  String get _token => approval != null && approval!.total == '${quote?['total']}' ? approval!.token : '';

  J saleBody() => {...cart, 'expected_total': quote!['total'], 'note': note.trim(), 'approval': _token, 'payments': roundCash(paymentsBody(pays, due), due, rounds(a)), 'age_checked': age > 0 && ageOk >= age};

  /// Sells the cart. Returns the invoice, or throws the server's refusal. When no answer comes, [unfinished] is set and the
  /// refusal is `no_answer`: the same request is sent again, never a new one.
  Future<J> checkout({Map<String, String> headers = const {}}) async {
    if (!canPay) throw ApiError(0, 'not_ready');
    if (offline) return _saleHere();
    final x = exchange, body = saleBody();
    final attempt = <String, dynamic>{
      ...saved, 'path': x == null ? '/pos/checkout' : '/pos/invoices/${x.invoice['id']}/exchange',
      'body': x == null ? body : {'returns': x.returns, 'reason': x.reason, 'leftover': leftover, 'cart': body},
      'key': key, 'total': '${quote!['total']}', 'change': fromFils(change > zero ? change : zero), 'at': DateTime.now().toUtc().toIso8601String(), 'exchange': x != null,
    };
    busy = true;
    _tell();
    // written down before it is sent: a flat battery or a closed app must not leave a sale nobody knows about
    // (in the secure storage: it may hold a gift card's number)
    try {
      await SecretStore.write(_attemptKey, jsonEncode(attempt));
    } catch (_) {/* no such place on this device: it is remembered while the app is open */}
    return _send(attempt, headers);
  }

  /// The same request, with the same key: the server answers with the invoice it made then, or makes it now.
  Future<J> sendAgain({Map<String, String> headers = const {}}) => _send(unfinished!, headers);

  Future<J> _send(J attempt, Map<String, String> headers) async {
    final before = unfinished != null; // sent already, and nobody knows what became of it
    busy = true;
    _tell();
    try {
      final inv = asJ(await api.post('${attempt['path']}', attempt['body'], '${attempt['key']}', headers));
      a.offline = false;
      await _settled();
      _clear();
      await _keep();
      a.refreshShift();
      return inv;
    } catch (e) {
      if (noAnswer(e)) {
        unfinished = attempt;
        if (e is ApiError && e.status == 0) a.offline = true;
        throw ApiError(0, 'no_answer');
      }
      if (e is! ApiError) {
        unfinished = attempt; // an answer that could not be read is not a refusal
        throw ApiError(0, 'no_answer');
      }
      if (before && !refused(e)) rethrow; // it stays as it is
      await _settled(); // a clear no: nothing was sold, the cart is free again
      await _keep();
      rethrow;
    } finally {
      busy = false;
      a.notify();
      _tell();
    }
  }

  /// A request cut off half way at the server never answers. After ten minutes, with internet, whoever may take goods out of a cart
  /// can close it here once they have looked for it in the invoices. The server writes down who did.
  bool get canClose => unfinished != null && !offline && DateTime.now().toUtc().difference(DateTime.parse('${unfinished!['at']}')) > const Duration(minutes: 10);

  Future<void> closeUnanswered({Map<String, String> headers = const {}}) async {
    final u = unfinished!;
    await api.post('/pos/voids', {
      'branch_id': branch, 'kind': 'cart', 'total': u['total'],
      'items': ['unanswered sale ${u['key']}', for (final l in asList(u['lines']).take(99)) cut('${(l['product'] as Map)['name_ar']} × ${l['qty']}'),
        for (final c in cardsIn(((u['body'] as Map)['cart'] ?? u['body'])['lines'])) 'gift card ${c['amount']}'].take(100).toList(),
    }, null, headers);
    await _settled();
    reset();
  }

  /// Whether the unanswered sale can be kept on this device instead. An exchange, a gift card and the like need the server.
  bool get canKeepHere {
    final u = unfinished;
    if (u == null || u['exchange'] == true || cardsIn((u['body'] as Map)['lines']).isNotEmpty || a.deviceBranch != branch || shop == null) return false;
    final b = _billOf(u);
    return b != null && b.problems.isEmpty && fromFils(b.total) == u['total'] &&
        asList((u['body'] as Map)['payments']).every((p) => const {'cash', 'knet', 'transfer', 'custom'}.contains(p['method']));
  }

  Bill? _billOf(J u) {
    final s = shop!, body = asJ(u['body']), who = s.customers.where((c) => c['id'] == body['customer_id']).firstOrNull;
    if (body['customer_id'] != null && who == null) return null;
    return s.bill([for (final l in asList(u['lines'])) CartLine.fromJson(l)], group: who?['group'] as int?, coupon: '${body['coupon_code'] ?? ''}',
        points: (body['redeem_points'] ?? 0) as int, customerPoints: (who?['points'] ?? 0) as int, boss: true);
  }

  /// Keeps the unanswered sale as a receipt of this device. It carries the first request's key, so the server sells it once.
  Future<J> keepHere() {
    final u = unfinished!, body = asJ(u['body']);
    return _store([for (final l in asList(u['lines'])) CartLine.fromJson(l)], _billOf(u)!, asList(body['payments']), u['customer'] == null ? null : asJ(u['customer']), '${body['coupon_code'] ?? ''}',
        attempt: '${u['key']}');
  }

  Future<J> _saleHere() => _store(lines.toList(), bill!, roundCash(paymentsBody(pays, due), due, rounds(a)), customer, coupon);

  Future<J> _store(List<CartLine> cart, Bill b, List<J> payments, J? who, String code, {String? attempt}) async {
    busy = true;
    _tell();
    try {
      final used = b.coupon > zero ? code.trim().toUpperCase() : '', total = fromFils(b.total);
      final J p;
      try {
        p = await a.store.add({
          'lines': Shop.receiptLines(cart, b), 'payments': payments, 'customer_id': who?['id'], 'beneficiary_id': null, 'coupon_code': used, 'redeem_points': b.points,
          'tip': '0', 'tip_staff_id': null,
        }, total, attempt: attempt);
      } on ApiError {
        rethrow;
      } catch (_) {
        throw ApiError(0, 'offline_save_failed'); // nothing is printed for a sale that was not kept
      }
      // it is safe on the device from here on; the rest only keeps the screen up to date
      final inv = <String, dynamic>{
        'number': p['ref'], 'offline': true, 'issued_at': DateTime.now().toUtc().toIso8601String(), 'total': total, 'tip': '0.000', 'customer_name': who?['full_name'], 'customer_phone': who?['phone'],
        'discount_total': fromFils(b.discount), 'tax_total': b.tax == null ? null : fromFils(b.tax!), 'payments': payments,
        'lines': [
          for (final (i, l) in cart.indexed)
            {
              'name_ar': l.product['name_ar'], 'name_en': l.product['name_en'], 'qty': 1, 'quantity': b.lines[i].qty, 'unit_name': l.unit?['name_ar'] ?? l.product['unit_name'],
              'line_total': fromFils(b.lines[i].total),
            }
        ],
      };
      try {
        shop!.take(cart, b, coupon: used, customerId: who?['id'] as int?);
        await a.snapshots.save(branch!, shop!.bundle);
      } catch (_) {}
      await _settled();
      _clear();
      await _keep();
      await a.loadDevice();
      return inv;
    } finally {
      busy = false;
      a.notify();
      _tell();
    }
  }

  // ---------- carts put aside ----------
  Future<void> hold(String label) async {
    await api.post('/pos/held?branch_id=$branch', {'label': label.trim(), 'cart': saved, 'total': '${quote?['total'] ?? '0'}'});
    reset();
  }

  /// Takes a held cart back. What is on the counter now is put aside, not lost.
  Future<void> resume(J held) async {
    if (cards.isNotEmpty) throw ApiError(0, 'cards_not_held');
    if (lines.isNotEmpty) await hold('');
    final r = asJ(await api.post('/pos/held/${held['id']}/resume'));
    _clear();
    _fill(asJ(r['cart']));
    changed();
    if (customer != null) _wallet();
  }

  void startExchange(Exchange x) {
    _clear();
    exchange = x;
    changed();
  }
}
