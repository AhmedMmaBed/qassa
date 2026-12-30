// Goods coming back to the shop: by quantity, with the pieces named, damaged or back on the shelf. Then the money goes back, or
// their worth pays for other goods (an exchange).
import 'package:flutter/material.dart';
import 'package:kuw1_ui/kuw1_ui.dart';

import '../../api.dart' show newKey;
import '../../l10n.dart';
import '../../printer.dart';
import '../../receipts.dart';
import '../../retail/money.dart';
import '../../retail/refund.dart';
import '../../retail/till.dart' show Exchange;
import '../../state.dart';
import 'dialogs.dart';
import '../../retail/rounding.dart';

/// Returns the updated invoice after a return, an [Exchange] when other goods are to be chosen, or null.
Future<Object?> goodsBack(BuildContext context, AppState a, J inv, {bool exchange = false}) =>
    Navigator.push<Object>(context, MaterialPageRoute(builder: (_) => GoodsBack(app: a, inv: inv, exchange: exchange)));

class GoodsBack extends StatefulWidget {
  const GoodsBack({super.key, required this.app, required this.inv, this.exchange = false});
  final AppState app;
  final J inv;
  final bool exchange;
  @override
  State<GoodsBack> createState() => _GoodsBackState();
}

class _GoodsBackState extends State<GoodsBack> {
  AppState get a => widget.app;
  late final rows = asList(widget.inv['lines']).where((l) => safe(l['line_total']) > safe(l['returned'])).toList();
  final qty = <int, String>{}, pieces = <int, List<String>>{}, damaged = <int>{};
  final reason = TextEditingController();
  late String way = asList(widget.inv['payments']).any((p) => p['method'] == 'online' && p['direction'] == 'in') ? '' : 'cash';
  String? typed, error;
  bool busy = false;
  String key = newKey();

  @override
  void dispose() {
    reason.dispose();
    super.dispose();
  }

  BigInt worth(J l) => lineWorth(l, qty[l['id']] ?? '');
  List<J> get picked => rows.where((l) => worth(l) > zero).toList();
  BigInt get total => picked.fold(zero, (s, l) => s + worth(l));
  Due get due => refundDue(asJ(widget.inv['state'] ?? {})['balance'], total, asList(widget.inv['payments']));
  String get amount => typed ?? fromFils(suggested(way, due));
  /// The cash that leaves the drawer.
  BigInt get handed => cashBack(asList(widget.inv['payments']), least(safe(amount), due.byHand), widget.inv['tip'], rounds(a));
  List<J> serials(J l) => asList(l['serials']);

  /// Something is different: another request.
  void set(VoidCallback f) => setState(() { f(); key = newKey(); error = null; });

  Future<void> setQty(J l) async {
    final whole = l['kind'] != 'product', v = await typeNumber(context, '${tr('back')}: ${nm(l)}', qty[l['id']] ?? '', decimal: !whole);
    if (v == null) return;
    final n = toFils(v);
    if (n == null || n < zero || n > safe(l['quantity'] ?? l['qty'])) { if (mounted) toast(context, errText('qty_invalid')); return; }
    set(() => n == zero ? qty.remove(l['id']) : qty[l['id'] as int] = trimQty(plain(v)));
  }

  List<J> get returns => [
        for (final l in picked)
          {'invoice_line_id': l['id'], 'amount': fromFils(worth(l)), 'restock_qty': l['kind'] == 'product' && !damaged.contains(l['id']) ? qty[l['id']] : '0', 'serials': damaged.contains(l['id']) ? const <String>[] : pieces[l['id']] ?? const <String>[]}
      ];

  String? get problem {
    if (picked.isEmpty) return tr('nothingToReturn');
    if (picked.any((l) => serials(l).isNotEmpty && !damaged.contains(l['id']) && safe('${pieces[l['id']]?.length ?? 0}') != safe(qty[l['id']]))) return errText('serials_required');
    if (reason.text.trim().isEmpty) return tr('reasonNeeded');
    if (!widget.exchange && refundBody(way, amount, due).missing) return errText('refund_missing');
    return null;
  }

  Future<void> submit() async {
    if (problem != null) return setState(() => error = problem);
    if (widget.exchange) {
      final owed = total - safe(asJ(widget.inv['state'] ?? {})['balance']); // an unpaid invoice is settled first
      return Navigator.pop(context, Exchange(widget.inv, returns, reason.text.trim(), owed > zero ? owed : zero));
    }
    final refund = refundBody(way, amount, due).body, lines = [for (final l in picked) ('${qty[l['id']]} × ${nm(l)}', fromFils(worth(l)))];
    setState(() { busy = true; error = null; });
    J? inv;
    try {
      await withBoss(context, a, 'return', (h) async => inv = asJ(await a.api.post('/pos/invoices/${widget.inv['id']}/credit-notes', {'reason': reason.text.trim(), 'lines': returns, 'refund': refund}, key, h)));
    } catch (e) {
      if (mounted) setState(() => error = errText(e)); // the same key goes with the same return, so sending it again makes one
    }
    if (!mounted) return;
    setState(() => busy = false);
    if (inv == null) return;
    a.refreshShift();
    final cn = asList(inv!['credit_notes']).last, slip = returnRows(a, inv!, cn, lines, refund);
    await showDialog<void>(context: context, builder: (d) => AlertDialog(
        title: Text('${tr('returnDone')} · ${cn['number']}'), content: Text('${tr('returnTotal')}: ${show(cn['total'])}'),
        actions: [
          OutlinedButton.icon(icon: const Icon(Icons.print), label: Text(tr('printReturn')), onPressed: () async {
            try {
              final s = await PrinterSettings.load();
              if (s.link == Link.none) throw PrinterError(tr('noPrinter'));
              await printRows(s, slip);
            } catch (e) {
              if (mounted) toast(context, '${tr('printFailed')}: $e');
            }
          }),
          FilledButton(onPressed: () => Navigator.pop(d), child: Text(tr('done'))),
        ]));
    if (mounted) Navigator.pop(context, inv);
  }

