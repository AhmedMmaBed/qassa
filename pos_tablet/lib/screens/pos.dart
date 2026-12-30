// The till: services and products on one side, the invoice on the other. Totals always come from the server
// (/pos/quote: branch prices, coupons, packages); the sale is one POST /pos/checkout with an idempotency key.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:kuw1_ui/kuw1_ui.dart' show Brand;
import 'package:shared_preferences/shared_preferences.dart';

import '../api.dart';
import '../l10n.dart';
import '../printer.dart';
import '../receipts.dart';
import '../state.dart';
import '../whatsapp.dart';
import '../numpad.dart';
import '../retail/rounding.dart';

class Line {
  Line({required this.kind, required this.item, this.staffId, this.openPrice = false});
  final String kind; // service | product
  final J item;
  int qty = 1;
  int? staffId;
  final bool openPrice;
  final price = TextEditingController();
  final discount = TextEditingController();
  final key = UniqueKey();
}

int fils(String v) => ((double.tryParse(v.trim().replaceAll(',', '.')) ?? 0) * 1000).round();
String kd(int f) => (f / 1000).toStringAsFixed(3);

class PosScreen extends StatefulWidget {
  const PosScreen({super.key, required this.app, required this.goShift});
  final AppState app;
  final VoidCallback goShift;
  @override
  State<PosScreen> createState() => _PosScreenState();
}

class _PosScreenState extends State<PosScreen> {
  AppState get a => widget.app;
  final q = TextEditingController(), coupon = TextEditingController(), tip = TextEditingController();
  final ref = TextEditingController(), tendered = TextEditingController(), cashPart = TextEditingController(), knetPart = TextEditingController();
  dynamic cat = 'all'; // 'all' | 'products' | category id
  final lines = <Line>[];
  J? customer;
  int? beneficiary;
  int? invStaff, tipStaff;
  bool showCart = false;
  final waPhone = TextEditingController();
  String mode = 'cash';
  J? quote;
  String? quoteError;
  bool quoting = false, busy = false;
  Timer? _debounce;
  int _asked = 0;
  final refFocus = FocusNode(), cartScroll = ScrollController();
  String saleKey = newKey();

