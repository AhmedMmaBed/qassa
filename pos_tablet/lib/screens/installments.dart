// Instalments on the tablet: who owes and when (late first), split an invoice's balance into dated parts,
// remind over WhatsApp, and take a payment on an earlier invoice (which settles the parts in order).
import 'package:flutter/material.dart';

import '../api.dart' show newKey;
import '../l10n.dart';
import '../receipts.dart';
import '../state.dart';
import '../numpad.dart';
import 'return.dart' show fils, kd;
import '../retail/money.dart' show safe;
import '../retail/rounding.dart';

String _iso(DateTime d) => '${d.year}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';
DateTime _kuwaitToday() { final n = DateTime.now().toUtc().add(const Duration(hours: 3)); return DateTime(n.year, n.month, n.day); }
DateTime addMonths(DateTime d, int n) {
  final y = d.year + (d.month - 1 + n) ~/ 12, m = (d.month - 1 + n) % 12 + 1;
  final last = DateTime(y, m + 1, 0).day;
  return DateTime(y, m, d.day > last ? last : d.day);
}
String dateText(String iso) { final p = iso.split('-'); return p.length == 3 ? '${p[2]}/${p[1]}/${p[0]}' : iso; }

Color statusColor(String s) => switch (s) { 'paid' => const Color(0xFFDDF6E8), 'late' => const Color(0xFFFDE2E1), 'partial' || 'written_off' => const Color(0xFFFFF2D6), _ => const Color(0xFFEDEFF3) };
Widget statusChip(String s) => Chip(label: Text(tr('inst_$s')), backgroundColor: statusColor(s), visualDensity: VisualDensity.compact);

/// The list: late, open or all plans of this branch.
class InstallmentsList extends StatefulWidget {
  const InstallmentsList({super.key, required this.app});
  final AppState app;
  @override
  State<InstallmentsList> createState() => _InstallmentsListState();
}

class _InstallmentsListState extends State<InstallmentsList> {
  AppState get a => widget.app;
  String show = 'open';
  List<J> rows = [];
  bool loading = false;
  String? error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    if (a.branch == null) return;
    setState(() { loading = true; error = null; });
    try {
      final r = asList(await a.api.get('/pos/installments?show=$show&branch_id=${a.branch!['id']}'));
      if (mounted) setState(() => rows = r);
    } catch (e) {
      if (mounted) setState(() => error = errText(e));
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  Future<void> _openInvoice(J r) async {
    try {
      final inv = asJ(await a.api.get('/pos/invoices/${r['invoice_id']}'));
      if (!mounted) return;
      await showPlan(context, a, inv);
      _load();
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(errText(e))));
    }
  }

  @override
  Widget build(BuildContext context) {
    final left = rows.fold<int>(0, (s, r) => s + fils('${r['left']}'));
    final late = rows.fold<int>(0, (s, r) => s + fils('${r['late']}'));
    return Column(children: [
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
        child: Row(children: [
          SegmentedButton<String>(
            segments: [for (final k in ['late', 'open', 'all']) ButtonSegment(value: k, label: Text(tr('instShow_$k')))],
            selected: {show},
            onSelectionChanged: (v) { show = v.first; _load(); },
          ),
          const Spacer(),
          Text('${tr('instLeft')}: ${kwd(kd(left))}', style: const TextStyle(fontWeight: FontWeight.w700)),
          if (late > 0) ...[const SizedBox(width: 12), Text('${tr('inst_late')}: ${kwd(kd(late))}', style: TextStyle(fontWeight: FontWeight.w800, color: Colors.red.shade700))],
          IconButton(onPressed: _load, icon: const Icon(Icons.refresh)),
        ]),
      ),
      if (error != null) Text(error!, style: const TextStyle(color: Colors.red)),
      Expanded(
        child: loading
            ? const Center(child: CircularProgressIndicator())
            : rows.isEmpty
                ? Center(child: Text(tr('instEmpty')))
                : ListView.separated(
                    padding: const EdgeInsets.symmetric(horizontal: 16),
                    itemCount: rows.length,
                    separatorBuilder: (_, __) => const SizedBox(height: 6),
                    itemBuilder: (_, i) {
                      final r = rows[i];
                      final next = r['next'] is Map ? asJ(r['next']) : null;
                      final isLate = '${r['late']}' != '0.000';
                      return Card(child: ListTile(
                        onTap: () => _openInvoice(r),
                        title: Text('${r['customer_name']} · ${r['invoice_number']}'),
                        subtitle: Text(next == null ? tr('${r['written_off'] ?? '0.000'}' == '0.000' ? 'inst_paid' : 'inst_written_off')
                            : '${tr('instNext')}: ${dateText('${next['due_date']}')} (${next['seq']}/${r['count']}) · ${kwd(next['left'])}'),
                        trailing: Row(mainAxisSize: MainAxisSize.min, children: [
                          Text(kwd(r['left']), textDirection: TextDirection.ltr, style: const TextStyle(fontWeight: FontWeight.w800)),
                          const SizedBox(width: 8),
                          if (isLate) statusChip('late'),
                          if (next != null) IconButton(tooltip: tr('instRemind'), icon: const Icon(Icons.chat, color: Color(0xFF25D366)),
                              onPressed: () => remind(context, a, r['id'] as int)),
                        ]),
                      ));
                    },
                  ),
      ),
    ]);
  }
}

