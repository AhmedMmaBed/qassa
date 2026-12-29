// Cash between the open drawer and the branch's safe, from the shift screen.
import 'package:flutter/material.dart';
import 'package:kuw1_ui/kuw1_ui.dart';

import '../l10n.dart';
import '../receipts.dart' show when;
import '../retail/cash_move.dart';
import '../retail/money.dart';
import '../state.dart';
import 'retail/dialogs.dart';

/// Returns the move once the server has it.
Future<J?> moveCash(BuildContext context, AppState a) async {
  final m = CashMoves(a), left = await m.waiting();
  if (!context.mounted) return null;
  return showDialog<J>(context: context, barrierDismissible: false, builder: (_) => _MoveCash(moves: m, left: left));
}

class _MoveCash extends StatefulWidget {
  const _MoveCash({required this.moves, this.left});
  final CashMoves moves;
  final J? left;
  @override
  State<_MoveCash> createState() => _MoveCashState();
}

class _MoveCashState extends State<_MoveCash> {
  final note = TextEditingController();
  late J? left = widget.left; // sent, and not answered
  bool out = true, busy = false;
  String amount = '';
  String? error;

  @override
  void dispose() {
    note.dispose();
    super.dispose();
  }

  Future<void> send(J move) async {
    setState(() { busy = true; error = null; });
    try {
      final r = await widget.moves.send(move);
      if (mounted) Navigator.pop(context, r);
    } catch (e) {
      final w = await widget.moves.waiting();
      if (mounted) setState(() { busy = false; left = w; error = errText(e); });
    }
  }

  @override
  Widget build(BuildContext context) {
    final l = left;
    return AlertDialog(
        title: Text(tr('moveCash')),
        content: SizedBox(width: 400, child: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          if (l != null) ...[
            Text(tr('moveUnanswered'), style: const TextStyle(height: 1.6)),
            const SizedBox(height: 10),
            Row(children: [Expanded(child: Text(tr(l['out'] == true ? 'moveOut' : 'moveIn'), style: const TextStyle(fontWeight: FontWeight.w700))), const SizedBox(width: 8), Flexible(child: FittedBox(child: Num(show(l['amount']), size: 18)))]),
          ] else ...[
            SegmentedButton<bool>(showSelectedIcon: false, selected: {out}, onSelectionChanged: (v) => setState(() => out = v.first),
                segments: [ButtonSegment(value: true, label: Text(tr('moveOut'))), ButtonSegment(value: false, label: Text(tr('moveIn')))]),
            const SizedBox(height: 12),
            OutlinedButton(
                onPressed: () async {
                  final v = await typeNumber(context, tr('amount'), amount);
                  if (v == null || !context.mounted) return;
                  if (toFils(v) == null) return toast(context, errText('amount_invalid'));
                  setState(() => amount = fromFils(safe(v)));
                },
                child: Row(children: [Expanded(child: Text(tr('amount'))), const SizedBox(width: 8), Flexible(child: FittedBox(child: Num(amount.isEmpty ? '—' : show(amount), size: 20)))])),
            const SizedBox(height: 10),
            TextField(controller: note, maxLength: 200, decoration: InputDecoration(labelText: tr('moveNote'), counterText: '')),
          ],
          Err(error),
        ]))),
        actionsOverflowButtonSpacing: 8,
        actions: [
          TextButton(onPressed: busy ? null : () => Navigator.pop(context), child: Text(tr('cancel'))),
          if (l != null) TextButton(onPressed: busy ? null : () async { await widget.moves.forget(); if (mounted) setState(() { left = null; error = null; }); }, child: Text(tr('moveChecked'))),
          FilledButton(
              onPressed: busy ? null : l != null ? () => send(l) : safe(amount) <= zero ? null : () => send(widget.moves.request(out: out, amount: amount, note: note.text)),
              child: Text(tr(l != null ? 'sendAgain' : 'moveCash'))),
        ]);
  }
}

/// A move of this drawer, as the shift screen lists it.
class MoveRow extends StatelessWidget {
  const MoveRow(this.move, {super.key});
  final J move;
  @override
  Widget build(BuildContext context) {
    final tone = Tones.of(context), out = move['from_kind'] == 'drawer', st = '${move['status']}';
    final place = '${out ? move['to_kind'] : move['from_kind']}';
    return Card(child: ListTile(
        leading: Icon(out ? Icons.north_east : Icons.south_west, color: tone.accent),
        title: Text('${tr(out ? 'movedTo' : 'movedFrom')} ${tr('pl_$place')}'),
        subtitle: Text(['${move['created_by_name'] ?? ''}', when(move['created_at'] as String?), '${move['note'] ?? ''}'].where((x) => x.isNotEmpty).join(' · ')),
        trailing: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.end, children: [
          Num(show(move['amount'])),
          if (st == 'pending') Text(tr('moveWaits'), style: TextStyle(color: tone.warn, fontSize: 12, fontWeight: FontWeight.w700)),
        ])));
  }
}
