// Paying for the cart, the receipt that follows, and a sale that got no answer.
import 'package:flutter/material.dart';
import 'package:kuw1_hardware/kuw1_hardware.dart';
import 'package:kuw1_ui/kuw1_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../l10n.dart';
import '../../printer.dart';
import '../../receipts.dart';
import '../../retail/cart.dart';
import '../../retail/gift.dart';
import '../../retail/money.dart';
import '../../retail/till.dart';
import '../../state.dart';
import '../../whatsapp.dart';
import 'dialogs.dart';
import 'gift.dart';
import 'retail_pos.dart' show approve;
import '../../retail/rounding.dart';

String payName(AppState a, String m) => a.ownMethodName({'method': m}) ?? tr('m_$m');

Future<void> openPay(BuildContext context, Till t, {String? error}) async {
  final out = MediaQuery.sizeOf(context).width < 620
      ? await Navigator.push<(J, BigInt)>(context, MaterialPageRoute(fullscreenDialog: true, builder: (_) => Scaffold(appBar: AppBar(title: Text(tr('toPay'))), body: SafeArea(child: PayPanel(till: t, error: error)))))
      : await showDialog<(J, BigInt)>(context: context, builder: (_) => Dialog(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 560), child: PayPanel(till: t, error: error))));
  if (out != null && context.mounted) await afterSale(context, t.a, out.$1, out.$2);
}

/// Prints and opens the drawer as this device is set, then shows the receipt. Whatever goes wrong here, the sale is done.
Future<void> afterSale(BuildContext context, AppState a, J inv, BigInt change) async {
  final p = await SharedPreferences.getInstance(), cash = asList(inv['payments']).any((x) => x['method'] == 'cash');
  if (!context.mounted) return;
  if ((p.getBool('drawer') ?? false) && cash) openDrawer().then((_) {}, onError: (e) { if (context.mounted) toast(context, '${tr('printFailed')}: $e'); });
  if (p.getBool('autoPrint') ?? true) printInvoice(context, a, inv);
  await showDialog<void>(context: context, builder: (c) => AlertDialog(
      title: Text('${tr('saleDone')} · ${inv['number']}${inv['offline'] == true ? '\n${tr('savedOffline')}' : ''}'),
      content: SizedBox(width: 380, child: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, children: [
        for (final l in asList(inv['lines'])) _kv('${trimQty('${l['quantity'] ?? l['qty']}')} × ${nm(l)}', show(l['line_total'])),
        const Divider(),
        _kv(tr('total'), show(inv['total']), size: 18),
        for (final x in asList(inv['payments'])) if (asList(inv['payments']).length > 1) _kv(tr('m_${x['method']}'), show(x['amount'])),
        if (change > zero) _kv(tr('change'), show(change), size: 24, color: Tones.of(context).good),
      ]))),
      actionsOverflowButtonSpacing: 8,
      actions: [
        OutlinedButton.icon(onPressed: () => sendWhatsApp(context, a, inv), icon: const Icon(Icons.chat), label: Text(tr('whatsapp'))),
        OutlinedButton.icon(onPressed: () => printInvoice(context, a, inv), icon: const Icon(Icons.print), label: Text(tr('print'))),
        FilledButton(onPressed: () => Navigator.pop(c), child: Text(tr('done'))),
      ]));
  // the cards just sold: their numbers are handed over now, and cannot be read again later
  if (context.mounted && asList(inv['lines']).any((l) => l['kind'] == 'giftcard')) await handOver(context, a, inv['id'] as int);
}

Future<void> printInvoice(BuildContext context, AppState a, J inv) async {
  try {
    final s = await PrinterSettings.load();
    if (s.link == Link.none) { if (context.mounted) toast(context, tr('noPrinter')); return; }
    await printRows(s, invoiceRows(a, inv));
  } catch (e) {
    if (context.mounted) toast(context, '${tr('printFailed')}: $e');
  }
}

Widget _kv(String l, String v, {double size = 14, Color? color}) => Padding(padding: const EdgeInsets.symmetric(vertical: 3), child: Row(children: [
      Expanded(child: Text(l, style: TextStyle(fontSize: size > 18 ? 18 : size, fontWeight: size > 14 ? FontWeight.w800 : FontWeight.w400, color: color))), Num(v, size: size, color: color)]));

