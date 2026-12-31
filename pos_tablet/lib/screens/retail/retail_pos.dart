// The shop's till: scan or pick, the cart, and paying. What it does is in retail/till.dart; this is how it looks, from a phone to a
// wide till. Nothing moves by itself here: no animation while selling.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:kuw1_hardware/kuw1_hardware.dart';
import 'package:kuw1_ui/kuw1_ui.dart';

import '../../l10n.dart';
import '../../retail/cart.dart';
import '../../retail/gift.dart';
import '../../retail/money.dart';
import '../../retail/till.dart';
import '../../state.dart';
import 'dialogs.dart';
import 'gift.dart';
import 'pay.dart';
import '../../retail/rounding.dart';

class RetailPos extends StatefulWidget {
  const RetailPos({super.key, required this.app, required this.till, required this.goShift});
  final AppState app;
  final Till till;
  final VoidCallback goShift;
  @override
  State<RetailPos> createState() => _RetailPosState();
}

class _RetailPosState extends State<RetailPos> {
  AppState get a => widget.app;
  Till get t => widget.till;
  final box = TextEditingController();
  bool goods = false; // on a phone: the products instead of the cart
  final weighed = <String>{}; // lines whose weight was typed: the first time replaces the 1 it came in with

  @override
  void dispose() {
    box.dispose();
    super.dispose();
  }

  void scan(String code) {
    box.clear();
    setState(() {});
    t.scan(code, heard: (good) { if (!good) { HapticFeedback.heavyImpact(); SystemSound.play(SystemSoundType.alert); } }, ask: (p, {required model}) => WidgetsBinding.instance.addPostFrameCallback((_) {
          if (!mounted) return;
          if (model) { pick(p); } else { _pieces(t.lines.where((l) => l.productId == p['id']).lastOrNull); }
        }));
  }

  Future<void> camera() async {
    final code = await Navigator.push<String>(context, MaterialPageRoute(builder: (_) => CameraScan(title: tr('camera'), torch: tr('torch'), failed: tr('cameraFailed'))));
    if (code != null && mounted) scan(code);
  }

  Future<void> pick(J p) async {
    if (t.locked) return;
    var x = p;
    if (p['type'] == 'variable') {
      final v = await pickVariant(context, t, p);
      if (v == null) return;
      x = v;
    }
    t.add(x);
    box.clear();
    if (mounted) setState(() {});
    if (x['track_serial'] == true) await _pieces(t.lines.where((l) => l.productId == x['id']).lastOrNull);
  }

  Future<void> _pieces(CartLine? l) async {
    if (l == null || !mounted || t.locked) return;
    final need = l.counted || !l.tracked ? null : (safe(l.qty) * l.factor ~/ (k * k)).toInt();
    final s = await pickPieces(context, t, l.product, l.serials, need: need);
    if (s == null) return;
    l.setSerials(s);
    t.changed();
  }

  // ---------- goods leaving the cart ----------
  bool get guarded => cardRule(a, 'void') == 'card';

  /// Reported to the server. Where the shop asks for the manager's card, they leave only once it has agreed.
  Future<void> drop(String kind, List<String> items, String total, VoidCallback then) async {
    if (items.isEmpty) return then();
    try {
      await withBoss(context, a, 'void', (headers) async {
        final sent = a.api.post('/pos/voids', {'branch_id': t.branch, 'kind': kind, 'items': items.map(cut).take(100).toList(), 'total': total}, null, headers);
        if (headers.isEmpty) {
          unawaited(sent.then((_) {}, onError: (_) {}));
        } else {
          await sent;
        }
        then();
      }, label: items.take(3).join('، '));
    } catch (e) {
      if (mounted) toast(context, errText(e));
    }
  }

  String worthOf(CartLine l) {
    final q = asList(t.quote?['lines']), i = t.lines.indexOf(l);
    return i >= 0 && i < q.length ? '${q[i]['total']}' : '0';
  }

  void remove(CartLine l) => drop('line', ['${nm(l.product)} × ${l.qty}'], worthOf(l), () { t.lines.remove(l); t.changed(); });

  void clear() {
    if (t.empty && t.exchange == null) return t.reset();
    drop('cart', [for (final l in t.lines) '${nm(l.product)} × ${l.qty}', for (final c in t.cards) cardWords(c.amount)], '${t.quote?['total'] ?? '0'}', t.reset);
  }

