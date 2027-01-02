// Return (credit note) for an invoice from the tablet: which items and how much, why,
// and how the money goes back. Then the return slip can be printed.
import 'package:flutter/material.dart';

import '../api.dart' show newKey;
import '../l10n.dart';
import '../printer.dart';
import '../receipts.dart';
import '../state.dart';
import '../numpad.dart';
import '../retail/money.dart' show safe;
import '../retail/refund.dart' show goodsOf, restockOf;
import '../retail/rounding.dart';

/// Returns the updated invoice when a return was made, else null.
Future<J?> showReturn(BuildContext context, AppState a, J inv) =>
    Navigator.push<J>(context, MaterialPageRoute(builder: (_) => ReturnScreen(app: a, inv: inv)));

class ReturnScreen extends StatefulWidget {
  const ReturnScreen({super.key, required this.app, required this.inv});
  final AppState app;
  final J inv;
  @override
  State<ReturnScreen> createState() => _ReturnScreenState();
}

int fils(String v) => ((double.tryParse(v.trim()) ?? 0) * 1000).round();
String kd(int f) => (f / 1000).toStringAsFixed(3);

class _ReturnScreenState extends State<ReturnScreen> {
  AppState get a => widget.app;
  late final lines = asList(widget.inv['lines']);
  final amt = <int, TextEditingController>{}, stock = <int, TextEditingController>{};
  final typed = <int>{}, notBack = <int>{}, pieces = <int, List<String>>{};   // whose quantity was typed by hand; what does not go back to stock; named pieces
  final reason = TextEditingController(), refundAmt = TextEditingController();
  String how = 'cash';
  bool busy = false, refundTouched = false;
  final key = newKey();
  String? error;

  /// The cash that leaves the drawer.
  BigInt get handed => cashBack(asList(widget.inv['payments']), safe(refundAmt.text), widget.inv['tip'], rounds(a));
  int left(J l) => fils('${l['line_total']}') - fils('${l['returned'] ?? '0'}');
  int get total => lines.fold(0, (s, l) => s + fils(amt[l['id']]!.text));
  String name(J l) => a.lang == 'en' && '${l['name_en'] ?? ''}'.isNotEmpty ? '${l['name_en']}' : '${l['name_ar']}';

  List<J> serials(J l) => asList(l['serials'] ?? []);
  String? shelf(J l) => restockOf(l, amt[l['id']]!.text, typed.contains(l['id']) ? stock[l['id']]!.text : null, notBack.contains(l['id']), pieces[l['id']] ?? const []);

  @override
  void initState() {
    super.initState();
    for (final l in lines) {
      amt[l['id'] as int] = TextEditingController();
      stock[l['id'] as int] = TextEditingController();
    }
  }

  void changed() {
    if (!refundTouched) refundAmt.text = total > 0 ? kd(total) : '';
    for (final l in lines) { if (!typed.contains(l['id'])) stock[l['id']]!.text = goodsOf(l, amt[l['id']]!.text); }
    setState(() {});
  }