class PayPanel extends StatefulWidget {
  const PayPanel({super.key, required this.till, this.error});
  final Till till;
  final String? error; // why the server refused it a moment ago
  @override
  State<PayPanel> createState() => _PayPanelState();
}

class _PayPanelState extends State<PayPanel> {
  Till get t => widget.till;
  AppState get a => t.a;
  late String? error = widget.error;
  String? giftLeft;
  final refs = <Payment, TextEditingController>{};

  @override
  void dispose() {
    for (final c in refs.values) { c.dispose(); }
    super.dispose();
  }

  Future<void> sell() async {
    setState(() => error = null);
    final change = t.change > zero ? t.change : zero;
    J? inv;
    try {
      if (t.exchange == null) {
        inv = await t.checkout();
      } else {
        await withBoss(context, a, 'return', (h) async {
          try {
            inv = await t.checkout(headers: h);
          } catch (e) {
            if (!bossCodes.contains('$e')) rethrow;
            error = '$e'; // the card was fine; the price needs its own approval
          }
        });
        if (mounted) setState(() {});
      }
    } catch (e) {
      if (!mounted) return;
      if (t.unfinished != null) return Navigator.pop(context); // the till shows what to do about it
      return setState(() => error = '$e');
    }
    if (!mounted) return;
    if (inv != null) return Navigator.pop(context, (inv!, change));
    if (t.unfinished != null) Navigator.pop(context);
  }