  Future<void> newCard() async {
    final c = await sellCard(context);
    if (c != null) t.addCard(c);
  }

  void removeCard(NewCard c) => drop('line', [cardWords(c.amount)], c.amount, () => t.dropCard(c));

  Future<void> goOnUnread() async {
    try {
      await withBoss(context, a, 'void', (h) => t.forgetUnread(headers: h));
    } catch (e) {
      if (mounted) toast(context, errText(e));
    }
  }

  void setQty(CartLine l, String v) {
    final q = trimQty(plain(v));
    if (!goodQty(q, l.decimals)) return toast(context, errText('qty_invalid'));
    final first = l.decimals > 0 && l.unitId == null && weighed.add(l.key), less = safe(q) < safe(l.qty);
    void put() { l.qty = q; t.changed(); }
    less && !first ? drop('line', ['${nm(l.product)} × ${l.qty} ${unitOf(l)} ← $q'], '0', put) : put();
  }

  void setUnit(CartLine l, int? id) {
    final was = l.unitId, before = l.size;
    l.unitId = id;
    final after = l.size;
    l.unitId = was;
    void put() { l.unitId = id; if (l.counted) l.setSerials(l.serials); t.changed(); }
    after < before ? drop('line', ['${nm(l.product)} × ${l.qty} ${unitOf(l)}'], '0', put) : put();
  }

  Future<void> editLine(CartLine l) async {
    if (t.locked) return;
    await showModalBottomSheet<void>(context: context, isScrollControlled: true, constraints: const BoxConstraints(maxWidth: 560), builder: (_) => _LineSheet(till: t, line: l,
        onQty: (v) => setQty(l, v), onUnit: (u) => setUnit(l, u), onRemove: () => remove(l), onPieces: () => _pieces(l)));
  }

  Future<void> pay() async {
    // an open price is asked for before anything else
    for (final l in t.lines.where((l) => l.unitPrice != null && safe(l.unitPrice) <= zero).toList()) {
      final v = await typeNumber(context, '${tr('enterPrice')}: ${nm(l.product)}', '');
      if (v == null) return;
      l.unitPrice = v;
      t.changed();
      if (!mounted) return;
    }
    final l = t.lines.where((l) => l.missing != 0).firstOrNull;
    if (l != null) return _pieces(l);
    if (mounted) await openPay(context, t);
  }

  /// One press finishes the invoice. What is still missing (an approval number, a card seen, a price) is asked for as always.
  Future<void> payWhole(String m) async {
    if (t.locked) return;
    t.payWhole(m);
    if (!t.canPay) return pay();
    try {
      final inv = await t.checkout();
      if (mounted) await afterSale(context, a, inv, zero);
    } catch (e) {
      if (!mounted || t.unfinished != null) return; // the till shows what to do about a sale without an answer
      bossCodes.contains('$e') ? await openPay(context, t, error: '$e') : toast(context, errText(e));
    }
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
      listenable: t,
      builder: (context, _) => OnScan(
          onCode: scan,
          child: LayoutBuilder(builder: (context, size) {
            if (t.unfinished != null) return Unanswered(till: t);
            if (t.unread) {
              return Notice(text: tr('unreadSale'), action: Wrap(spacing: 10, runSpacing: 10, alignment: WrapAlignment.center, children: [
                FilledButton(onPressed: t.open, child: Text(tr('retry'))),
                OutlinedButton(onPressed: goOnUnread, child: Text(tr('unreadChecked'))),
              ]));
            }
            final wide = size.maxWidth >= 820;
            final left = _Goods(till: t, text: box.text, onPick: pick, wide: wide);
            final cart = _Cart(till: t, onLine: editLine, onQty: setQty, onRemove: remove, onCard: a.has('gift_cards') ? newCard : null, onCardOff: removeCard, onClear: clear, onPay: pay, onWhole: payWhole, goShift: widget.goShift);
            final search = Padding(
                padding: const EdgeInsets.fromLTRB(12, 10, 12, 4),
                child: Row(children: [
                  Expanded(child: TextField(controller: box, textInputAction: TextInputAction.search, enabled: !t.locked, onSubmitted: scan, onChanged: (_) => setState(() {}),
                      decoration: InputDecoration(hintText: tr('scanHint'), prefixIcon: const Icon(Icons.qr_code_scanner), suffixIcon: box.text.isEmpty ? null : IconButton(icon: const Icon(Icons.close), onPressed: () => setState(box.clear))))),
                  const SizedBox(width: 6),
                  IconButton.filledTonal(tooltip: tr('camera'), onPressed: camera, icon: const Icon(Icons.photo_camera_outlined)),
                  if (a.has('held_sales') && !t.offline) IconButton(tooltip: tr('held'), onPressed: () => showHeld(context, t), icon: const Icon(Icons.pause_circle_outline)),
                ]));
            final err = Padding(padding: const EdgeInsets.symmetric(horizontal: 14), child: Err(t.scanError == null ? null : errText(t.scanError!)));
            if (wide) {
              return Row(children: [
                Expanded(child: Column(children: [search, err, Expanded(child: left)])),
                VerticalDivider(width: 1, color: Tones.of(context).line),
                SizedBox(width: size.maxWidth >= 1100 ? 440 : 380, child: cart),
              ]);
            }
            final showGoods = goods || box.text.trim().length > 1;
            return Column(children: [
              search,
              Padding(padding: const EdgeInsets.symmetric(horizontal: 12), child: SizedBox(width: double.infinity, child: SegmentedButton<bool>(showSelectedIcon: false,
                  segments: [ButtonSegment(value: false, label: Text('${tr('invoice')}${t.empty ? '' : ' (${t.lines.length + t.cards.length})'}')), ButtonSegment(value: true, label: Text(tr('products')))],
                  selected: {showGoods}, onSelectionChanged: (v) => setState(() { goods = v.first; if (!goods) box.clear(); })))),
              err,
              Expanded(child: showGoods ? left : cart),
            ]);
          })));
}

