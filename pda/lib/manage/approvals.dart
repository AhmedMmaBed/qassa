// What waits for this person's decision. Each decision goes to the server at once and is never kept for later: what was approved
// must be what is there now.
import 'package:flutter/material.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/l10n.dart';
import '../ui/kit.dart';
import 'day.dart' show amount;

class ApprovalsScreen extends StatelessWidget {
  const ApprovalsScreen({super.key, required this.app});
  final App app;
  @override
  Widget build(BuildContext context) => Loaded<List<J>>(
      load: () async => asList(await app.api.get('/manage/approvals')),
      builder: (context, rows, reload) => RefreshIndicator(
          onRefresh: reload,
          child: ListView(padding: const EdgeInsets.all(12), physics: const AlwaysScrollableScrollPhysics(), children: [
            if (rows.isEmpty) Empty(tr('nothingWaits')),
            for (final r in rows)
              Card(
                  child: ListTile(
                      title: Row(children: [Pill(tr('ap_${r['kind']}'), color: green), const SizedBox(width: 8), Ltr('${r['number']}', style: const TextStyle(fontWeight: FontWeight.w800))]),
                      subtitle: Text([
                        [nameOf(r, 'branch_name'), if (r['party'] != null) r['party'], if (r['to'] != null) '${tr('to')} ${nameOf(asJ(r['to']), 'branch_name')}'].join(' · '),
                        [r['by'], when(r['at']), if (r['lines'] != null) tr('itemsN', {'n': r['lines']})].where((x) => '$x'.isNotEmpty).join(' · '),
                      ].join('\n')),
                      isThreeLine: true,
                      trailing: r['total'] == null ? const Icon(Icons.chevron_right) : Ltr(amount(r['total']), style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15)),
                      onTap: () async {
                        await go(context, DecisionScreen(app: app, item: r));
                        reload();
                      })),
          ])));
}

class DecisionScreen extends StatelessWidget {
  const DecisionScreen({super.key, required this.app, required this.item});
  final App app;
  final J item;
  String get kind => '${item['kind']}';
  int get id => item['id'] as int;

  Future<J> _load() async => switch (kind) {
        'request' => asList(asJ(await app.api.get('/purchasing/requests?status=requested&page_size=100'))['results']).firstWhere((r) => r['id'] == id, orElse: () => item),
        'order' => asJ(await app.api.get('/purchasing/orders/$id')),
        'transfer' => asJ(await app.api.get('/stock/transfers/$id')),
        'count' => asJ(await app.api.get('/stock/counts/$id?show=differences&page_size=100')),
        _ => item,
      };

  Future<void> _do(BuildContext c, String path, [J body = const {}]) async {
    await app.api.post(path, body);
    if (!c.mounted) return;
    toast(c, tr('saved'));
    Navigator.pop(c);
  }

  Future<void> _yes(BuildContext c, String path, {String? text}) async {
    if (await ask(c, text ?? tr('approveAsk', {'n': '\u2066${item['number']}\u2069'}), yes: tr('approve')) && c.mounted) await _do(c, path);
  }

  Future<void> _no(BuildContext c, String path, String label, {bool must = true}) async {
    final why = await askText(c, '$label · ${item['number']}', yes: label, must: must);
    if (why != null && c.mounted) await _do(c, path, {'reason': why});
  }

  List<Widget> _buttons(BuildContext c) => switch (kind) {
        'request' => [
            Act(label: tr('approve'), icon: Icons.check, run: () => _yes(c, '/purchasing/requests/$id/approve')),
            Act(label: tr('reject'), outlined: true, danger: true, run: () => _no(c, '/purchasing/requests/$id/reject', tr('reject'))),
          ],
        'order' => [
            Act(label: tr('approve'), icon: Icons.check, run: () => _yes(c, '/purchasing/orders/$id/approve')),
            Act(label: tr('sendBack'), outlined: true, run: () => _no(c, '/purchasing/orders/$id/send-back', tr('sendBack'))),
          ],
        'transfer' => [
            Act(label: tr('approve'), icon: Icons.check, run: () => _yes(c, '/stock/transfers/$id/approve')),
            Act(label: tr('reject'), outlined: true, danger: true, run: () => _no(c, '/stock/transfers/$id/cancel', tr('reject'))),
          ],
        'count' => [
            Act(label: tr('approve'), icon: Icons.check, run: () => _yes(c, '/stock/counts/$id/approve', text: tr('approveCountAsk'))),
            Act(label: tr('recount'), outlined: true, run: () => _no(c, '/stock/counts/$id/recount', tr('recount'), must: false)),
          ],
        _ => [Act(label: tr('approve'), icon: Icons.check, run: () => _yes(c, '/pos/sessions/$id/approve'))],
      };

  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text('${tr('ap_$kind')} ${item['number']}')),
      bottomNavigationBar: SafeArea(child: Padding(padding: const EdgeInsets.all(12), child: Row(children: [for (final (i, b) in _buttons(context).indexed) ...[if (i > 0) const SizedBox(width: 8), Expanded(child: b)]]))),
      body: Loaded<J>(
          load: _load,
          builder: (_, d, _) {
            final lines = asList(kind == 'count' ? asJ(d['items'])['results'] : d['lines'] is List ? d['lines'] : []);
            final money = kind == 'order' && d['total'] != null;
            return ListView(padding: const EdgeInsets.all(12), children: [
              Text(nameOf(item, 'branch_name'), style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 17)),
              if (item['party'] != null) Text('${tr('supplier')}: ${item['party']}'),
              if (item['to'] != null) Text('${tr('to')}: ${nameOf(asJ(item['to']), 'branch_name')} · ${app.place(asJ(item['to']))}'),
              Text('${item['by']} · ${when(item['at'])}', style: const TextStyle(color: muted)),
              if ('${item['note'] ?? ''}'.isNotEmpty) Text('${item['note']}'),
              if (kind == 'count') Text(tr('countedOf', {'a': d['counted'], 'b': d['lines']})),
              if (item['own'] == true) Padding(padding: const EdgeInsets.only(top: 6), child: Text(tr('ownDoc'), style: const TextStyle(color: amber, fontWeight: FontWeight.w700))),
              if (item['total'] != null) Padding(padding: const EdgeInsets.symmetric(vertical: 10), child: Ltr(amount(item['total']), style: const TextStyle(fontSize: 30, fontWeight: FontWeight.w800))),
              const SizedBox(height: 8),
              for (final l in lines)
                Card(
                    child: ListTile(
                        dense: true,
                        title: Text(nameOf(l)),
                        subtitle: Text(kind == 'count'
                            ? '${tr('expectedQ', {'n': l['expected'] ?? '—'})} · ${tr('countedQ', {'n': l['counted'] ?? '—'})}'
                            : money ? '\u2066${l['qty']} ${l['unit_name'] ?? ''} × ${amount(l['unit_cost'])}\u2069' : '\u2066${l['sku']}\u2069'),
                        trailing: Ltr(kind == 'count' ? '${l['difference']}' : money ? amount(l['net']) : '${l['qty']}', style: TextStyle(fontSize: 17, fontWeight: FontWeight.w800, color: kind == 'count' ? ('${l['difference']}'.startsWith('-') ? red : amber) : null)))),
            ]);
          }));
}