  Future<void> gift(Payment p, String code) async {
    p.reference = code.trim();
    setState(() { error = null; giftLeft = null; });
    try {
      final left = await t.takeGift(p);
      if (mounted) setState(() => giftLeft = left);
    } catch (e) {
      if (mounted) setState(() => error = '$e');
    }
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(listenable: t, builder: (context, _) {
        final tone = Tones.of(context), split = t.pays.length > 1, shares = t.shares, why = t.blocker, cash = t.cashDue, bad = t.cashBad;
        final boss = error != null && bossCodes.contains(error) && !a.can('pos.discount.override');
        return OnScan(
            onCode: (c) { final g = t.pays.where((p) => p.method == 'gift').firstOrNull; if (g != null) { refs[g]?.text = c; gift(g, c); } },
            child: SingleChildScrollView(padding: const EdgeInsets.all(18), child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Text(tr(t.giveBack > zero ? 'giveBack' : 'total'), textAlign: TextAlign.center, style: TextStyle(color: tone.muted)),
              Center(child: FittedBox(child: Num(t.quoting ? '…' : show(t.giveBack > zero ? t.giveBack : t.due), size: 34))),
              if (t.exchange != null) Text('${tr('total')} ${show(t.total)} · ${tr('worth')} ${show(t.worth)}', textAlign: TextAlign.center, style: TextStyle(color: tone.muted)),
              const SizedBox(height: 12),
              if (t.giveBack > zero) ...[
                if (roundingText(t.backCash - t.giveBack, t.backCash, back: true) case final r?) Text(r, textAlign: TextAlign.center, style: const TextStyle(fontWeight: FontWeight.w700)),
                if (a.has('store_credit') && (t.customer != null || t.exchange?.invoice['customer'] != null)) SegmentedButton<String>(
                    segments: [ButtonSegment(value: 'cash', label: Text(tr('backCash'))), ButtonSegment(value: 'store', label: Text(tr('backStore')))],
                    selected: {t.leftover}, onSelectionChanged: (v) { t.leftover = v.first; t.touch(); }),
                if (asList(t.exchange?.invoice['payments']).any((p) => p['method'] == 'gift')) Padding(padding: const EdgeInsets.only(top: 6), child: Text(tr('giftBackAlone'), style: TextStyle(color: tone.muted))),
              ],
              if (t.due > zero) ...[
                Wrap(spacing: 8, runSpacing: 8, children: [
                  for (final m in t.methods) ChoiceChip(
                      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 12), showCheckmark: false,
                      label: Text(m == 'store' ? '${payName(a, m)} (${show(t.credit)})' : payName(a, m), style: const TextStyle(fontWeight: FontWeight.w700)),
                      selected: t.pays.any((p) => p.method == m), onSelected: m == 'credit' && t.customer == null ? null : (_) { error = giftLeft = null; t.payBy(m); }),
                ]),
                const SizedBox(height: 10),
                for (final (i, p) in t.pays.indexed) ...[
                  if (split) Row(children: [
                    Expanded(child: Text(payName(a, p.method), style: const TextStyle(fontWeight: FontWeight.w700))),
                    TextButton(
                        onPressed: () async { final v = await typeNumber(context, payName(a, p.method), p.amount ?? fromFils(shares[i])); if (v != null) { p.amount = v; t.touch(); } },
                        child: Num(p.amount == '' ? tr('amount') : show(shares[i]), size: 17)),
                    IconButton(tooltip: tr('remove'), icon: const Icon(Icons.close), onPressed: () => t.dropPay(p)),
                  ]),
                  if (shares[i] > zero && t.refNeeded(p.method)) Padding(padding: const EdgeInsets.only(bottom: 10), child: Row(children: [
                    Expanded(child: TextField(
                        controller: refs.putIfAbsent(p, () => TextEditingController(text: p.reference)), textDirection: TextDirection.ltr, enableSuggestions: false, autocorrect: false,
                        keyboardType: p.method == 'gift' ? TextInputType.text : TextInputType.visiblePassword,
                        decoration: InputDecoration(labelText: tr(p.method == 'gift' ? 'giftNumber' : p.method == 'knet' ? 'approval' : p.method == 'transfer' ? 'transferRef' : 'txRef')),
                        onChanged: (v) { p.reference = v; giftLeft = null; t.touch(); }, onSubmitted: p.method == 'gift' ? (v) => gift(p, v) : null)),
                    if (p.method == 'gift') Padding(padding: const EdgeInsetsDirectional.only(start: 8), child: OutlinedButton(onPressed: p.reference.trim().isEmpty ? null : () => gift(p, p.reference), child: Text(tr('check')))),
                  ])),
                ],
                if (giftLeft != null) Text('${tr('giftBalance')}: ${show(giftLeft)}', style: TextStyle(color: tone.good, fontWeight: FontWeight.w700)),
                if (!split) Align(alignment: AlignmentDirectional.centerStart, child: TextButton.icon(onPressed: t.split, icon: const Icon(Icons.call_split), label: Text(tr('split2')))),
                if (roundingText(t.extra, t.cashIn) case final r?) Padding(padding: const EdgeInsets.only(bottom: 8), child: Text(r, style: const TextStyle(fontWeight: FontWeight.w700))),
                if (cash > zero) ...[
                  Row(children: [
                    Expanded(child: OutlinedButton(onPressed: () async { final v = await typeNumber(context, tr('tendered'), t.tendered); if (v != null) { t.tendered = v; t.touch(); } },
                        child: Column(children: [Text(tr('tendered'), style: const TextStyle(fontSize: 12)), Num(t.tendered.isEmpty ? '—' : show(t.tendered), size: 17)]))),
                    const SizedBox(width: 10),
                    Expanded(child: Column(children: [Text(tr('change'), style: TextStyle(fontSize: 12, color: tone.muted)), FittedBox(child: Num(t.tendered.isEmpty || t.change < zero ? '—' : show(t.change), size: 24, color: tone.good))])),
                  ]),
                  if (a.salonSettings?['till_quick_cash'] == true) Padding(padding: const EdgeInsets.only(top: 8), child: Wrap(spacing: 8, runSpacing: 8, children: [
                    ActionChip(label: Text(tr('exact')), onPressed: () { t.tendered = fromFils(t.cashIn); t.touch(); }),
                    for (final n in quickNotes(t.cashIn)) ActionChip(label: Text(show(n), textDirection: TextDirection.ltr), onPressed: () { t.tendered = fromFils(n); t.touch(); }),
                  ])),
                ],
                if (t.pays.any((p) => p.method == 'credit')) Text(tr('creditHelp'), style: TextStyle(color: tone.muted)),
              ],
              if (t.age > 0) SwitchListTile(contentPadding: EdgeInsets.zero, title: Text('${tr('ageCheck')} ${t.age} ${tr('years')}'), value: t.ageOk >= t.age, onChanged: (v) { t.ageOk = v ? t.age : 0; t.touch(); }),
              if (t.approval != null) Text('${tr('approvedBy')} ${t.approval!.by}', style: TextStyle(color: tone.good, fontWeight: FontWeight.w700)),
              Err(error != null ? errText(error!) : why == null || why.isEmpty || why == 'age_check' ? null : errText(why, {'limit': bad?.limit ?? ''})),
              if (boss) OutlinedButton.icon(icon: const Icon(Icons.verified_user_outlined), label: Text(tr('askManager')), onPressed: () async { await approve(context, t); if (mounted) setState(() => error = null); }),
              const SizedBox(height: 10),
              FilledButton(
                  style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(58)), onPressed: t.canPay ? sell : null,
                  child: t.busy ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2)) : Text(tr(t.exchange != null ? 'finishExchange' : t.offline ? 'saveHere' : 'sellNow'))),
              TextButton(onPressed: t.busy ? null : () => Navigator.pop(context), child: Text(tr('cancel'))),
            ])));
      });
}