/// The products: by category, the favourites, or found by name.
class _Goods extends StatefulWidget {
  const _Goods({required this.till, required this.text, required this.onPick, required this.wide});
  final Till till;
  final String text;
  final void Function(J) onPick;
  final bool wide;
  @override
  State<_Goods> createState() => _GoodsState();
}

class _GoodsState extends State<_Goods> {
  Till get t => widget.till;
  List<J> rows = [], cats = [];
  int count = 0;
  int? cat;
  bool fav = false, loading = true;
  String? error;
  Timer? wait;
  int asked = 0;
  (int?, bool) was = (null, false);

  @override
  void initState() {
    super.initState();
    was = (t.branch, t.offline);
    load();
    loadCats();
  }

  @override
  void didUpdateWidget(_Goods old) {
    super.didUpdateWidget(old);
    final now = (t.branch, t.offline);
    if (now != was) {
      was = now;
      loadCats();
      load();
    } else if (old.text != widget.text) {
      wait?.cancel();
      wait = Timer(const Duration(milliseconds: 250), load);
    }
  }

  @override
  void dispose() {
    wait?.cancel();
    super.dispose();
  }

  Future<void> loadCats() async {
    if (t.offline) return setState(() => cats = asList(t.shop?.shop['categories']).where((c) => c['parent'] == null).toList());
    try {
      final r = asList(await t.api.get('/retail/categories'));
      if (mounted) setState(() => cats = r.where((c) => c['parent'] == null && c['is_active'] != false).toList());
    } catch (_) {/* the products are still there without them */}
  }

  Future<void> load() async {
    final mine = ++asked;
    setState(() { loading = true; error = null; });
    try {
      final r = await t.search(widget.text.trim().length > 1 ? widget.text : '', category: cat, favorite: fav, models: true);
      if (!mounted || mine != asked) return;
      setState(() { rows = asList(r['results']); count = (r['count'] as int?) ?? rows.length; loading = false; });
    } catch (e) {
      if (mounted && mine == asked) setState(() { error = errText(e); loading = false; });
    }
  }