  Future<void> submit() async {
    final picked = [for (final l in lines) if (fils(amt[l['id']]!.text) > 0) l];
    if (picked.isEmpty) return setState(() => error = tr('nothingToReturn'));
    if (reason.text.trim().isEmpty) return setState(() => error = tr('reasonNeeded'));
    if (picked.any((l) => shelf(l) == null)) return setState(() => error = tr('sayRestock'));
    final r = fils(refundAmt.text);
    final refund = how == 'none' || r <= 0 ? null : {'method': 'cash', 'amount': kd(r), 'reference': ''}; // refunds are cash only
    setState(() { busy = true; error = null; });
    try {
      final inv = asJ(await a.api.post('/pos/invoices/${widget.inv['id']}/credit-notes', {
        'reason': reason.text.trim(),
        'lines': [for (final l in picked) {
          'invoice_line_id': l['id'], 'amount': kd(fils(amt[l['id']]!.text)),
          'restock_qty': shelf(l), 'serials': notBack.contains(l['id']) ? const <String>[] : pieces[l['id']] ?? const <String>[],
        }],
        'refund': refund,
      }, key));
      final cn = asList(inv['credit_notes']).last;
      final slip = returnRows(a, inv, cn, [for (final l in picked) (name(l), kd(fils(amt[l['id']]!.text)))]);
      if (!mounted) return;
      await showDialog<void>(context: context, builder: (d) => AlertDialog(
        title: Text('${tr('returnDone')} · ${cn['number']}'),
        content: Text('${tr('returnTotal')}: ${kwd(cn['total'])}'),
        actions: [
          OutlinedButton.icon(icon: const Icon(Icons.print), label: Text(tr('printReturn')), onPressed: () async {
            try {
              final s = await PrinterSettings.load();
              if (s.link == Link.none) throw PrinterError(tr('noPrinter'));
              await printRows(s, slip);
            } catch (e) {
              if (d.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('${tr('printFailed')}: $e')));
            }
          }),
          FilledButton(onPressed: () => Navigator.pop(d), child: Text(tr('done'))),
        ],
      ));
      if (mounted) Navigator.pop(context, inv);
    } catch (e) {
      setState(() { busy = false; error = errText(e); });
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text('${tr('returnWord')} · ${widget.inv['number']}'), actions: [
        TextButton(onPressed: busy ? null : () {
          for (final l in lines) { final f = left(l); amt[l['id']]!.text = f > 0 ? kd(f) : ''; }
          changed();
        }, child: Text(tr('returnAll'))),
      ]),
      body: ListView(padding: const EdgeInsets.all(20), children: [
        for (final l in lines) Card(child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [Row(children: [
            Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(name(l), style: const TextStyle(fontWeight: FontWeight.w700)),
              Text('${kwd(l['line_total'])} · ${tr('left')} ${kwd(kd(left(l)))}', style: const TextStyle(fontSize: 13)),
            ])),
            if (l['kind'] == 'product' && serials(l).isEmpty && !notBack.contains(l['id'])) ...[
              SizedBox(width: 110, child: NumField(controller: stock[l['id']], keyboardType: const TextInputType.numberWithOptions(decimal: true), onChanged: (_) => setState(() => typed.add(l['id'] as int)),
                  decoration: InputDecoration(isDense: true, border: const OutlineInputBorder(), labelText: tr('restockQty')))),
              const SizedBox(width: 10),
            ],
            SizedBox(width: 140, child: NumField(controller: amt[l['id']], enabled: left(l) > 0, onChanged: (_) => changed(),
                keyboardType: const TextInputType.numberWithOptions(decimal: true), textDirection: TextDirection.ltr,
                decoration: InputDecoration(isDense: true, border: const OutlineInputBorder(), hintText: kd(left(l))))),
          ]),
          if (l['kind'] == 'product' && fils(amt[l['id']]!.text) > 0) ...[
            if (!notBack.contains(l['id']) && serials(l).isNotEmpty) Wrap(spacing: 6, runSpacing: 4, children: [
              for (final s in serials(l)) FilterChip(label: Text('${s['serial']}', textDirection: TextDirection.ltr), selected: pieces[l['id']]?.contains('${s['serial']}') ?? false,
                  onSelected: (on) => setState(() { final p = pieces.putIfAbsent(l['id'] as int, () => []); on ? p.add('${s['serial']}') : p.remove('${s['serial']}'); })),
            ]),
            CheckboxListTile(contentPadding: EdgeInsets.zero, dense: true, controlAffinity: ListTileControlAffinity.leading, title: Text(tr('notBack')), value: notBack.contains(l['id']),
                onChanged: (v) => setState(() => v! ? notBack.add(l['id'] as int) : notBack.remove(l['id']))),
          ]]),
        )),
        const SizedBox(height: 8),
        Text('${tr('returnTotal')}: ${kwd(kd(total))}', style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
        const SizedBox(height: 16),
        TextField(controller: reason, decoration: InputDecoration(border: const OutlineInputBorder(), labelText: tr('reason'))),
        const SizedBox(height: 16),
        Text(tr('refundHow'), style: const TextStyle(fontWeight: FontWeight.w700)),
        const SizedBox(height: 6),
        SegmentedButton<String>(
          segments: [
            ButtonSegment(value: 'cash', label: Text(method('cash'))),
            ButtonSegment(value: 'none', label: Text(tr('noRefund'))),
          ],
          selected: {how}, onSelectionChanged: (x) => setState(() => how = x.first)),
        if (how != 'none') ...[
          const SizedBox(height: 12),
          Row(children: [
            SizedBox(width: 200, child: NumField(controller: refundAmt, onChanged: (_) => setState(() => refundTouched = true),
                keyboardType: const TextInputType.numberWithOptions(decimal: true), textDirection: TextDirection.ltr,
                decoration: InputDecoration(border: const OutlineInputBorder(), labelText: tr('refundAmt')))),
            const SizedBox(width: 12),
            Expanded(child: Text(tr('refundCashOnly'), style: const TextStyle(fontSize: 13, color: Colors.black54))),
          ]),
          if (roundingText(handed - safe(refundAmt.text), handed, back: true) case final r?) Padding(padding: const EdgeInsets.only(top: 8), child: Text(r, style: const TextStyle(fontWeight: FontWeight.w700))),
        ],
        if (error != null) Padding(padding: const EdgeInsets.only(top: 12), child: Text(error!, style: const TextStyle(color: Colors.red))),
        const SizedBox(height: 20),
        FilledButton.icon(
          style: FilledButton.styleFrom(backgroundColor: Colors.red.shade700, minimumSize: const Size.fromHeight(52)),
          onPressed: busy ? null : submit, icon: const Icon(Icons.undo), label: Text(tr('confirmReturn'))),
      ]),
    );
  }
}