  void changed() {
    _asked++;
    // the old total is no longer this cart's: nothing is sold until the new one is here
    setState(() => quoting = lines.isNotEmpty && !pricesMissing);
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 350), _quote);
  }

  Map<String, dynamic> _line(Line l) => {
        l.kind == 'service' ? 'service_id' : 'product_id': l.item['id'],
        'qty': l.qty,
        'discount': l.discount.text.trim().isEmpty ? '0' : l.discount.text.trim(),
        'staff_id': l.kind == 'service' ? (a.perInvoiceStaff ? invStaff : l.staffId) : null,
        if (l.openPrice) 'unit_price': l.price.text.trim().isEmpty ? null : l.price.text.trim(),
      };

  Map<String, dynamic> get cart => {
        'branch_id': a.branch?['id'],
        'customer_id': customer?['id'],
        'beneficiary_id': beneficiary,
        'coupon_code': coupon.text.trim(),
        'lines': lines.map(_line).toList(),
      };

  bool get pricesMissing => lines.any((l) => l.openPrice && fils(l.price.text) <= 0);

  Future<void> _quote() async {
    if (lines.isEmpty) { setState(() { quote = null; quoteError = null; }); return; }
    if (pricesMissing) { setState(() { quote = null; quoteError = 'price_required'; }); return; }
    final mine = _asked;
    setState(() => quoting = true);
    try {
      final r = asJ(await a.api.post('/pos/quote', cart));
      if (!mounted || mine != _asked) return; // the cart has changed since
      setState(() { quote = r; quoteError = null; });
    } catch (e) {
      if (!mounted || mine != _asked) return;
      // no internet: price the cart from the catalogue kept on the tablet
      if (e is ApiError && e.status == 0) {
        setState(() { quote = _localQuote(); quoteError = null; });
      } else {
        setState(() { quote = null; quoteError = '$e'; });
      }
    } finally {
      if (mounted && mine == _asked) setState(() => quoting = false);
    }
  }

  int get total => quote == null ? 0 : fils('${quote!['total']}');
  int get tipF => fils(tip.text);

  List<Map<String, dynamic>> payments() {
    final due = kd(total);
    if (total == 0) return [];
    switch (mode) {
      case 'cash': return [{'method': 'cash', 'amount': due}];
      case 'knet': return [{'method': 'knet', 'amount': due, 'reference': ref.text.trim()}];
      case 'transfer': return [{'method': 'transfer', 'amount': due, 'reference': ref.text.trim()}];
      case 'split': return [
          if (fils(cashPart.text) > 0) {'method': 'cash', 'amount': kd(fils(cashPart.text))},
          if (fils(knetPart.text) > 0) {'method': 'knet', 'amount': kd(fils(knetPart.text)), 'reference': ref.text.trim()},
        ];
      default:
        if (mode.startsWith('custom:')) return [{'method': 'custom', 'method_id': int.parse(mode.substring(7)), 'amount': due, 'reference': ref.text.trim()}];
        return fils(tendered.text) > 0 ? [{'method': 'cash', 'amount': kd(fils(tendered.text))}] : []; // credit: optional part now
    }
  }

  /// What rounding adds to the cash (or takes from it).
  int get extra => cashExtra(payments(), BigInt.from(total), rounds(a)).toInt();

  bool get cashOverLimit => a.overCashLimit(quote?['total']) && payments().any((p) => p['method'] == 'cash');
  bool get knetRef => a.salonSettings?['knet_reference'] != false;
  bool get customNeedsRef => mode.startsWith('custom:') && a.activePayMethods.any((m) => 'custom:${m['id']}' == mode && m['needs_reference'] == true);

  String? get blocker {
    if (a.shift == null) return 'no_open_session';
    if (lines.isEmpty) return '';
    if (pricesMissing) return 'price_required';
    if (quote == null || quoting) return '';
    if ((mode == 'transfer' || customNeedsRef || (knetRef && (mode == 'knet' || (mode == 'split' && fils(knetPart.text) > 0)))) && ref.text.trim().isEmpty) return 'payment_reference_required';
    if (mode == 'split' && fils(cashPart.text) + fils(knetPart.text) != total) return 'split';
    if (tipF > 0 && (tipStaff ?? invStaff) == null) return 'tip';
    if (cashOverLimit && !a.offline) return 'cash_over_limit';   // without internet it is a warning: the sale must not be lost
    return null;
  }

  void add(String kind, J item) {
    if (kind == 'product' && (double.tryParse('${(item['stock'] as Map?)?['qty'] ?? 0}') ?? 0) <= 0) return;
    final open = item['open_price'] == true;
    final same = lines.where((l) => l.kind == kind && l.item['id'] == item['id'] && !open).firstOrNull;
    if (same != null) {
      same.qty++;
    } else {
      final staff = kind == 'service' ? a.staffFor(item['id'] as int) : <J>[];
      lines.add(Line(kind: kind, item: item, openPrice: open, staffId: staff.length == 1 ? staff.first['id'] as int : null));
    }
    changed();
  }

  void reset() {
    lines.clear();
    customer = null; beneficiary = null; invStaff = null; tipStaff = null;
    for (final c in [coupon, tip, ref, tendered, cashPart, knetPart, waPhone]) { c.clear(); }
    mode = 'cash'; quote = null; quoteError = null; saleKey = newKey();
    _debounce?.cancel(); _asked++; quoting = false;
    setState(() {});
  }

  int _unit(Line l) => l.openPrice ? fils(l.price.text)
      : fils('${l.kind == 'service' ? (l.item['current_price'] ?? 0) : (l.item['sale_price'] ?? 0)}');

  J _localQuote() {
    final ls = [for (final l in lines) {'total': kd(_unit(l) * l.qty)}];
    final t = kd(lines.fold<int>(0, (s, l) => s + _unit(l) * l.qty));
    return {'subtotal': t, 'total': t, 'discount_total': '0.000', 'lines': ls, 'offline': true};
  }

  /// Keep the sale on the tablet; it is sent when the connection returns.
  Future<J> _saveOffline(J body) async {
    final q = _localQuote();
    final p = await a.store.add(body, q['total'] as String, attempt: saleKey); // the server may have sold it already
    await a.loadDevice();
    String? staffName(int? id, String f) => id == null ? null : '${a.staff.where((x) => x['id'] == id).firstOrNull?[f] ?? ''}';
    return {
      'number': p['ref'], 'issued_at': DateTime.now().toUtc().toIso8601String(), 'total': q['total'], 'discount_total': '0.000', 'tip': '0.000',
      'payments': body['payments'], 'offline': true,
      'lines': [
        for (final l in lines) {
          'name_ar': l.item['name_ar'], 'name_en': l.item['name_en'] ?? '', 'qty': l.qty, 'line_total': kd(_unit(l) * l.qty),
          'staff_name_ar': staffName(a.perInvoiceStaff ? invStaff : l.staffId, 'full_name_ar'),
          'staff_name_en': staffName(a.perInvoiceStaff ? invStaff : l.staffId, 'full_name_en'),
        }
      ],
    };
  }

  // ---------- one press (D-023) ----------
  bool get onePress => a.salonSettings?['till_one_press'] == true && total > 0 && mode != 'split';

  /// Whether the button of [m] may be pressed: only a missing approval number is asked for after the press.
  bool mayPress(String m) {
    final was = mode;
    mode = m;
    final why = blocker;
    mode = was;
    return !busy && (why == null || why == 'payment_reference_required');
  }

  Future<void> payWhole(String m) async {
    if (!mayPress(m)) return;
    setState(() {
      if (mode != 'knet') ref.clear(); // a number typed for another method is not KNET's
      mode = m;
      tendered.clear();
    });
    if (blocker == null) return checkout();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (cartScroll.hasClients) cartScroll.jumpTo(cartScroll.position.maxScrollExtent);
      refFocus.requestFocus();
    });
  }

  Future<void> checkout() async {
    if (busy) return;
    setState(() => busy = true);
    try {
      final body = {
        ...cart,
        'expected_total': quote?['total'],
        'tip': tipF > 0 ? kd(tipF) : '0',
        'tip_staff_id': tipF > 0 ? (tipStaff ?? invStaff) : null,
        'payments': roundCash(payments(), BigInt.from(total), rounds(a)),
      };
      J inv;
      try {
        inv = asJ(await a.api.post('/pos/checkout', body, saleKey));
      } on ApiError catch (e) {
        if (e.status != 0) rethrow;
        inv = await _saveOffline(body);
      }
      final changeDue = mode == 'cash' && fils(tendered.text) > total + extra ? fils(tendered.text) - total - extra : 0;
      final wa = customer == null ? fullNumber(a.countryCode, waPhone.text) : '';
      reset();
      a.refreshBranch();
      if (!mounted) return;
      final auto = (await SharedPreferences.getInstance()).getBool('autoPrint') ?? true;
      if (auto) _print(inv);
      if (wa.isNotEmpty && inv['offline'] != true) {
        sendFromSalon(a, inv, wa).then((to) => _toast('${tr('whatsappSent')} $to'), onError: (e) => _toast('${tr('whatsapp')}: ${errText(e)}'));
      }
      if (!mounted) return;
      _receiptDialog(inv, changeDue);
    } catch (e) {
      if (mounted) _toast(errText(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> _print(J inv) async {
    try {
      final s = await PrinterSettings.load();
      if (s.link == Link.none) { _toast(tr('noPrinter')); return; }
      await printRows(s, invoiceRows(a, inv));
    } catch (e) {
      _toast('${tr('printFailed')}: $e');
    }
  }

  void _toast(String t) => ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t)));

  void _receiptDialog(J inv, int changeDue) => showDialog<void>(
        context: context,
        builder: (c) => AlertDialog(
          title: Text('${tr('saleDone')} · ${inv['number']}${inv['offline'] == true ? ' · ${tr('savedOffline')}' : ''}'),
          content: SizedBox(width: 380, child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            for (final l in asList(inv['lines'])) _kv('${l['qty'] > 1 ? '${l['qty']}× ' : ''}${a.lang == 'en' && '${l['name_en']}'.isNotEmpty ? l['name_en'] : l['name_ar']}', kwd(l['line_total'])),
            const Divider(),
            _kv(tr('total'), kwd(inv['total']), bold: true),
            if (changeDue > 0) _kv(tr('change'), kwd(kd(changeDue)), bold: true, color: const Color(0xFF14713A)),
          ])),
          actions: [
            OutlinedButton.icon(onPressed: () => sendWhatsApp(context, a, inv), icon: const Icon(Icons.chat), label: Text(tr('whatsapp'))),
            OutlinedButton.icon(onPressed: () => _print(inv), icon: const Icon(Icons.print), label: Text(tr('print'))),
            FilledButton(onPressed: () => Navigator.pop(c), child: Text(tr('done'))),
          ],
        ),
      );

  Widget _kv(String k, String v, {bool bold = false, Color? color}) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 3),
        child: Row(children: [
          Expanded(child: Text(k, style: TextStyle(fontWeight: bold ? FontWeight.w800 : FontWeight.w400, color: color))),
          Text(v, textDirection: TextDirection.ltr, style: TextStyle(fontWeight: bold ? FontWeight.w800 : FontWeight.w600, color: color)),
        ]),
      );

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: a,
      builder: (context, _) => Stack(children: [
        Positioned.fill(child: _catalog()),
        if (showCart) ...[
          Positioned.fill(child: GestureDetector(onTap: () => setState(() => showCart = false), child: Container(color: Colors.black26))),
          PositionedDirectional(top: 0, bottom: 0, end: 0, width: MediaQuery.sizeOf(context).width < 440 ? MediaQuery.sizeOf(context).width : 440,
              child: Material(elevation: 12, child: _cart())),
        ] else
          PositionedDirectional(bottom: 20, end: 20, child: FloatingActionButton.extended(
            onPressed: () => setState(() => showCart = true),
            backgroundColor: Brand.blue, foregroundColor: Colors.white,
            icon: Badge(label: Text('${lines.length}'), isLabelVisible: lines.isNotEmpty, child: const Icon(Icons.receipt_long)),
            label: Text(quote == null || lines.isEmpty ? tr('invoice') : '${tr('invoice')} · ${kwd(kd(total))}',
                style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
          )),
      ]),
    );
  }

  // ---------- catalogue ----------
  Widget _catalog() {
    final term = q.text.trim().toLowerCase();
    bool match(J x) => term.isEmpty || a.name(x).toLowerCase().contains(term);
    final showProducts = cat == 'products';
    final svcs = a.branchServices.where((s) => (cat == 'all' || s['category'] == cat) && match(s)).toList();
    final prods = a.sellableProducts.where(match).toList();
    return Column(children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
        child: TextField(controller: q, onChanged: (_) => setState(() {}),
            decoration: InputDecoration(prefixIcon: const Icon(Icons.search), hintText: tr('search'), filled: true, fillColor: Colors.white)),
      ),
      SizedBox(
        height: 44,
        child: ListView(scrollDirection: Axis.horizontal, padding: const EdgeInsets.symmetric(horizontal: 12), children: [
          _chip(tr('all'), cat == 'all', () => setState(() => cat = 'all')),
          for (final c in a.branchCategories) _chip(a.name(c), cat == c['id'], () => setState(() => cat = c['id'])),
          if (a.sellableProducts.isNotEmpty) _chip(tr('products'), showProducts, () => setState(() => cat = 'products')),
        ]),
      ),
      Expanded(
        child: GridView.extent(
          maxCrossAxisExtent: 190, childAspectRatio: 1.05, padding: const EdgeInsets.all(12), mainAxisSpacing: 10, crossAxisSpacing: 10,
          children: showProducts
              ? [for (final p in prods) _tile(a.name(p), p['open_price'] == true ? tr('openPrice') : kwd(p['sale_price']),
                  'stock: ${(p['stock'] as Map?)?['qty'] ?? 0}', Icons.inventory_2_outlined, () => add('product', p),
                  enabled: (double.tryParse('${(p['stock'] as Map?)?['qty'] ?? 0}') ?? 0) > 0)]
              : [for (final s in svcs) _tile(a.name(s), s['open_price'] == true ? tr('openPrice') : s['current_price'] != null ? kwd(s['current_price']) : '—',
                  '${s['duration_minutes']} ${isAr ? 'دقيقة' : 'min'}', Icons.content_cut, () => add('service', s),
                  enabled: s['open_price'] == true || s['current_price'] != null)],
        ),
      ),
    ]);
  }

  Widget _chip(String t, bool on, VoidCallback f) => Padding(
        padding: const EdgeInsets.symmetric(horizontal: 4),
        child: ChoiceChip(label: Text(t), selected: on, onSelected: (_) => f()),
      );

  Widget _tile(String title, String price, String sub, IconData icon, VoidCallback onTap, {bool enabled = true}) => Opacity(
        opacity: enabled ? 1 : .45,
        child: Material(
          color: Colors.white,
          borderRadius: BorderRadius.circular(16),
          child: InkWell(
            borderRadius: BorderRadius.circular(16),
            onTap: enabled ? onTap : null,
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                CircleAvatar(backgroundColor: const Color(0xFFE3EDFD), child: Icon(icon, color: Brand.blue)),
                const Spacer(),
                Text(title, maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(fontWeight: FontWeight.w700)),
                Text(sub, style: const TextStyle(fontSize: 12, color: Colors.black54)),
                Text(price, style: const TextStyle(fontWeight: FontWeight.w800, color: Brand.blueDeep)),
              ]),
            ),
          ),
        ),
      );

  // ---------- invoice ----------
  Widget _cart() {
    final b = blocker;
    final ql = quote == null ? <J>[] : asList(quote!['lines']);
    return Container(
      color: Colors.white,
      child: Column(children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 8, 4),
          child: Row(children: [
            Text(tr('invoice'), style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
            const Spacer(),
            TextButton(onPressed: reset, child: Text(tr('clear'), style: const TextStyle(color: Colors.red))),
            IconButton(onPressed: () => setState(() => showCart = false), icon: const Icon(Icons.close)),
          ]),
        ),
        Expanded(
          child: ListView(controller: cartScroll, padding: const EdgeInsets.symmetric(horizontal: 16), children: [
            _customerBox(),
            if (a.perInvoiceStaff && lines.any((l) => l.kind == 'service')) ...[
              const SizedBox(height: 8),
              _staffPicker(tr('staffAll'), invStaff, a.branchStaff, (v) { invStaff = v; tipStaff ??= v; changed(); }),
            ],
            const SizedBox(height: 8),
            if (lines.isEmpty) Padding(padding: const EdgeInsets.all(24), child: Text(tr('tapToAdd'), textAlign: TextAlign.center, style: const TextStyle(color: Colors.black45))),
            for (var i = 0; i < lines.length; i++) _lineCard(lines[i], i < ql.length ? '${ql[i]['total']}' : null),
            const SizedBox(height: 8),
            const Divider(height: 24),
            if (quote != null) ...[
              _kv(tr('subtotal'), kwd(quote!['subtotal'])),
              if (quote!['discount_total'] != '0.000') _kv(tr('discount'), '-${kwd(quote!['discount_total'])}'),
            ],
            if (quoteError != null && quoteError != 'price_required') Text(errText(quoteError!), style: const TextStyle(color: Colors.red)),
            _kv(tr('total'), quote == null ? '—' : kwd(kd(total + tipF)), bold: true),
            const SizedBox(height: 8),
            _payment(),
          ]),
        ),
        Padding(
          padding: const EdgeInsets.all(16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (a.shift == null)
              Padding(padding: const EdgeInsets.only(bottom: 8), child: Row(children: [
                const Icon(Icons.lock, color: Colors.red, size: 18), const SizedBox(width: 6),
                Expanded(child: Text(tr('shiftClosed'), style: const TextStyle(color: Colors.red))),
                if (a.can('cash.session.open')) TextButton(onPressed: widget.goShift, child: Text(tr('openShift'))),
              ])),
            if (b != null && b.isNotEmpty && b != 'no_open_session' && b != 'split' && b != 'tip')
              Padding(padding: const EdgeInsets.only(bottom: 6), child: Text(errText(b), style: const TextStyle(color: Colors.red, fontSize: 13))),
            if (onePress) Padding(padding: const EdgeInsets.only(bottom: 8), child: Row(children: [
              for (final (m, icon) in const [('cash', Icons.payments_outlined), ('knet', Icons.credit_card)]) ...[
                if (m == 'knet') const SizedBox(width: 8),
                Expanded(child: FilledButton(
                  key: ValueKey('one-$m'),
                  style: FilledButton.styleFrom(backgroundColor: Brand.blue, foregroundColor: Colors.white, minimumSize: const Size(0, 58), padding: const EdgeInsets.symmetric(horizontal: 10)),
                  onPressed: mayPress(m) ? () => payWhole(m) : null,
                  child: FittedBox(fit: BoxFit.scaleDown, child: Row(mainAxisSize: MainAxisSize.min, children: [Icon(icon), const SizedBox(width: 8), Text(m == 'cash' ? oneCashText(BigInt.from(total), rounds(a)) : tr('m_knet'), style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w800))])),
                )),
              ],
            ])),
            FilledButton(
              style: FilledButton.styleFrom(backgroundColor: Brand.blue, foregroundColor: Colors.white, minimumSize: const Size.fromHeight(58)),
              onPressed: b == null && !busy ? checkout : null,
              child: busy ? const CircularProgressIndicator() : Text(tr('checkout'), style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
            ),
          ]),
        ),
      ]),
    );
  }

  Widget _staffPicker(String label, int? value, List<J> list, ValueChanged<int?> onChanged) => DropdownButtonFormField<int>(
        initialValue: list.any((p) => p['id'] == value) ? value : null,
        isExpanded: true,
        decoration: InputDecoration(labelText: label),
        items: [for (final p in list) DropdownMenuItem(value: p['id'] as int, child: Text(a.name(p)))],
        onChanged: onChanged,
      );

  Widget _lineCard(Line l, String? lineTotal) => Card(
        key: l.key,
        color: const Color(0xFFF3F7FC),
        elevation: 0,
        margin: const EdgeInsets.symmetric(vertical: 4),
        child: Padding(
          padding: const EdgeInsets.all(10),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Row(children: [
              Expanded(child: Text(a.name(l.item), style: const TextStyle(fontWeight: FontWeight.w700))),
              Text(lineTotal == null ? '…' : kwd(lineTotal), textDirection: TextDirection.ltr),
            ]),
            const SizedBox(height: 6),
            Row(children: [
              if (l.kind == 'service' && !a.perInvoiceStaff)
                Expanded(child: DropdownButton<int>(
                  isExpanded: true, isDense: true, hint: Text(tr('staff')),
                  value: a.staffFor(l.item['id'] as int).any((p) => p['id'] == l.staffId) ? l.staffId : null,
                  items: [for (final p in a.staffFor(l.item['id'] as int)) DropdownMenuItem(value: p['id'] as int, child: Text(a.name(p)))],
                  onChanged: (v) { l.staffId = v; changed(); },
                ))
              else
                const Spacer(),
              IconButton(icon: const Icon(Icons.remove_circle_outline), onPressed: () { if (l.qty > 1) { l.qty--; } else { lines.remove(l); } changed(); }),
              Text('${l.qty}', style: const TextStyle(fontWeight: FontWeight.w700)),
              IconButton(icon: const Icon(Icons.add_circle_outline), onPressed: l.openPrice ? null : () { l.qty++; changed(); }),
            ]),
            Row(children: [
              if (l.openPrice) ...[
                Expanded(child: NumField(controller: l.price, autofocus: true, textDirection: TextDirection.ltr,
                    keyboardType: const TextInputType.numberWithOptions(decimal: true), onChanged: (_) => changed(),
                    decoration: InputDecoration(labelText: tr('enterPrice'), fillColor: Colors.white, filled: true))),
                const SizedBox(width: 8),
              ],
            ]),
          ]),
        ),
      );

  Widget _customerBox() {
    if (customer != null) {
      final bens = asList(customer!['beneficiaries']);
      return Card(
        elevation: 0, color: const Color(0xFFEAFBF2),
        child: ListTile(
          leading: const Icon(Icons.person),
          title: Text('${customer!['full_name']}'),
          subtitle: bens.length > 1
              ? DropdownButton<int>(isDense: true, value: beneficiary, items: [for (final x in bens) DropdownMenuItem(value: x['id'] as int, child: Text('${x['full_name']}'))],
                  onChanged: (v) { beneficiary = v; changed(); })
              : Text('+${customer!['phone']}', textDirection: TextDirection.ltr),
          trailing: IconButton(icon: const Icon(Icons.close), onPressed: () { customer = null; beneficiary = null; changed(); }),
        ),
      );
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      OutlinedButton.icon(onPressed: _pickCustomer, icon: const Icon(Icons.person_search), label: Text(tr('customer'))),
      const SizedBox(height: 8),
      // a walk-in without a saved customer can still get the receipt on WhatsApp
      NumField(controller: waPhone, keyboardType: TextInputType.phone, textDirection: TextDirection.ltr,
          decoration: InputDecoration(labelText: tr('waReceiptPhone'), prefixText: '+${a.countryCode} ', prefixIcon: const Icon(Icons.chat_outlined), isDense: true)),
    ]);
  }

  Future<void> _pickCustomer() async {
    final picked = await showDialog<J>(context: context, builder: (_) => _CustomerDialog(app: a));
    if (picked == null) return;
    customer = picked;
    final bens = asList(picked['beneficiaries']);
    beneficiary = bens.where((b) => b['relation'] != 'self').firstOrNull?['id'] as int? ?? (bens.isNotEmpty ? bens.first['id'] as int : null);
    changed();
  }

  Widget _payment() {
    const modes = ['cash', 'knet'];
    final changeDue = fils(tendered.text) - total - extra;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text(tr('payBy'), style: const TextStyle(fontWeight: FontWeight.w700)),
      const SizedBox(height: 6),
      Wrap(spacing: 6, runSpacing: 6, children: [
        for (final m in modes) ChoiceChip(label: Text(tr('m_$m')), selected: mode == m, onSelected: (_) => setState(() => mode = m)),
        for (final m in a.activePayMethods) ChoiceChip(label: Text(a.ownMethodName({'method': 'custom:${m['id']}'}) ?? ''),
            selected: mode == 'custom:${m['id']}', onSelected: (_) => setState(() => mode = 'custom:${m['id']}')),
      ]),
      const SizedBox(height: 8),
      if (roundingText(BigInt.from(extra), BigInt.from((mode == 'split' ? fils(cashPart.text) : total) + extra)) case final r?) Padding(padding: const EdgeInsets.only(bottom: 8), child: Text(r, style: const TextStyle(fontWeight: FontWeight.w700))),
      if (mode == 'cash') ...[
        NumField(controller: tendered, textDirection: TextDirection.ltr, keyboardType: const TextInputType.numberWithOptions(decimal: true),
            onChanged: (_) => setState(() {}), decoration: InputDecoration(labelText: tr('tendered'))),
        if (tendered.text.isNotEmpty && quote != null && changeDue >= 0) _kv(tr('change'), kwd(kd(changeDue)), bold: true, color: const Color(0xFF14713A)),
      ],
      if (mode == 'split')
        Row(children: [
          Expanded(child: NumField(controller: cashPart, textDirection: TextDirection.ltr, keyboardType: const TextInputType.numberWithOptions(decimal: true),
              onChanged: (_) => setState(() {}), decoration: InputDecoration(labelText: tr('cashPart')))),
          const SizedBox(width: 8),
          Expanded(child: NumField(controller: knetPart, textDirection: TextDirection.ltr, keyboardType: const TextInputType.numberWithOptions(decimal: true),
              onChanged: (_) => setState(() {}), decoration: InputDecoration(labelText: tr('knetPart')))),
        ]),
      if (mode == 'transfer' || (knetRef && (mode == 'knet' || mode == 'split')) || customNeedsRef) ...[
        const SizedBox(height: 8),
        TextField(controller: ref, focusNode: refFocus, textDirection: TextDirection.ltr, onChanged: (_) => setState(() {}),
            decoration: InputDecoration(labelText: mode == 'transfer' ? tr('transferRef') : mode.startsWith('custom:') ? tr('txRef') : tr('approval'))),
      ],
      if (cashOverLimit && a.offline)
        Padding(padding: const EdgeInsets.only(top: 8), child: Text(errText('cash_over_limit'), style: const TextStyle(color: Colors.red, fontSize: 13))),
      if (mode == 'credit')
        NumField(controller: tendered, textDirection: TextDirection.ltr, keyboardType: const TextInputType.numberWithOptions(decimal: true),
            onChanged: (_) => setState(() {}), decoration: InputDecoration(labelText: tr('payNow'))),
    ]);
  }
}

