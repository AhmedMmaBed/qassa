// The shift (cash drawer): open with the float, close with a count of each note and coin, then print the shift
// report (totals, payment methods, drawer, each staff member's sales). Past shifts can reprint their report.
import 'package:flutter/material.dart';

import '../l10n.dart';
import '../printer.dart';
import '../receipts.dart';
import '../state.dart';
import '../numpad.dart';
import '../retail/money.dart' show safe, zero;
import 'cash_move.dart';
import 'retail/dialogs.dart' show withBoss;

const notes = ['20.000', '10.000', '5.000', '1.000', '0.500', '0.250'];
const coins = ['0.100', '0.050', '0.020', '0.010', '0.005'];

String denomLabel(String d) {
  final f = (double.parse(d) * 1000).round();
  if (f >= 1000) return isAr ? '${f ~/ 1000} دينار' : '${f ~/ 1000} KD';
  if (f == 500) return isAr ? 'نصف دينار' : 'Half KD';
  if (f == 250) return isAr ? 'ربع دينار' : 'Quarter KD';
  return isAr ? '$f فلس' : '$f fils';
}

class ShiftScreen extends StatefulWidget {
  const ShiftScreen({super.key, required this.app});
  final AppState app;
  @override
  State<ShiftScreen> createState() => _ShiftScreenState();
}

