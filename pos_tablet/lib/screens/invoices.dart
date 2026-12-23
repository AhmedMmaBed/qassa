// Today's invoices of the branch (or another day): open one to see it and reprint its receipt.
import 'package:flutter/material.dart';

import '../l10n.dart';
import '../printer.dart';
import '../receipts.dart';
import '../state.dart';
import '../whatsapp.dart';
import 'installments.dart';
import 'return.dart';

class InvoicesScreen extends StatefulWidget {
  const InvoicesScreen({super.key, required this.app});
  final AppState app;
  @override
  State<InvoicesScreen> createState() => _InvoicesScreenState();
}

class _InvoicesScreenState extends State<InvoicesScreen> {
  AppState get a => widget.app;
  DateTime day = DateTime.now().toUtc().add(const Duration(hours: 3 - 4)); // Kuwait business day starts 04:00
  List<J> rows = [];
  bool loading = false;
  bool plans = false;   // the instalments list instead of the day's invoices
  String? error;
  final search = TextEditingController();

  String get iso => '${day.year}-${day.month.toString().padLeft(2, '0')}-${day.day.toString().padLeft(2, '0')}';

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    if (a.branch == null) return;
    final q = search.text.trim(); // a search looks at every day, not only the chosen one
    setState(() { loading = true; error = null; });
    try {
      final r = asList(await a.api.get('/pos/invoices?branch_id=${a.branch!['id']}&${q.isEmpty ? 'date=$iso' : 'q=${Uri.encodeQueryComponent(q)}'}'));
      if (!mounted || q != search.text.trim()) return; // an older search answered late
      setState(() => rows = r);
    } catch (e) {
      if (mounted) setState(() => error = errText(e));
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  @override
  void dispose() {
    search.dispose();
    super.dispose();
  }

  Future<void> _return(J row) async {
    if (!a.can('pos.return')) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(tr('returnNoPerm'))));
      return;
    }
    try {
      final inv = asJ(await a.api.get('/pos/invoices/${row['id']}'));
      if (!mounted) return;
      if (await showReturn(context, a, inv) != null) _load();
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(errText(e))));
    }
  }

  Future<void> _open(J row) async {
    try {
      final inv = asJ(await a.api.get('/pos/invoices/${row['id']}'));
      if (!mounted) return;
      final lines = invoiceRows(a, inv);
      showDialog<void>(context: context, builder: (d) => AlertDialog(
        title: Text('${inv['number']}'),
        content: SizedBox(width: 400, child: SingleChildScrollView(child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          for (final r in lines)
            if (r.kind == 'hr') const Divider()
            else if (r.kind == 'r') Padding(padding: const EdgeInsets.symmetric(vertical: 2), child: Row(children: [
              Expanded(child: Text(r.left, style: TextStyle(fontWeight: r.bold ? FontWeight.w800 : FontWeight.w400))),
              Text(r.right, textDirection: TextDirection.ltr, style: TextStyle(fontWeight: r.bold ? FontWeight.w800 : FontWeight.w500)),
            ]))
            else Text(r.text, textAlign: TextAlign.center, style: TextStyle(fontWeight: r.bold ? FontWeight.w800 : FontWeight.w400, fontSize: r.small ? 12 : 14)),
        ]))),
        actions: [
          if (owesOrPlan(inv)) FilledButton.tonalIcon(onPressed: () async {
            Navigator.pop(d);
            await showPlan(context, a, inv);
            _load();
          }, icon: const Icon(Icons.calendar_month), label: Text('${tr('collect')} / ${tr('installments')}')),
          if (a.can('pos.return')) OutlinedButton.icon(
            style: OutlinedButton.styleFrom(foregroundColor: Colors.red.shade700),
            onPressed: () async {
              Navigator.pop(d);
              final done = await showReturn(context, a, inv);
              if (done != null) _load();
            }, icon: const Icon(Icons.undo), label: Text(tr('returnBtn'))),
          OutlinedButton.icon(onPressed: () => sendWhatsApp(context, a, inv), icon: const Icon(Icons.chat), label: Text(tr('whatsapp'))),
          OutlinedButton.icon(onPressed: () async {
            try {
              final s = await PrinterSettings.load();
              if (s.link == Link.none) throw PrinterError(tr('noPrinter'));
              await printRows(s, lines);
            } catch (e) {
              if (d.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('${tr('printFailed')}: $e')));
            }
          }, icon: const Icon(Icons.print), label: Text(tr('print'))),
          FilledButton(onPressed: () => Navigator.pop(d), child: Text(tr('done'))),
        ],
      ));
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(errText(e))));
    }
  }

  bool owesOrPlan(J inv) => '${asJ(inv['state'] ?? {})['balance']}' != '0.000' && !'${asJ(inv['state'] ?? {})['balance']}'.startsWith('-');

  @override
  Widget build(BuildContext context) {
    final toggle = SegmentedButton<bool>(
      segments: [ButtonSegment(value: false, label: Text(tr('invoices'))), ButtonSegment(value: true, label: Text(tr('installments')))],
      selected: {plans},
      onSelectionChanged: (v) => setState(() => plans = v.first),
    );
    if (plans) return Column(children: [Padding(padding: const EdgeInsets.fromLTRB(16, 16, 16, 4), child: Row(children: [toggle])), Expanded(child: InstallmentsList(app: a))]);
    final sum = rows.fold<double>(0, (s, r) => s + (double.tryParse('${r['total']}') ?? 0));
    return Column(children: [
      Padding(
        padding: const EdgeInsets.all(16),
        child: Row(children: [
          toggle,
          const SizedBox(width: 12),
          Expanded(child: TextField(controller: search, textInputAction: TextInputAction.search, onSubmitted: (_) => _load(),
              decoration: InputDecoration(border: const OutlineInputBorder(), isDense: true, hintText: tr('searchInvoice'),
                  prefixIcon: IconButton(icon: const Icon(Icons.search), onPressed: _load),
                  suffixIcon: IconButton(icon: const Icon(Icons.close), onPressed: () { search.clear(); _load(); })))),
          const SizedBox(width: 12),
          OutlinedButton.icon(
            icon: const Icon(Icons.calendar_month),
            label: Text(iso, textDirection: TextDirection.ltr),
            onPressed: () async {
              final d = await showDatePicker(context: context, initialDate: day, firstDate: DateTime(2024), lastDate: DateTime.now().add(const Duration(days: 1)));
              if (d != null) { day = d; search.clear(); _load(); }
            },
          ),
          IconButton(onPressed: _load, icon: const Icon(Icons.refresh)),
        ]),
      ),
      if (error != null) Text(error!, style: const TextStyle(color: Colors.red)),
      Expanded(
        child: loading
            ? const Center(child: CircularProgressIndicator())
            : rows.isEmpty
                ? Center(child: Text(tr('empty')))
                : ListView.separated(
                    padding: const EdgeInsets.symmetric(horizontal: 16),
                    itemCount: rows.length,
                    separatorBuilder: (_, __) => const SizedBox(height: 6),
                    itemBuilder: (_, i) {
                      final r = rows[i];
                      final paid = asJ(r['state'] ?? {})['balance'] == '0.000';
                      return Card(child: ListTile(
                        onTap: () => _open(r),
                        title: Text('${r['number']} · ${'${r['beneficiary_name'] ?? ''}'.isNotEmpty ? r['beneficiary_name'] : (r['customer_name'] ?? '—')}'),
                        subtitle: Text(when(r['issued_at'] as String?)),
                        trailing: Row(mainAxisSize: MainAxisSize.min, children: [
                          Text(kwd(r['total']), textDirection: TextDirection.ltr, style: const TextStyle(fontWeight: FontWeight.w800)),
                          const SizedBox(width: 10),
                          Chip(label: Text(paid ? tr('paid') : tr('unpaid')), backgroundColor: paid ? const Color(0xFFDDF6E8) : const Color(0xFFFFF2D6)),
                          const SizedBox(width: 10),
                          OutlinedButton.icon(style: OutlinedButton.styleFrom(foregroundColor: Colors.red.shade700),
                              onPressed: () => _return(r), icon: const Icon(Icons.undo), label: Text(tr('returnBtn'))),
                        ]),
                      ));
                    },
                  ),
      ),
      Padding(padding: const EdgeInsets.all(12), child: Text('${rows.length} · ${kwd(sum.toStringAsFixed(3))}', style: const TextStyle(fontWeight: FontWeight.w700))),
    ]);
  }
}