/// Find a customer by name or mobile, or add a new one (name + mobile).
class _CustomerDialog extends StatefulWidget {
  const _CustomerDialog({required this.app});
  final AppState app;
  @override
  State<_CustomerDialog> createState() => _CustomerDialogState();
}

class _CustomerDialogState extends State<_CustomerDialog> {
  final q = TextEditingController(), name = TextEditingController(), phone = TextEditingController();
  List<J> found = [];
  bool adding = false, busy = false;
  String? error;
  Timer? t;

  void search(String v) {
    t?.cancel();
    t = Timer(const Duration(milliseconds: 300), () async {
      if (v.trim().length < 2) { setState(() => found = []); return; }
      try {
        final r = asList(await widget.app.api.get('/customers?q=${Uri.encodeQueryComponent(v.trim())}'));
        if (mounted) setState(() => found = r);
      } catch (_) {}
    });
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(adding ? tr('newCustomer') : tr('customer')),
        content: SizedBox(
          width: 420,
          child: adding
              ? Column(mainAxisSize: MainAxisSize.min, children: [
                  TextField(controller: name, decoration: InputDecoration(labelText: tr('fullName'))),
                  const SizedBox(height: 8),
                  NumField(controller: phone, textDirection: TextDirection.ltr, keyboardType: TextInputType.phone, decoration: InputDecoration(labelText: tr('phone'), hintText: '5xxxxxxx')),
                  if (error != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text(error!, style: const TextStyle(color: Colors.red))),
                ])
              : Column(mainAxisSize: MainAxisSize.min, children: [
                  TextField(controller: q, autofocus: true, onChanged: search, decoration: InputDecoration(prefixIcon: const Icon(Icons.search), hintText: tr('customerSearch'))),
                  const SizedBox(height: 8),
                  ConstrainedBox(constraints: const BoxConstraints(maxHeight: 320), child: ListView(shrinkWrap: true, children: [
                    for (final c in found)
                      ListTile(title: Text('${c['full_name']}'), subtitle: Text('+${c['phone']}', textDirection: TextDirection.ltr), onTap: () => Navigator.pop(context, c)),
                  ])),
                ]),
        ),
        actions: adding
            ? [
                TextButton(onPressed: () => setState(() => adding = false), child: Text(tr('cancel'))),
                FilledButton(onPressed: busy ? null : _create, child: Text(tr('add'))),
              ]
            : [
                TextButton(onPressed: () => setState(() => adding = true), child: Text(tr('newCustomer'))),
                TextButton(onPressed: () => Navigator.pop(context), child: Text(tr('cancel'))),
              ],
      );

  Future<void> _create() async {
    setState(() { busy = true; error = null; });
    try {
      final c = asJ(await widget.app.api.post('/customers', {'full_name': name.text.trim(), 'phone': phone.text.trim()}));
      if (mounted) Navigator.pop(context, c);
    } catch (e) {
      setState(() => error = errText(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }
}