  @override
  Widget build(BuildContext context) {
    final tone = Tones.of(context);
    Widget chip(String s, bool on, VoidCallback f, [IconData? icon]) => Padding(padding: const EdgeInsetsDirectional.only(end: 6), child: ChoiceChip(avatar: icon == null ? null : Icon(icon, size: 18), label: Text(s), selected: on, showCheckmark: false, onSelected: (_) { f(); load(); }));
    return Column(children: [
      SizedBox(height: 52, child: ListView(scrollDirection: Axis.horizontal, padding: const EdgeInsets.symmetric(horizontal: 12), children: [
        chip(tr('all'), cat == null && !fav, () { cat = null; fav = false; }),
        chip(tr('favorites'), fav, () { cat = null; fav = true; }, Icons.star),
        for (final c in cats) chip(nm(c), cat == c['id'], () { cat = c['id'] as int; fav = false; }),
      ])),
      Expanded(child: error != null ? Notice(text: error!, action: OutlinedButton(onPressed: load, child: Text(tr('retry'))))
          : rows.isEmpty ? (loading ? const Skeleton(rows: 4) : Notice(text: tr('noMatch')))
          : CustomScrollView(slivers: [
              SliverPadding(padding: const EdgeInsets.fromLTRB(12, 4, 12, 8), sliver: SliverGrid.builder(
                  gridDelegate: SliverGridDelegateWithMaxCrossAxisExtent(maxCrossAxisExtent: widget.wide ? 190 : 170, mainAxisExtent: 118 * MediaQuery.textScalerOf(context).scale(1).clamp(1, 1.6), crossAxisSpacing: 8, mainAxisSpacing: 8),
                  itemCount: rows.length, itemBuilder: (_, i) => _tile(rows[i], tone))),
              if (count > rows.length) SliverToBoxAdapter(child: Padding(padding: const EdgeInsets.all(14), child: Text(tr('moreTiles'), textAlign: TextAlign.center, style: TextStyle(color: tone.muted)))),
            ])),
    ]);
  }

  Widget _tile(J p, Tones tone) {
    final model = p['type'] == 'variable', none = p['stocked'] == true && !model && safe(p['stock']) <= zero, img = '${p['image_url'] ?? ''}';
    return Opacity(
        opacity: none ? .5 : 1,
        child: Material(
            color: tone.card, clipBehavior: Clip.antiAlias,
            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14), side: BorderSide(color: tone.line)),
            child: InkWell(
                onTap: none || t.locked ? null : () => widget.onPick(p),
                child: Padding(padding: const EdgeInsets.all(10), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Expanded(child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    if (img.isNotEmpty && !t.offline) Padding(padding: const EdgeInsetsDirectional.only(end: 8), child: ClipRRect(borderRadius: BorderRadius.circular(8),
                        child: Image.network(img.startsWith('/') ? '${t.api.origin}$img' : img, width: 42, height: 42, cacheWidth: 96, fit: BoxFit.cover, errorBuilder: (_, _, _) => const SizedBox.shrink()))),
                    Expanded(child: Text(nm(p), maxLines: 3, overflow: TextOverflow.ellipsis, style: const TextStyle(fontWeight: FontWeight.w700, height: 1.25))),
                  ])),
                  Row(children: [
                    Expanded(child: FittedBox(fit: BoxFit.scaleDown, alignment: AlignmentDirectional.centerStart, child: Num(model ? '' : p['open_price'] == true ? tr('openPrice') : p['sale_price'] == null ? '' : show(p['sale_price']), size: 13, color: tone.accent))),
                    if (model) Pill('${p['variant_count'] ?? ''} ${tr('variantsN')}')
                    else if (p['stocked'] == true) Pill(trimQty('${p['stock'] ?? '0'}'), color: none ? tone.bad : tone.muted),
                  ]),
                ])))));
  }
}

class _Cart extends StatelessWidget {
  const _Cart({required this.till, required this.onLine, required this.onQty, required this.onRemove, required this.onCard, required this.onCardOff, required this.onClear, required this.onPay, required this.onWhole, required this.goShift});
  final Till till;
  final void Function(CartLine) onLine, onRemove;
  final void Function(CartLine, String) onQty;
  final VoidCallback? onCard;
  final void Function(NewCard) onCardOff;
  final VoidCallback onClear, onPay, goShift;
  final void Function(String) onWhole;
  Till get t => till;