Future<void> remind(BuildContext context, AppState a, int planId) async {
  try {
    final r = asJ(await a.api.post('/pos/installments/$planId/remind'));
    if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('${tr('instReminded')} ${r['to']}')));
  } catch (e) {
    if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(errText(e))));
  }
}

/// The invoice's instalments: the plan with its parts, or the form to split what is owed. Also collects a payment.
Future<void> showPlan(BuildContext context, AppState a, J inv) =>
    showDialog<void>(context: context, builder: (_) => _PlanDialog(a: a, inv: inv));

class _PlanDialog extends StatefulWidget {
  const _PlanDialog({required this.a, required this.inv});
  final AppState a;
  final J inv;
  @override
  State<_PlanDialog> createState() => _PlanDialogState();
}

class _PlanDialogState extends State<_PlanDialog> {
  AppState get a => widget.a;
  late J inv = widget.inv;
  J? plan;
  bool loading = true, busy = false, making = false;
  String? error;
  int parts = 3;
  String every = 'month';
  late DateTime first = addMonths(_kuwaitToday(), 1);
  String key = newKey();

  String get balance => '${asJ(inv['state'] ?? {})['balance'] ?? '0.000'}';
  bool get owes => fils(balance) > 0;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final r = await Future.wait([a.api.get('/pos/invoices/${inv['id']}/installments'), a.api.get('/pos/invoices/${inv['id']}')]);
      final p = asJ(r[0])['plan'];
      if (mounted) setState(() { plan = p is Map ? asJ(p) : null; inv = asJ(r[1]); loading = false; });
    } catch (e) {
      if (mounted) setState(() { error = errText(e); loading = false; });
    }
  }

  List<(int, DateTime, String)> get preview {
    final f = fils(balance), each = f ~/ parts;
    return [for (var i = 0; i < parts; i++)
      (i + 1, every == 'month' ? addMonths(first, i) : first.add(Duration(days: i * (every == 'week' ? 7 : 14))), kd(i == parts - 1 ? f - each * (parts - 1) : each))];
  }

  Future<void> _save() async {
    setState(() { busy = true; error = null; });
    try {
      await a.api.post('/pos/invoices/${inv['id']}/installments', {'parts': parts, 'first_due': _iso(first), 'every': every}, key);
      key = newKey();
      making = false;
      await _load();
    } catch (e) {
      setState(() => error = errText(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> _cancel() async {
    final ok = await showDialog<bool>(context: context, builder: (d) => AlertDialog(content: Text(tr('instCancelConfirm')), actions: [
      TextButton(onPressed: () => Navigator.pop(d, false), child: Text(tr('cancel'))),
      FilledButton(onPressed: () => Navigator.pop(d, true), child: Text(tr('instCancel'))),
    ]));
    if (ok != true) return;
    try {
      await a.api.delete('/pos/invoices/${inv['id']}/installments');
      await _load();
    } catch (e) {
      setState(() => error = errText(e));
    }
  }

  Future<void> _collect() async {
    final paid = await showCollect(context, a, inv, suggested: plan?['next'] is Map ? '${asJ(plan!['next'])['left']}' : balance);
    if (paid) await _load();
  }

  @override
  Widget build(BuildContext context) {
    final hasCustomer = inv['customer'] != null;
    return AlertDialog(
      title: Text('${inv['number']} · ${inv['customer_name'] ?? ''}'),
      content: SizedBox(width: 480, child: loading ? const SizedBox(height: 120, child: Center(child: CircularProgressIndicator())) : SingleChildScrollView(
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [
          Text('${tr('balance')}: ${kwd(balance)}', style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 16)),
          const SizedBox(height: 8),
          if (plan != null) ...[
            for (final i in asList(plan!['items'])) ListTile(
              dense: true,
              leading: CircleAvatar(radius: 14, child: Text('${i['seq']}')),
              title: Text(dateText('${i['due_date']}')),
              subtitle: '${i['left']}' != '${i['amount']}' && '${i['left']}' != '0.000' ? Text('${tr('instLeft')}: ${kwd(i['left'])}') : null,
              trailing: Row(mainAxisSize: MainAxisSize.min, children: [Text(kwd(i['amount']), textDirection: TextDirection.ltr), const SizedBox(width: 8), statusChip('${i['status']}')]),
            ),
          ] else if (making) ...[
            Text(tr('instParts'), style: const TextStyle(fontWeight: FontWeight.w700)),
            Wrap(spacing: 8, children: [for (final n in [2, 3, 4, 6, 12]) ChoiceChip(label: Text('$n'), selected: parts == n, onSelected: (_) => setState(() => parts = n))]),
            const SizedBox(height: 8),
            Row(children: [
              Expanded(child: OutlinedButton.icon(icon: const Icon(Icons.calendar_month), label: Text('${tr('instFirst')}: ${dateText(_iso(first))}'),
                  onPressed: () async {
                    final d = await showDatePicker(context: context, initialDate: first, firstDate: _kuwaitToday(), lastDate: _kuwaitToday().add(const Duration(days: 730)));
                    if (d != null) setState(() => first = d);
                  })),
              const SizedBox(width: 8),
              DropdownButton<String>(value: every, items: [for (final k in ['month', '2weeks', 'week']) DropdownMenuItem(value: k, child: Text(tr('instEv_$k')))],
                  onChanged: (v) => setState(() => every = v ?? 'month')),
            ]),
            const SizedBox(height: 8),
            for (final (n, d, amt) in preview) Padding(padding: const EdgeInsets.symmetric(vertical: 2), child: Row(children: [
              Expanded(child: Text('${tr('instPart')} $n · ${dateText(_iso(d))}')), Text(kwd(amt), textDirection: TextDirection.ltr, style: const TextStyle(fontWeight: FontWeight.w700))])),
            const SizedBox(height: 6),
            Text(tr('instHelp'), style: const TextStyle(fontSize: 12, color: Colors.black54)),
          ] else if (owes && a.can('pos.credit_sale') && !hasCustomer)
            Text(tr('instNeedCustomer'), style: const TextStyle(color: Colors.black54)),
          if (error != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text(error!, style: const TextStyle(color: Colors.red))),
        ]),
      )),
      actions: [
        if (plan != null && plan!['next'] != null) OutlinedButton.icon(onPressed: () => remind(context, a, plan!['id'] as int),
            icon: const Icon(Icons.chat, color: Color(0xFF25D366)), label: Text(tr('instRemind'))),
        if (plan != null && a.can('pos.credit_sale')) TextButton(onPressed: _cancel, child: Text(tr('instCancel'))),
        if (plan == null && !making && owes && hasCustomer && a.can('pos.credit_sale'))
          OutlinedButton.icon(onPressed: () => setState(() => making = true), icon: const Icon(Icons.calendar_month), label: Text(tr('instMake'))),
        if (making) FilledButton(onPressed: busy ? null : _save, child: Text(tr('instSave'))),
        if (!making && owes && a.can('pos.sell')) FilledButton.icon(onPressed: _collect, icon: const Icon(Icons.payments), label: Text(tr('collect'))),
        TextButton(onPressed: () => Navigator.pop(context), child: Text(tr('done'))),
      ],
    );
  }
}

/// Take money on an earlier invoice: cash (needs an open shift), KNET or the salon's own methods.
Future<bool> showCollect(BuildContext context, AppState a, J inv, {String? suggested}) async {
  final amount = TextEditingController(text: suggested ?? '${asJ(inv['state'] ?? {})['balance']}');
  final ref = TextEditingController();
  var method = 'cash';
  String? error;
  var busy = false;
  final key = newKey();
  final knetRef = a.salonSettings?['knet_reference'] != false;
  final r = await showDialog<bool>(context: context, builder: (d) => StatefulBuilder(builder: (d, set) {
    final custom = method.startsWith('custom:') ? a.activePayMethods.where((m) => 'custom:${m['id']}' == method).firstOrNull : null;
    final needsRef = method == 'transfer' || (method == 'knet' && knetRef) || (custom?['needs_reference'] == true);
    // rounding is for the cash that leaves nothing owed
    final owed = safe(asJ(inv['state'] ?? {})['balance']), cashRow = <J>[{'method': method, 'amount': amount.text}], extra = cashExtra(cashRow, owed, rounds(a));
    return AlertDialog(
      title: Text('${tr('collect')} · ${inv['number']}'),
      content: SizedBox(width: 420, child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Wrap(spacing: 8, runSpacing: 6, children: [
          for (final m in ['cash', 'knet']) ChoiceChip(label: Text(tr('m_$m')), selected: method == m, onSelected: (_) => set(() => method = m)),
          for (final m in a.activePayMethods) ChoiceChip(label: Text(a.ownMethodName({'method': 'custom:${m['id']}'}) ?? ''),
              selected: method == 'custom:${m['id']}', onSelected: (_) => set(() => method = 'custom:${m['id']}')),
        ]),
        const SizedBox(height: 10),
        NumField(controller: amount, onChanged: (_) => set(() {}), keyboardType: const TextInputType.numberWithOptions(decimal: true), textDirection: TextDirection.ltr,
            decoration: InputDecoration(labelText: tr('amount'), suffixText: isAr ? 'د.ك' : 'KWD')),
        if (roundingText(extra, safe(amount.text) + extra) case final r?) Padding(padding: const EdgeInsets.only(top: 8), child: Text(r, style: const TextStyle(fontWeight: FontWeight.w700))),
        if (needsRef) TextField(controller: ref, textDirection: TextDirection.ltr, decoration: InputDecoration(labelText: tr('approval'))),
        if (error != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text(error!, style: const TextStyle(color: Colors.red))),
      ])),
      actions: [
        TextButton(onPressed: () => Navigator.pop(d, false), child: Text(tr('cancel'))),
        FilledButton(onPressed: busy ? null : () async {
          set(() { busy = true; error = null; });
          final p = <String, dynamic>{'method': method.startsWith('custom:') ? 'custom' : method, 'amount': kd(fils(amount.text)), 'reference': ref.text.trim()};
          if (method.startsWith('custom:')) p['method_id'] = int.parse(method.substring(7));
          try {
            await a.api.post('/pos/invoices/${inv['id']}/payments', {'payments': roundCash([p], owed, rounds(a))}, key);
            if (d.mounted) Navigator.pop(d, true);
          } catch (e) {
            set(() { error = errText(e); busy = false; });
          }
        }, child: Text(tr('collect'))),
      ],
    );
  }));
  return r == true;
}
