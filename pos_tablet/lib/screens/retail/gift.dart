// Selling a gift card, and handing it over once it is paid: its number can only be read on the day it is sold.
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:kuw1_hardware/kuw1_hardware.dart';
import 'package:kuw1_ui/kuw1_ui.dart';
import 'package:qr/qr.dart';

import '../../l10n.dart';
import '../../printer.dart';
import '../../retail/gift.dart';
import '../../retail/money.dart';
import '../../state.dart';
import 'dialogs.dart';

Future<NewCard?> sellCard(BuildContext context) => showDialog<NewCard>(context: context, builder: (_) => const _SellCard());

class _SellCard extends StatefulWidget {
  const _SellCard();
  @override
  State<_SellCard> createState() => _SellCardState();
}

class _SellCardState extends State<_SellCard> {
  final code = TextEditingController(), name = TextEditingController(), message = TextEditingController();
  String amount = '';
  bool printed = false;
  DateTime? until;

  @override
  void dispose() {
    for (final c in [code, name, message]) { c.dispose(); }
    super.dispose();
  }

  bool get ready => safe(amount) > zero && (!printed || code.text.trim().length >= 10);
  static String iso(DateTime d) => d.toIso8601String().substring(0, 10);

  @override
  Widget build(BuildContext context) => OnScan(
      onCode: (c) => setState(() { printed = true; code.text = c.trim(); }),
      child: AlertDialog(
          title: Text(tr('sellCard')),
          content: SizedBox(width: 420, child: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Wrap(spacing: 8, runSpacing: 8, children: [
              for (final v in const ['5.000', '10.000', '20.000', '50.000'])
                ChoiceChip(label: Text(show(v)), showCheckmark: false, padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 12), selected: amount == v, onSelected: (_) => setState(() => amount = v)),
            ]),
            const SizedBox(height: 10),
            OutlinedButton(
                onPressed: () async {
                  final v = await typeNumber(context, tr('cardAmount'), amount);
                  if (v == null || !context.mounted) return;
                  if (toFils(v) == null) return toast(context, errText('amount_invalid'));
                  setState(() => amount = fromFils(safe(v)));
                },
                child: Row(children: [Expanded(child: Text(tr('cardAmount'))), const SizedBox(width: 8), Flexible(child: FittedBox(child: Num(amount.isEmpty ? '—' : show(amount), size: 18)))])),
            SwitchListTile(contentPadding: EdgeInsets.zero, title: Text(tr('cardPrinted')), subtitle: Text(tr('cardPrintedHelp')), value: printed, onChanged: (v) => setState(() => printed = v)),
            if (printed) TextField(controller: code, maxLength: 40, textDirection: TextDirection.ltr, enableSuggestions: false, autocorrect: false,
                decoration: InputDecoration(labelText: tr('giftNumber')), onChanged: (_) => setState(() {})),
            TextField(controller: name, maxLength: 120, decoration: InputDecoration(labelText: tr('cardFor'), counterText: '')),
            const SizedBox(height: 10),
            TextField(controller: message, maxLength: 300, decoration: InputDecoration(labelText: tr('cardMessage'), counterText: '')),
            const SizedBox(height: 10),
            Row(children: [
              Expanded(child: OutlinedButton.icon(
                  icon: const Icon(Icons.event_outlined), label: Text(until == null ? tr('cardNoEnd') : '${tr('cardUntil')} \u2066${iso(until!)}\u2069'),
                  onPressed: () async {
                    final now = DateTime.now(), d = await showDatePicker(context: context, initialDate: until ?? DateTime(now.year + 1, now.month, now.day), firstDate: now, lastDate: DateTime(now.year + 10));
                    if (d != null && mounted) setState(() => until = d);
                  })),
              if (until != null) IconButton(tooltip: tr('remove'), icon: const Icon(Icons.close), onPressed: () => setState(() => until = null)),
            ]),
          ]))),
          actions: [
            TextButton(onPressed: () => Navigator.pop(context), child: Text(tr('cancel'))),
            FilledButton(
                onPressed: !ready ? null : () => Navigator.pop(context, NewCard(amount: amount, code: printed ? code.text.trim() : '', until: until == null ? null : iso(until!), name: name.text.trim(), message: message.text.trim())),
                child: Text(tr('cardAdd'))),
          ]));
}