  @override
  Widget build(BuildContext context) {
    final tone = Tones.of(context), q = t.quote, rows = asList(q?['lines']), a = t.a, x = t.exchange;
    final why = t.blocker;
    // what the payment window settles is not a reason to keep it shut
    const later = {'age_check', 'not_balanced', 'payment_reference_required', 'credit_customer', 'tendered_short', 'method_needs_internet', 'cash_not_accepted', 'cash_over_limit', 'cash_part_over_limit', 'serials_required', 'price_required'};
    final boss = bossCodes.contains(why) && !a.can('pos.discount.override');
    final may = !t.locked && !t.empty && (why == null || later.contains(why));
    const noCash = {'cash_not_accepted', 'cash_over_limit', 'cash_part_over_limit'};
    return ColoredBox(
        color: tone.card,
        child: Column(children: [
          Padding(padding: const EdgeInsetsDirectional.fromSTEB(14, 6, 6, 0), child: Row(children: [
            Expanded(child: InkWell(
                onTap: t.locked ? null : () async { final c = await pickCustomer(context, t); if (c != null) t.setCustomer(c); },
                child: Padding(padding: const EdgeInsets.symmetric(vertical: 10), child: Row(children: [
                  Icon(Icons.person_outline, color: tone.accent),
                  const SizedBox(width: 8),
                  Expanded(child: Text(t.customer == null ? tr('customer') : '${t.customer!['full_name']}', maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontWeight: FontWeight.w700, color: t.customer == null ? tone.accent : tone.text))),
                ])))),
            if (t.customer != null) IconButton(tooltip: tr('remove'), icon: const Icon(Icons.close), onPressed: t.locked ? null : () => t.setCustomer(null)),
            if (!t.empty || x != null) TextButton(onPressed: t.locked ? null : onClear, child: Text(tr('clear'), style: TextStyle(color: tone.bad))),
          ])),
          if (t.customer != null && (t.walletPoints > 0 || t.credit > zero)) Padding(padding: const EdgeInsets.symmetric(horizontal: 14), child: Align(alignment: AlignmentDirectional.centerStart, child: Wrap(spacing: 6, children: [
            if (t.walletPoints > 0) Pill('${t.walletPoints} ${tr('pointsUnit')}'), if (t.credit > zero) Pill('${tr('m_store')} ${show(t.credit)}'),
          ]))),
          if (x != null) Padding(padding: const EdgeInsets.fromLTRB(14, 4, 14, 4), child: Row(children: [Expanded(child: Text('${tr('exchangeNow')} ${x.invoice['number']}', style: TextStyle(color: tone.accent, fontWeight: FontWeight.w700))), Num(show(x.worth))])),
          Divider(height: 1, color: tone.line),
          Expanded(child: t.empty
              ? Notice(text: tr('scanFirst'))
              : ListView.separated(
                  padding: const EdgeInsets.symmetric(vertical: 4), itemCount: t.lines.length + t.cards.length, separatorBuilder: (_, _) => Divider(height: 1, color: tone.line),
                  itemBuilder: (_, i) => i >= t.lines.length ? _cardRow(t.cards[i - t.lines.length], tone) : _row(context, t.lines[i], !t.quoting && i < rows.length && rows.length == t.lines.length + t.cards.length ? rows[i] : null, tone))),
          Divider(height: 1, color: tone.line),
          Padding(padding: const EdgeInsets.fromLTRB(14, 8, 14, 10), child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (safe(q?['discount_total']) > zero) _sum(tr('discount'), '-${show(q!['discount_total'])}', tone.good),
            for (final o in asList(q?['offers'])) _sum(nm(o), '-${show(o['amount'])}', tone.good),
            if (q?['tax_total'] != null) _sum(tr('taxIncluded'), show(q!['tax_total']), tone.muted),
            if (t.approval != null) Text('${tr('approvedBy')} ${t.approval!.by}', style: TextStyle(color: tone.good, fontWeight: FontWeight.w700)),
            Err(why == null || why.isEmpty || later.contains(why) ? null : errText(why)),
            if (why == 'no_open_session' && a.can('cash.session.open')) OutlinedButton(onPressed: goShift, child: Text(tr('openShift'))),
            if (boss && !t.offline) OutlinedButton.icon(icon: const Icon(Icons.verified_user_outlined), label: Text(tr('askManager')), onPressed: () => approve(context, t)),
            const SizedBox(height: 4),
            if (t.onePress) Padding(padding: const EdgeInsets.only(bottom: 8), child: Row(children: [
              for (final (m, icon) in const [('cash', Icons.payments_outlined), ('knet', Icons.credit_card)]) ...[
                if (m == 'knet') const SizedBox(width: 8),
                Expanded(child: FilledButton(
                    key: ValueKey('one-$m'),
                    style: FilledButton.styleFrom(minimumSize: const Size(0, 58), padding: const EdgeInsets.symmetric(horizontal: 10)),
                    onPressed: may && !t.quoting && q != null && !(m == 'cash' && noCash.contains(t.blockerFor(m))) ? () => onWhole(m) : null,
                    child: FittedBox(fit: BoxFit.scaleDown, child: Row(mainAxisSize: MainAxisSize.min, children: [Icon(icon), const SizedBox(width: 8), Text(m == 'cash' ? oneCashText(t.due, rounds(a)) : tr('m_knet'))])))),
              ],
            ])),
            Row(children: [
              if (x == null && a.has('held_sales') && !t.offline) Padding(padding: const EdgeInsetsDirectional.only(end: 8), child: IconButton.outlined(tooltip: tr('hold'), icon: const Icon(Icons.pause), onPressed: t.lines.isEmpty || t.cards.isNotEmpty || t.locked ? null : () => _hold(context))),
              if (x == null) Padding(padding: const EdgeInsetsDirectional.only(end: 8), child: IconButton.outlined(tooltip: tr('moreOptions'), icon: const Icon(Icons.local_offer_outlined), onPressed: t.locked ? null : () => _extras(context))),
              if (x == null && onCard != null && !t.offline) Padding(padding: const EdgeInsetsDirectional.only(end: 8), child: IconButton.outlined(tooltip: tr('sellCard'), icon: const Icon(Icons.card_giftcard), onPressed: t.locked ? null : onCard)),
              Expanded(child: FilledButton(
                  style: FilledButton.styleFrom(minimumSize: const Size(0, 58)),
                  onPressed: may ? onPay : null,
                  child: FittedBox(fit: BoxFit.scaleDown, child: Row(mainAxisSize: MainAxisSize.min, children: [
                    Text(t.giveBack > zero && !t.empty && !t.quoting && q != null ? tr('giveBack') : tr('toPay')), const SizedBox(width: 12),
                    Num(t.empty ? show('0') : t.quoting || q == null ? '…' : show(t.giveBack > zero ? t.giveBack : t.due), size: 20),
                  ])))),
            ]),
          ])),
        ]));
  }

  Widget _sum(String l, String v, Color c) => Padding(padding: const EdgeInsets.symmetric(vertical: 1), child: Row(children: [Expanded(child: Text(l, style: TextStyle(color: c, fontSize: 13))), Num(v, size: 13, color: c)]));

  Widget _cardRow(NewCard c, Tones tone) => ListTile(
      contentPadding: const EdgeInsetsDirectional.only(start: 14, end: 4),
      leading: Icon(Icons.card_giftcard, color: tone.accent),
      title: Text(tr('m_gift'), style: const TextStyle(fontWeight: FontWeight.w700)),
      subtitle: c.name.isEmpty && c.code.isEmpty ? null : Text([c.name, if (c.code.length >= 4) '\u2066****${c.code.substring(c.code.length - 4)}\u2069'].where((x) => x.isNotEmpty).join(' · ')),
      trailing: Row(mainAxisSize: MainAxisSize.min, children: [
        Num(show(c.amount), size: 14),
        IconButton(tooltip: tr('remove'), icon: const Icon(Icons.delete_outline), onPressed: t.locked ? null : () => onCardOff(c)),
      ]));

  Widget _row(BuildContext context, CartLine l, J? r, Tones tone) {
    final rule = '${(r?['rule'] as Map?)?['rule'] ?? ''}', still = l.fixed || t.locked;
    final small = TextStyle(color: tone.muted, fontSize: 12);
    return InkWell(
        onTap: t.locked ? null : () => onLine(l),
        child: Padding(padding: const EdgeInsets.fromLTRB(14, 8, 14, 8), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Expanded(child: Text(nm(l.product), style: const TextStyle(fontWeight: FontWeight.w700))),
            const SizedBox(width: 8),
            Num(r == null ? '…' : show(r['total'])),
          ]),
          const SizedBox(height: 4),
          Row(children: [
            Expanded(child: Wrap(spacing: 6, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
              Text('${r == null ? '' : '${show(r['unit_price'])} · '}${unitOf(l)}', style: small),
              if (l.unitPrice != null && safe(l.unitPrice) <= zero) Pill(tr('enterPrice'), color: tone.bad),
              if (rule.isNotEmpty && !const {'override', 'open_price', 'product_price'}.contains(rule)) Pill(tr('specialPrice')),
              for (final o in asList(r?['offers'])) Pill('${nm(o)} -${show(o['amount'])}', color: tone.good),
              if (safe(l.discount) > zero) Pill('${tr('discount')} ${show(l.discount)}', color: tone.good),
              if (r?['needs_approval'] == true && !t.a.can('pos.discount.override') && t.approval == null) Pill(tr('needsApproval'), color: tone.warn),
              if (l.tracked) Pill(l.serials.isEmpty ? tr('pickPieces') : l.serials.join(', '), color: l.missing != 0 ? tone.bad : tone.accent),
            ])),
            if (still) Num('× ${l.qty}') else ...[
              IconButton(tooltip: '−', visualDensity: VisualDensity.compact, icon: Icon(safe(l.qty) > k ? Icons.remove : Icons.delete_outline), onPressed: () => safe(l.qty) > k ? onQty(l, trimQty(fromFils(safe(l.qty) - k))) : onRemove(l)),
              InkWell(onTap: () async { final v = await typeNumber(context, nm(l.product), l.qty, decimal: l.decimals > 0); if (v != null) onQty(l, v); },
                  child: ConstrainedBox(constraints: const BoxConstraints(minWidth: 40, minHeight: 44), child: Center(widthFactor: 1, child: Num(l.qty, size: 17)))),
              IconButton(tooltip: '+', visualDensity: VisualDensity.compact, icon: const Icon(Icons.add), onPressed: () => onQty(l, addQty(l.qty, '1'))),
            ],
          ]),
        ])));
  }

  Future<void> _hold(BuildContext context) async {
    final c = TextEditingController();
    final ok = await showDialog<bool>(context: context, builder: (d) => AlertDialog(title: Text(tr('hold')), content: TextField(controller: c, autofocus: true, maxLength: 60, decoration: InputDecoration(labelText: tr('holdLabel'))),
        actions: [TextButton(onPressed: () => Navigator.pop(d, false), child: Text(tr('cancel'))), FilledButton(onPressed: () => Navigator.pop(d, true), child: Text(tr('hold')))]));
    if (ok != true) return;
    try {
      await t.hold(c.text);
      if (context.mounted) toast(context, tr('heldDone'));
    } catch (e) {
      if (context.mounted) toast(context, errText(e));
    }
  }

  Future<void> _extras(BuildContext context) async {
    final code = TextEditingController(text: t.coupon), pts = TextEditingController(text: t.points > 0 ? '${t.points}' : ''), note = TextEditingController(text: t.note);
    final ok = await showDialog<bool>(context: context, builder: (d) => AlertDialog(
        title: Text(tr('moreOptions')),
        content: SizedBox(width: 380, child: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, children: [
          TextField(controller: code, textDirection: TextDirection.ltr, textCapitalization: TextCapitalization.characters, decoration: InputDecoration(labelText: tr('coupon'))),
          if (t.walletPoints > 0) Padding(padding: const EdgeInsets.only(top: 12), child: TextField(controller: pts, keyboardType: TextInputType.number, textDirection: TextDirection.ltr, inputFormatters: [FilteringTextInputFormatter.digitsOnly], decoration: InputDecoration(labelText: '${tr('redeemPoints')} ${t.walletPoints}'))),
          const SizedBox(height: 12),
          TextField(controller: note, maxLength: 300, decoration: InputDecoration(labelText: tr('note'))),
        ]))),
        actions: [TextButton(onPressed: () => Navigator.pop(d, false), child: Text(tr('cancel'))), FilledButton(onPressed: () => Navigator.pop(d, true), child: Text(tr('save')))]));
    if (ok != true) return;
    t.coupon = code.text.trim().toUpperCase();
    t.points = int.tryParse(pts.text) ?? 0;
    t.note = note.text;
    t.changed();
  }
}