class _ShiftScreenState extends State<ShiftScreen> {
  AppState get a => widget.app;
  List<J> history = [], moves = [];
  bool busy = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    if (a.branch == null) return;
    try {
      final all = asList(await a.api.get('/pos/sessions?branch_id=${a.branch!['id']}'));
      await a.refreshShift();
      if (mounted) setState(() => history = all);
    } catch (e) {
      _toast(errText(e));
    }
    await _loadMoves();
  }

  /// The cash moves of this drawer since the shift was opened.
  Future<void> _loadMoves() async {
    final s = a.shift, b = a.branch;
    var rows = <J>[];
    if (s != null && b?['legal_entity'] != null && a.can('cash.session.open')) {
      try {
        final since = DateTime.parse('${s['opened_at']}'), all = asList((await a.api.get('/accounting/treasury?legal_entity_id=${b!['legal_entity']}'))['transfers']);
        bool here(J x, String side) => x['${side}_kind'] == 'drawer' && x['${side}_branch'] == b['id'] && x['${side}_register'] == s['register'];
        rows = all.where((x) => x['status'] != 'cancelled' && (here(x, 'from') || here(x, 'to')) && !DateTime.parse('${x['created_at']}').isBefore(since)).toList();
      } catch (_) {/* the shift works without the list */}
    }
    if (mounted) setState(() => moves = rows);
  }

  Future<void> _move() async {
    final r = await moveCash(context, a);
    if (r == null) return;
    _toast(tr(r['status'] == 'pending' ? 'moveAsked' : 'moveDone'));
    await a.refreshShift();
    await _loadMoves();
  }

  void _toast(String t) { if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t))); }

  Future<void> _open() async {
    final c = TextEditingController();
    final ok = await showDialog<bool>(context: context, builder: (d) => AlertDialog(
      title: Text(tr('openShift')),
      content: NumField(controller: c, autofocus: true, textDirection: TextDirection.ltr, keyboardType: const TextInputType.numberWithOptions(decimal: true),
          decoration: InputDecoration(labelText: tr('float'), helperText: tr('floatHelp'))),
      actions: [TextButton(onPressed: () => Navigator.pop(d, false), child: Text(tr('cancel'))), FilledButton(onPressed: () => Navigator.pop(d, true), child: Text(tr('save')))],
    ));
    if (ok != true) return;
    setState(() => busy = true);
    try {
      await a.api.post('/pos/sessions', {'branch_id': a.branch!['id'], 'opening_float': c.text.trim().isEmpty ? '0' : c.text.trim()});
      await _load();
    } catch (e) {
      _toast(errText(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> _close() async {
    final shift = a.shift!;
    final blind = shift['expected_now'] == null;   // counts without being told what it should hold (D-025)
    final expected = safe(shift['expected_now']);
    var empty = false;
    final counts = {for (final d in [...notes, ...coins]) d: TextEditingController()};
    final notesC = TextEditingController();
    final ok = await showDialog<bool>(context: context, builder: (d) => StatefulBuilder(builder: (d, set) {
      final counted = counts.entries.fold<int>(0, (s, e) => s + (double.parse(e.key) * 1000).round() * (int.tryParse(e.value.text) ?? 0));
      return AlertDialog(
        title: Text(tr('closeShift')),
        content: SizedBox(width: 460, child: SingleChildScrollView(child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          if (!blind && expected == zero) Text(tr('noCashToCount')) else ...[
            Text(tr(blind ? 'blindHelp' : 'countHelp')),
            const SizedBox(height: 8),
            for (final den in [...notes, ...coins])
              Padding(padding: const EdgeInsets.symmetric(vertical: 3), child: Row(children: [
                SizedBox(width: 120, child: Text(denomLabel(den), style: const TextStyle(fontWeight: FontWeight.w700))),
                SizedBox(width: 90, child: NumField(controller: counts[den], textDirection: TextDirection.ltr, keyboardType: TextInputType.number,
                    onChanged: (_) => set(() {}))),
                const Spacer(),
                Text((int.tryParse(counts[den]!.text) ?? 0) > 0 ? kwd((double.parse(den) * (int.tryParse(counts[den]!.text) ?? 0)).toStringAsFixed(3)) : '—',
                    textDirection: TextDirection.ltr),
              ])),
            const Divider(),
            Row(children: [Text(tr('counted'), style: const TextStyle(fontWeight: FontWeight.w800)), const Spacer(), Text(kwd((counted / 1000).toStringAsFixed(3)), textDirection: TextDirection.ltr)]),
            if (blind && counted == 0) SwitchListTile(contentPadding: EdgeInsets.zero, title: Text(tr('emptyDrawer')), value: empty, onChanged: (v) => set(() => empty = v)),
            if (!blind) Row(children: [Text(tr('expected')), const Spacer(), Text(kwd(shift['expected_now'] ?? '0'), textDirection: TextDirection.ltr)]),
          ],
          const SizedBox(height: 8),
          TextField(controller: notesC, decoration: InputDecoration(labelText: isAr ? 'ملاحظات' : 'Notes')),
        ]))),
        actions: [TextButton(onPressed: () => Navigator.pop(d, false), child: Text(tr('cancel'))), FilledButton(onPressed: blind && counted == 0 && !empty ? null : () => Navigator.pop(d, true), child: Text(tr('save')))],
      );
    }));
    if (ok != true) return;
    setState(() => busy = true);
    try {
      final den = {for (final e in counts.entries) if ((int.tryParse(e.value.text) ?? 0) > 0) e.key: int.parse(e.value.text)};
      if (!mounted) return;
      final done = await withBoss(context, a, 'close', (h) => a.api.post('/pos/sessions/${shift['id']}/close', {'denominations': den, 'notes': notesC.text, if (blind && den.isEmpty) 'counted_cash': '0'}, null, h));
      if (!done) return;
      await _load();
      await _report(shift['id'] as int, print: true);
    } catch (e) {
      _toast(errText(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> _report(int id, {bool print = false}) async {
    try {
      final r = asJ(await a.api.get('/pos/sessions/$id/report'));
      final rows = shiftRows(a, r);
      if (print) await _print(rows);
      if (!mounted) return;
      showDialog<void>(context: context, builder: (d) => AlertDialog(
        title: Text(tr('shiftReport')),
        content: SizedBox(width: 420, child: SingleChildScrollView(child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          for (final row in rows)
            if (row.kind == 'hr') const Divider()
            else if (row.kind == 'r') Padding(padding: const EdgeInsets.symmetric(vertical: 2), child: Row(children: [
              Expanded(child: Text(row.left, style: TextStyle(fontWeight: row.bold ? FontWeight.w800 : FontWeight.w400, fontSize: row.small ? 12 : 14))),
              Text(row.right, textDirection: TextDirection.ltr, style: TextStyle(fontWeight: row.bold ? FontWeight.w800 : FontWeight.w500, fontSize: row.small ? 12 : 14)),
            ]))
            else Text(row.text, textAlign: TextAlign.center, style: TextStyle(fontWeight: row.bold ? FontWeight.w800 : FontWeight.w400, fontSize: row.small ? 12 : 14)),
        ]))),
        actions: [
          OutlinedButton.icon(onPressed: () => _print(rows), icon: const Icon(Icons.print), label: Text(tr('print'))),
          FilledButton(onPressed: () => Navigator.pop(d), child: Text(tr('done'))),
        ],
      ));
    } catch (e) {
      _toast(errText(e));
    }
  }

  Future<void> _print(List<PRow> rows) async {
    try {
      final s = await PrinterSettings.load();
      if (s.link == Link.none) { _toast(tr('noPrinter')); return; }
      await printRows(s, rows);
    } catch (e) {
      _toast('${tr('printFailed')}: $e');
    }
  }

  bool _due(J? s) => s?['close_due_at'] != null && !DateTime.parse('${s!['close_due_at']}').isAfter(DateTime.now());

  @override
  Widget build(BuildContext context) => ListenableBuilder(
        listenable: a,
        builder: (context, _) {
          final s = a.shift;
          return RefreshIndicator(
            onRefresh: _load,
            child: ListView(padding: const EdgeInsets.all(20), children: [
              LayoutBuilder(builder: (context, box) {
                final button = FilledButton.icon(
                  onPressed: busy || a.mustPickRegister ? null : (s == null ? _open : _close),
                  icon: Icon(s == null ? Icons.key : Icons.lock),
                  label: Text(s == null ? tr('openShift') : tr('closeShift')),
                );
                final narrow = box.maxWidth < 560, may = a.can('cash.session.open');
                return Card(child: Padding(padding: const EdgeInsets.all(20), child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  Row(children: [
                    Icon(s == null ? Icons.lock : Icons.lock_open, size: 40, color: s == null ? Colors.red : const Color(0xFF14713A)),
                    const SizedBox(width: 16),
                    Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Text('${s == null ? tr('shiftClosed') : tr('shiftOpen')}${a.register == null ? '' : ' · ${a.registers.where((r) => r['id'] == a.register).firstOrNull?['name'] ?? ''}'}', style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
                      if (s != null) Text(['${tr('openedAt')}: ${when(s['opened_at'] as String?)}', '${tr('float')}: ${kwd(s['opening_float'])}', if (s['expected_now'] != null) '${tr('expected')}: ${kwd(s['expected_now'])}', if (s['close_due_at'] != null) '${tr('closeAt')}: ${when(s['close_due_at'] as String?)}'].join(narrow ? '\n' : ' · ')),
                      if (_due(s)) Text(tr('closeDue'), style: const TextStyle(color: Colors.red, fontWeight: FontWeight.w800)),
                    ])),
                    if (may && !narrow) button,
                  ]),
                  if (may && narrow) Padding(padding: const EdgeInsets.only(top: 14), child: button),
                  if (may && s != null && a.branch?['legal_entity'] != null) Padding(padding: const EdgeInsets.only(top: 10), child: OutlinedButton.icon(
                      onPressed: busy || a.offline || a.training ? null : _move, icon: const Icon(Icons.swap_horiz), label: Text(tr('moveCash')))),
                ])));
              }),
              const SizedBox(height: 12),
              for (final m in moves) MoveRow(m),
              for (final h in history.where((h) => h['status'] == 'closed').take(30))
                Card(child: ListTile(
                  title: Text('${'${h['register_name'] ?? ''}'.isEmpty ? '' : '${h['register_name']} · '}${when(h['opened_at'] as String?)} → ${when(h['closed_at'] as String?)}'),
                  subtitle: Text('${tr('expected')}: ${kwd(h['expected_cash'] ?? '0')} · ${tr('counted')}: ${kwd(h['counted_cash'] ?? '0')}'
                      '${h['variance'] != null && h['variance'] != '0.000' ? ' · ${tr('variance')}: ${kwd(h['variance'])}' : ''}'),
                  trailing: OutlinedButton.icon(onPressed: () => _report(h['id'] as int), icon: const Icon(Icons.summarize), label: Text(tr('shiftReport'))),
                )),
            ]),
          );
        },
      );
}