/// The paper given to the buyer: worth, number, and the same number as a code to scan.
List<PRow> cardRows(AppState a, List<J> cards) => [
      for (final (i, c) in cards.indexed) ...[
        if (i > 0) PRow('hr'),
        PRow('c', text: a.salonName, bold: true),
        PRow('c', text: tr('m_gift'), bold: true),
        for (final s in ['${c['recipient'] ?? ''}'.isEmpty ? '' : '${tr('cardFor')}: ${c['recipient']}', '${c['message'] ?? ''}']) if (s.isNotEmpty) PRow('c', text: s),
        PRow('r', left: tr('giftBalance'), right: show(c['balance']), bold: true),
        if (c['expires_on'] != null) PRow('r', left: tr('cardUntil'), right: '${c['expires_on']}'),
        if ('${c['code'] ?? ''}'.isNotEmpty) PRow('qr', text: '${c['code']}'),
        PRow('c', text: '${c['code'] ?? ''}'.isEmpty ? '****${c['last4']}' : '${c['code']}', bold: true),
      ],
    ];

Future<void> handOver(BuildContext context, AppState a, int invoice) => showDialog<void>(context: context, barrierDismissible: false, builder: (_) => HandOver(app: a, invoice: invoice));

class HandOver extends StatefulWidget {
  const HandOver({super.key, required this.app, required this.invoice});
  final AppState app;
  final int invoice;
  @override
  State<HandOver> createState() => _HandOverState();
}

class _HandOverState extends State<HandOver> {
  List<J>? cards;
  String? error;

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    setState(() => error = null);
    try {
      final r = asList(await widget.app.api.post('/pos/invoices/${widget.invoice}/gift-cards'));
      if (mounted) setState(() => cards = r);
    } catch (e) {
      if (mounted) setState(() => error = errText(e));
    }
  }

  Future<void> paper() async {
    try {
      final s = await PrinterSettings.load();
      if (s.link == Link.none) { if (mounted) toast(context, tr('noPrinter')); return; }
      await printRows(s, cardRows(widget.app, cards!));
    } catch (e) {
      if (mounted) toast(context, '${tr('printFailed')}: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    final tone = Tones.of(context), readable = (cards ?? []).any((c) => '${c['code'] ?? ''}'.isNotEmpty);
    return AlertDialog(
        title: Text(tr('m_gift')),
        content: SizedBox(width: 380, child: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, children: [
          if (cards == null && error == null) const Padding(padding: EdgeInsets.all(24), child: CircularProgressIndicator()),
          Err(error),
          for (final c in cards ?? <J>[]) ...[
            Num(show(c['balance']), size: 24),
            if ('${c['recipient'] ?? ''}'.isNotEmpty) Text('${tr('cardFor')}: ${c['recipient']}'),
            if (c['expires_on'] != null) Text('${tr('cardUntil')} \u2066${c['expires_on']}\u2069', style: TextStyle(color: tone.muted)),
            const SizedBox(height: 8),
            if ('${c['code'] ?? ''}'.isNotEmpty) ColoredBox(color: Colors.white, child: Padding(padding: const EdgeInsets.all(12), child: CustomPaint(size: const Size.square(150), painter: _Qr('${c['code']}')))),
            const SizedBox(height: 6),
            SelectableText('${c['code'] ?? ''}'.isEmpty ? '****${c['last4']}' : '${c['code']}', textDirection: TextDirection.ltr, style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 17)),
            const Divider(height: 24),
          ],
          if (readable) Text(tr('cardOnce'), textAlign: TextAlign.center, style: TextStyle(color: tone.warn, fontWeight: FontWeight.w700)),
        ]))),
        actionsOverflowButtonSpacing: 8,
        actions: [
          if (error != null) OutlinedButton(onPressed: load, child: Text(tr('retry'))),
          if (readable) OutlinedButton.icon(icon: const Icon(Icons.copy), label: Text(tr('copy')), onPressed: () async {
            await Clipboard.setData(ClipboardData(text: [for (final c in cards!) if ('${c['code'] ?? ''}'.isNotEmpty) '${c['code']}'].join('\n')));
            if (context.mounted) toast(context, tr('copied'));
          }),
          if (cards != null) OutlinedButton.icon(onPressed: paper, icon: const Icon(Icons.print), label: Text(tr('print'))),
          FilledButton(onPressed: () => Navigator.pop(context), child: Text(tr('done'))),
        ]);
  }
}

class _Qr extends CustomPainter {
  _Qr(this.data);
  final String data;
  @override
  void paint(Canvas canvas, Size size) {
    final q = QrImage(QrCode(payload: QrPayload.fromString(data), errorCorrectLevel: QrErrorCorrectLevel.medium)), d = size.width / q.moduleCount;
    final p = Paint()..color = Colors.black..isAntiAlias = false;
    for (var r = 0; r < q.moduleCount; r++) {
      for (var c = 0; c < q.moduleCount; c++) {
        if (q.isDark(r, c)) canvas.drawRect(Rect.fromLTWH(c * d, r * d, d + .2, d + .2), p);
      }
    }
  }

  @override
  bool shouldRepaint(_Qr old) => old.data != data;
}
