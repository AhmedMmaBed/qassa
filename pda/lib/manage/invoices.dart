// Invoices to read: a day's, a customer's, those on credit. Nothing here sells, collects or returns; that is the till's work.
import 'package:flutter/material.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/l10n.dart';
import '../core/qty.dart';
import '../ui/kit.dart';
import 'common.dart';
import 'day.dart' show amount;

bool _some(dynamic v) => (milli('${v ?? 0}') ?? 0) != 0;

class InvoicesScreen extends StatefulWidget {
  const InvoicesScreen({super.key, required this.app});
  final App app;
  @override
  State<InvoicesScreen> createState() => _InvoicesScreenState();
}

class _InvoicesScreenState extends State<InvoicesScreen> {
  DateTime day = shopToday();
  late int? branch = widget.app.branchId;
  String q = '';
  bool unpaid = false;
  String get _path => '/pos/invoices?${[
        if (branch != null) 'branch_id=$branch',
        if (q.isNotEmpty) 'q=${Uri.encodeQueryComponent(q)}' else if (unpaid) 'unpaid=true' else 'date=${iso(day)}',
      ].join('&')}';

  @override
  Widget build(BuildContext context) => Column(children: [
        Padding(padding: const EdgeInsets.fromLTRB(12, 12, 12, 0), child: SearchBox(hint: tr('findInvoice'), onChanged: (v) => setState(() => q = v))),
        Padding(
            padding: const EdgeInsets.symmetric(horizontal: 12),
            child: Align(
                alignment: AlignmentDirectional.centerStart,
                child: Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  if (q.isEmpty && !unpaid) DayBar(day, (d) => setState(() => day = d), last: shopToday()),
                  if (q.isEmpty) FilterChip(label: Text(tr('unpaid')), selected: unpaid, onSelected: (v) => setState(() => unpaid = v)),
                  BranchPick(widget.app, branch, (b) => setState(() => branch = b)),
                ]))),
        Expanded(
            child: Loaded<List<J>>(
                key: ValueKey(_path),
                load: () async => asList(await widget.app.api.get(_path)),
                builder: (context, rows, reload) => RefreshIndicator(
                    onRefresh: reload,
                    child: ListView.builder(
                        padding: const EdgeInsets.fromLTRB(12, 4, 12, 24), physics: const AlwaysScrollableScrollPhysics(), itemCount: rows.length + 1,
                        itemBuilder: (_, i) => i < rows.length ? InvoiceCard(widget.app, rows[i]) : rows.isEmpty ? const Empty() : rows.length < 200 ? const SizedBox.shrink() : Padding(padding: const EdgeInsets.all(12), child: Text(tr('first200'), style: TextStyle(color: muted))))))),
      ]);
}

class InvoiceCard extends StatelessWidget {
  const InvoiceCard(this.app, this.row, {super.key});
  final App app;
  final J row;
  @override
  Widget build(BuildContext context) {
    final state = asJ(row['state'] ?? {});
    return Card(
        child: ListTile(
            title: Ltr('${row['number']}', style: const TextStyle(fontWeight: FontWeight.w700)),
            subtitle: Wrap(spacing: 6, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
              Text([row['issued_at'] == null ? '\u2066${row['date'] ?? ''}\u2069' : when(row['issued_at']), '${row['customer_name'] ?? ''}'].where((x) => x.isNotEmpty).join(' · ')),
              if (_some(state['balance'])) Pill('${tr('balance')} \u2066${amount(state['balance'])}\u2069', color: amber),
              if (_some(state['credited'])) Pill('${tr('credited')} \u2066${amount(state['credited'])}\u2069', color: red),
            ]),
            trailing: Ltr(amount(row['total']), style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15)),
            onTap: () => go(context, InvoiceScreen(app: app, id: row['id'] as int, number: '${row['number']}'))));
  }
}

class InvoiceScreen extends StatelessWidget {
  const InvoiceScreen({super.key, required this.app, required this.id, required this.number});
  final App app;
  final int id;
  final String number;
  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(tr('invoice', {'n': '\u2066$number\u2069'}))),
      body: Loaded<J>(
          load: () async => asJ(await app.api.get('/pos/invoices/$id')),
          builder: (context, d, reload) {
            final state = asJ(d['state']), notes = asList(d['credit_notes']);
            return RefreshIndicator(
                onRefresh: reload,
                child: ListView(padding: const EdgeInsets.all(12), children: [
                  Card(
                      child: ListTile(
                          title: Text('${d['customer_name']}'.isEmpty ? when(d['issued_at']) : '${d['customer_name']}', style: const TextStyle(fontWeight: FontWeight.w700)),
                          subtitle: Text([
                            [if ('${d['customer_name']}'.isNotEmpty) when(d['issued_at']), nameOf(app.branches.where((b) => b['id'] == d['branch']).firstOrNull)].where((x) => x.isNotEmpty).join(' · '),
                            tr('issuedBy', {'n': d['issued_by_name']}),
                            if ('${d['offline_ref'] ?? ''}'.isNotEmpty) '${tr('offlineSale')} \u2066${d['offline_ref']}\u2069',
                            if ('${d['note'] ?? ''}'.isNotEmpty) '${d['note']}',
                          ].where((x) => x.isNotEmpty).join('\n')))),
                  Title2(tr('items')),
                  for (final l in asList(d['lines']))
                    Card(
                        child: ListTile(
                            dense: true,
                            title: Text(nameOf(l)),
                            subtitle: Text([
                              '\u2066${l['quantity']} × ${amount(l['unit_price'])}\u2069${'${l['unit_name'] ?? ''}'.isEmpty ? '' : ' ${l['unit_name']}'}',
                              nameOf(l, 'staff_name'),
                              if (_some(l['discount'])) '${tr('discount')} \u2066${amount(l['discount'])}\u2069',
                              if (_some(l['returned'])) '${tr('credited')} \u2066${amount(l['returned'])}\u2069',
                            ].where((x) => x.isNotEmpty).join(' · ')),
                            trailing: Ltr(amount(l['line_total']), style: const TextStyle(fontWeight: FontWeight.w700)))),
                  Figures([
                    (tr('subtotal'), amount(d['subtotal'])),
                    if (_some(d['discount_total'])) (tr('discount'), amount(d['discount_total'])),
                    if (_some(d['tax_total'])) (tr('tax'), amount(d['tax_total'])),
                    (tr('total'), amount(d['total'])),
                    if (_some(d['tip'])) (tr('tip'), amount(d['tip'])),
                    if (_some(state['credited'])) (tr('credited'), amount(state['credited'])),
                    (tr('paid'), amount(state['paid'])),
                    (tr('balance'), amount(state['balance'])),
                  ], title: tr('total')),
                  Figures([
                    for (final p in asList(d['payments'])) ('${p['direction'] == 'out' ? '${tr('refund')} · ' : ''}${method(p)} · ${when(p['received_at'])}', '${p['direction'] == 'out' ? '-' : ''}${amount(p['amount'])}'),
                  ], title: tr('payments')),
                  if (notes.isNotEmpty) Figures([for (final c in notes) ('\u2066${c['number']}\u2069 · ${when(c['issued_at'])}${'${c['reason'] ?? ''}'.isEmpty ? '' : '\n${c['reason']}'}', amount(c['total']))], title: tr('returns')),
                  const SizedBox(height: 24),
                ]));
          }));
}