/// The server may or may not have made the last invoice. It is settled here before anything else is sold.
class Unanswered extends StatefulWidget {
  const Unanswered({super.key, required this.till});
  final Till till;
  @override
  State<Unanswered> createState() => _UnansweredState();
}

class _UnansweredState extends State<Unanswered> {
  Till get t => widget.till;
  String? error;

  Future<void> go(Future<J> Function() f) async {
    setState(() => error = null);
    final change = safe(t.unfinished!['change']), app = t.a, nav = Navigator.of(context);
    try {
      final inv = await f();
      if (nav.mounted) await afterSale(nav.context, app, inv, change);
    } catch (e) {
      if (mounted) setState(() => error = errText(e));
    }
  }

  Future<void> again() => go(() async {
        if (t.unfinished!['exchange'] != true) return t.sendAgain();
        J? inv;
        final done = await withBoss(context, t.a, 'return', (h) async => inv = await t.sendAgain(headers: h));
        if (!done || inv == null) throw 'no_answer';
        return inv!;
      });

  Future<void> close() async {
    final ok = await showDialog<bool>(context: context, builder: (d) => AlertDialog(title: Text(tr('closeIt')), content: Text(tr('closeItAsk')),
        actions: [TextButton(onPressed: () => Navigator.pop(d, false), child: Text(tr('cancel'))), FilledButton(onPressed: () => Navigator.pop(d, true), child: Text(tr('closeIt')))]));
    if (ok != true || !mounted) return;
    try {
      await withBoss(context, t.a, 'void', (h) => t.closeUnanswered(headers: h));
    } catch (e) {
      if (mounted) setState(() => error = errText(e));
    }
  }

  @override
  Widget build(BuildContext context) {
    final tone = Tones.of(context), u = t.unfinished!;
    return Center(child: SingleChildScrollView(padding: const EdgeInsets.all(20), child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 480), child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Icon(Icons.sync_problem, size: 54, color: tone.warn),
      const SizedBox(height: 10),
      Text(tr('unansweredTitle'), textAlign: TextAlign.center, style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
      const SizedBox(height: 6),
      Text(tr('unansweredHelp'), textAlign: TextAlign.center, style: TextStyle(color: tone.muted, height: 1.6)),
      const SizedBox(height: 12),
      for (final l in t.lines) _kv('${l.qty} × ${nm(l.product)}', ''),
      for (final c in cardsIn((u['body'] as Map)['lines'])) _kv(cardWords(c['amount']), ''),
      _kv(tr('total'), show(u['total']), size: 18),
      _kv(when('${u['at']}'), ''),
      Err(error),
      const SizedBox(height: 10),
      FilledButton.icon(onPressed: t.busy ? null : again, icon: const Icon(Icons.refresh), label: Text(tr('sendAgain'))),
      if (t.canKeepHere) ...[
        const SizedBox(height: 10),
        OutlinedButton(onPressed: t.busy ? null : () => go(t.keepHere), child: Text(tr('keepHere'))),
        Text(tr('keepHereHelp'), textAlign: TextAlign.center, style: TextStyle(color: tone.muted, fontSize: 12)),
      ],
      if (t.canClose) TextButton(onPressed: t.busy ? null : close, child: Text(tr('closeIt'))),
    ]))));
  }
}