/// One line of the cart: how many, in what unit, at what price.
class _LineSheet extends StatefulWidget {
  const _LineSheet({required this.till, required this.line, required this.onQty, required this.onUnit, required this.onRemove, required this.onPieces});
  final Till till;
  final CartLine line;
  final void Function(String) onQty;
  final void Function(int?) onUnit;
  final VoidCallback onRemove, onPieces;
  @override
  State<_LineSheet> createState() => _LineSheetState();
}

class _LineSheetState extends State<_LineSheet> {
  Till get t => widget.till;
  CartLine get l => widget.line;

  Future<void> number(String title, String now, void Function(String) put, {bool decimal = true}) async {
    final v = await typeNumber(context, title, now, decimal: decimal);
    if (v == null || !mounted) return;
    if (toFils(v) == null) return toast(context, errText('amount_invalid'));
    put(v);
    setState(() {});
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(listenable: t, builder: (context, _) {
        final tone = Tones.of(context), i = t.lines.indexOf(l), rows = asList(t.quote?['lines']), r = i >= 0 && i < rows.length ? rows[i] : null;
        final units = l.units.where((u) => u['for_sale'] == true || u['id'] == l.unitId).toList(), a = t.a;
        Widget item(IconData icon, String title, String value, VoidCallback? f) => ListTile(leading: Icon(icon, color: tone.accent), title: Text(title), trailing: Num(value, size: 16), onTap: f);
        return SafeArea(child: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, children: [
          ListTile(title: Text(nm(l.product), style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 17)),
              subtitle: Text('${l.product['sku'] ?? ''}${l.product['stocked'] == true && l.product['stock'] != null ? ' · ${tr('inStock')} ${trimQty('${l.product['stock']}')}' : ''}')),
          item(Icons.numbers, tr('qty'), l.qty, l.fixed ? null : () => number(tr('qty'), l.qty, widget.onQty, decimal: l.decimals > 0)),
          if (units.isNotEmpty && l.barcode == null) Padding(padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6), child: Align(alignment: AlignmentDirectional.centerStart, child: Wrap(spacing: 8, runSpacing: 8, children: [
            ChoiceChip(label: Text(!isAr && '${l.product['unit_name_en'] ?? ''}'.isNotEmpty ? '${l.product['unit_name_en']}' : '${l.product['unit_name'] ?? tr('unit')}'), selected: l.unitId == null, onSelected: (_) { widget.onUnit(null); setState(() {}); }),
            for (final u in units) ChoiceChip(label: Text('${nm(u)} (${trimQty('${u['factor']}')})'), selected: l.unitId == u['id'], onSelected: (_) { widget.onUnit(u['id'] as int); setState(() {}); }),
          ]))),
          if (l.unitPrice != null) item(Icons.sell_outlined, tr('enterPrice'), l.unitPrice!.isEmpty ? '—' : l.unitPrice!, () => number(tr('enterPrice'), l.unitPrice!, (v) { l.unitPrice = v; t.changed(); }))
          else if (l.barcode == null) item(Icons.sell_outlined, tr('changePrice'), l.overridePrice ?? (r == null ? '…' : '${r['unit_price']}'), () => number(tr('newPrice'), l.overridePrice ?? '${r?['unit_price'] ?? ''}', (v) { l.overridePrice = v; t.changed(); })),
          if (l.overridePrice != null) TextButton(onPressed: () { l.overridePrice = null; t.changed(); }, child: Text(tr('listPrice'))),
          if (a.can('pos.discount.line') || a.can('pos.discount.override')) item(Icons.percent, tr('discount'), l.discount.isEmpty ? '—' : l.discount, () => number(tr('discount'), l.discount, (v) { l.discount = v; t.changed(); })),
          if (l.tracked || l.product['type'] == 'bundle') item(Icons.qr_code_2, tr('serials'), l.serials.isEmpty ? '—' : '${l.serials.length}', () { Navigator.pop(context); widget.onPieces(); }),
          ListTile(leading: Icon(Icons.delete_outline, color: tone.bad), title: Text(tr('remove'), style: TextStyle(color: tone.bad)), onTap: () { Navigator.pop(context); widget.onRemove(); }),
          Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 16), child: SizedBox(width: double.infinity, child: FilledButton(onPressed: () => Navigator.pop(context), child: Text(tr('done'))))),
        ])));
      });
}

Future<void> approve(BuildContext context, Till t) async {
  final x = await askApproval(context, t.a, t.cart, '${t.quote?['total'] ?? '0'}');
  if (x == null) return;
  t.approval = x;
  t.touch();
}