  @override
  Widget build(BuildContext context) {
    final tone = Tones.of(context), d = due, gifts = asList(widget.inv['payments']).any((p) => p['method'] == 'gift');
    final ways = ['cash', if (a.has('store_credit') && widget.inv['customer'] != null) 'store', if (gifts && a.has('gift_cards')) 'gift', 'none'];
    return Scaffold(
        appBar: AppBar(title: Text('${tr(widget.exchange ? 'exchange' : 'returnWord')} · ${widget.inv['number']}')),
        body: SafeArea(child: Center(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 720), child: ListView(padding: const EdgeInsets.all(16), children: [
          if (widget.exchange) Padding(padding: const EdgeInsets.only(bottom: 8), child: Text(tr('exchangeHelp'), style: TextStyle(color: tone.muted))),
          for (final l in rows) Card(child: Padding(padding: const EdgeInsets.all(12), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(nm(l), style: const TextStyle(fontWeight: FontWeight.w700)),
                Text('${tr('sold')} ${trimQty('${l['quantity'] ?? l['qty']}')} ${l['unit_name'] ?? ''} · ${show(l['line_total'])}${safe(l['returned']) > zero ? ' · ${tr('returnWord')} ${show(l['returned'])}' : ''}', style: TextStyle(color: tone.muted, fontSize: 13)),
              ])),
              if (worth(l) > zero) Padding(padding: const EdgeInsetsDirectional.only(end: 10), child: Num(show(worth(l)))),
              OutlinedButton(onPressed: busy || (serials(l).isNotEmpty && !damaged.contains(l['id'])) ? null : () => setQty(l), child: Num(qty[l['id']] ?? tr('back'))),
            ]),
            if (serials(l).isNotEmpty && !damaged.contains(l['id'])) Wrap(spacing: 6, runSpacing: 4, children: [
              for (final s in serials(l)) FilterChip(label: Text('${s['serial']}', textDirection: TextDirection.ltr), selected: pieces[l['id']]?.contains('${s['serial']}') ?? false, onSelected: (on) => set(() {
                    final p = pieces.putIfAbsent(l['id'] as int, () => []);
                    on ? p.add('${s['serial']}') : p.remove('${s['serial']}');
                    p.isEmpty ? qty.remove(l['id']) : qty[l['id'] as int] = '${p.length}';
                  })),
            ]),
            if (l['kind'] == 'product' && (qty[l['id']] != null || serials(l).isNotEmpty)) CheckboxListTile(contentPadding: EdgeInsets.zero, dense: true, controlAffinity: ListTileControlAffinity.leading, title: Text(tr('damaged')), value: damaged.contains(l['id']),
                onChanged: (v) => set(() { if (v!) { damaged.add(l['id'] as int); } else { damaged.remove(l['id']); if (serials(l).isNotEmpty) { final n = pieces[l['id']]?.length ?? 0; n == 0 ? qty.remove(l['id']) : qty[l['id'] as int] = '$n'; } } })),
          ]))),
          const SizedBox(height: 10),
          TextField(controller: reason, maxLength: 200, decoration: InputDecoration(labelText: tr('reason'), counterText: ''), onChanged: (_) => set(() {})),
          const SizedBox(height: 12),
          Row(children: [Expanded(child: Text(tr(widget.exchange ? 'worth' : 'returnTotal'), style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700))), Num(show(total), size: 20)]),
          if (!widget.exchange && d.now > zero) ...[
            const SizedBox(height: 12),
            if (d.byHand > zero) ...[
              Text(tr('refundHow'), style: const TextStyle(fontWeight: FontWeight.w700)),
              const SizedBox(height: 6),
              Wrap(spacing: 8, runSpacing: 8, children: [for (final w in ways) ChoiceChip(label: Text(tr(w == 'none' ? 'noRefund' : 'm_$w')), selected: way == w, onSelected: (_) => set(() { way = w; typed = null; }))]),
              if (way.isNotEmpty && way != 'none') Padding(padding: const EdgeInsets.only(top: 10), child: OutlinedButton(
                  onPressed: () async { final v = await typeNumber(context, tr('refundAmt'), amount); if (v != null) set(() => typed = v); },
                  child: Row(children: [Expanded(child: Text(tr('refundAmt'))), Num(show(amount), size: 17)]))),
            ],
            if (way == 'cash') if (roundingText(handed - least(safe(amount), d.byHand), handed, back: true) case final r?) Padding(padding: const EdgeInsets.only(top: 8), child: Text(r, style: const TextStyle(fontWeight: FontWeight.w700))),
            if (d.toCard > zero) Padding(padding: const EdgeInsets.only(top: 8), child: Text(tr('giftBackAlone'), style: TextStyle(color: tone.muted))),
          ],
          Err(error),
          const SizedBox(height: 14),
          FilledButton.icon(
              style: widget.exchange ? null : FilledButton.styleFrom(backgroundColor: Fill.bad, foregroundColor: Colors.white),
              onPressed: busy ? null : submit, icon: Icon(widget.exchange ? Icons.arrow_forward : Icons.undo), label: Text(tr(widget.exchange ? 'chooseNew' : 'confirmReturn'))),
        ])))));
  }
}
