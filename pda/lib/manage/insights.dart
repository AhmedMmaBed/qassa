// What the server found in the shop's own records, and what kind of thing each finding is. Nothing is worked out here, and nothing is
// done by itself: a suggested order becomes a purchase request that someone else approves.
import 'package:flutter/material.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/l10n.dart';
import '../core/qty.dart';
import '../money/entry.dart';
import '../ui/kit.dart';
import 'common.dart';
import 'reports.dart';

/// The figure each finding is about; for one not named here the card picks as it does in a report.
const _main = {'reorder': 'suggested', 'expiry': 'risk', 'cost_up': 'change', 'margin': 'margin', 'drawer': 'lost', 'returns': 'rate', 'discounts': 'rate', 'missing': 'short', 'trend': 'change', 'products': 'change', 'branches': 'net', 'staff': 'net', 'season': 'sold', 'together': 'times', 'slow': 'value'};

class InsightsScreen extends StatefulWidget {
  const InsightsScreen({super.key, required this.app, this.only, this.branch});
  final App app;

  /// One finding, for the branch a notification was about.
  final String? only;
  final int? branch;
  @override
  State<InsightsScreen> createState() => _InsightsScreenState();
}

class _InsightsScreenState extends State<InsightsScreen> {
  late int? branch = widget.branch;
  String get _path => '/insights?${[if (branch != null) 'branch_id=$branch', if (widget.only != null) 'only=${widget.only}'].join('&')}';

  @override
  Widget build(BuildContext context) => Loaded<J>(
      key: ValueKey(_path),
      load: () async => asJ(await widget.app.api.get(_path)),
      builder: (context, d, reload) => RefreshIndicator(
          onRefresh: reload,
          child: ListView(padding: const EdgeInsets.all(12), physics: const AlwaysScrollableScrollPhysics(), children: [
            Align(alignment: AlignmentDirectional.centerStart, child: BranchPick(widget.app, branch, (b) => setState(() => branch = b))),
            Text('${tr('insHelp')} ${tr('asOf', {'t': '\u2066${when(d['as_of'])}\u2069'})}', style: TextStyle(color: muted, fontSize: 12)),
            const SizedBox(height: 8),
            if (asList(d['items']).isEmpty) Empty(tr('insNone')),
            for (final x in asList(d['items'])) _Finding(app: widget.app, x: x, branch: branch ?? (widget.app.branches.length == 1 ? widget.app.branchId : null), open: widget.only != null, reload: reload),
            const SizedBox(height: 24),
          ])));
}

class _Finding extends StatelessWidget {
  const _Finding({required this.app, required this.x, required this.branch, required this.open, required this.reload});
  final App app;
  final J x;
  final int? branch;
  final bool open;
  final Future<void> Function() reload;

  @override
  Widget build(BuildContext context) {
    final cols = asList(x['columns']), rows = asList(x['rows']), level = '${x['level']}', nature = 'nat_${x['nature']}';
    return Card(
        clipBehavior: Clip.antiAlias,
        child: ExpansionTile(
            shape: const Border(), initiallyExpanded: open, childrenPadding: const EdgeInsets.fromLTRB(12, 0, 12, 12), expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
            title: Text(titleOf(x), style: const TextStyle(fontWeight: FontWeight.w800)),
            subtitle: Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Wrap(spacing: 6, runSpacing: 4, children: [
                  Pill(tr('lev_$level'), color: level == 'urgent' ? red : level == 'look' ? amber : null),
                  if (known(nature)) Pill(tr(nature)),
                  Pill(tr('insN', {'n': x['count']})),
                ])),
            children: [
              Text([titleOf(x, 'why_'), if (known('${nature}_why')) tr('${nature}_why')].join('\n'), style: TextStyle(color: muted, fontSize: 13)),
              const SizedBox(height: 6),
              for (final r in rows.take(5)) RowCard(cols, r, main: _main[x['code']] ?? ''),
              if (rows.length > 5) OutlinedButton(onPressed: () => go(context, _AllRows(x: x)), child: Text(tr('showAll', {'n': rows.length}))),
              if (x['code'] == 'reorder' && branch == null && app.has('purchase_orders') && app.can('inventory.order')) Padding(padding: const EdgeInsets.only(top: 8), child: Text(tr('pickBranch'), style: TextStyle(color: muted, fontSize: 13))),
              if (x['code'] == 'reorder' && branch != null && app.has('purchase_orders') && app.can('inventory.order'))
                Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Act(label: tr('makeRequest'), icon: Icons.add_shopping_cart, run: () async {
                      if (await go<dynamic>(context, SuggestedRequest(app: app, branch: branch!, rows: rows)) != null) await reload();
                    })),
              if ('${x['report']}'.isNotEmpty && app.offers('reports'))
                TextButton(
                    onPressed: () async {
                      try {
                        final r = asList(await app.api.get('/reports/retail')).where((r) => r['code'] == x['report']).firstOrNull;
                        if (context.mounted && r != null) await go(context, ShopReport(app: app, report: r));
                      } catch (e) {
                        if (context.mounted) toast(context, errText(e), bad: true);
                      }
                    },
                    child: Text(tr('fullReport'))),
            ]));
  }
}

class _AllRows extends StatelessWidget {
  const _AllRows({required this.x});
  final J x;
  @override
  Widget build(BuildContext context) {
    final cols = asList(x['columns']), rows = asList(x['rows']), all = x['count'] as int;
    return Scaffold(
        appBar: AppBar(title: Text(titleOf(x))),
        body: ListView.builder(
            padding: const EdgeInsets.all(12), itemCount: rows.length + 1,
            itemBuilder: (_, i) => i < rows.length ? RowCard(cols, rows[i], main: _main[x['code']] ?? '') : all > rows.length ? Empty(tr('firstOf', {'n': rows.length, 'all': all})) : const SizedBox(height: 24)));
  }
}

/// The suggested quantities, changed or left out by the person, sent as one purchase request.
class SuggestedRequest extends StatefulWidget {
  const SuggestedRequest({super.key, required this.app, required this.branch, required this.rows});
  final App app;
  final int branch;
  final List<J> rows;
  @override
  State<SuggestedRequest> createState() => _SuggestedRequestState();
}

class _SuggestedRequestState extends State<SuggestedRequest> {
  late final qty = {for (final r in widget.rows) r['_key'] as int: TextEditingController(text: '${r['suggested']}')};
  @override
  void dispose() {
    for (final t in qty.values) { t.dispose(); }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => MoneyForm(
      app: widget.app, title: tr('makeRequest'), path: '/purchasing/requests', button: tr('sendRequest'),
      help: '${nameOf(widget.app.branches.where((b) => b['id'] == widget.branch).firstOrNull)}\n${tr('requestHelp')}',
      body: () {
        if (qty.values.any((t) => t.text.trim().isNotEmpty && (milli(t.text) ?? -1) < 0)) return null; // one that cannot be read is not left out silently
        final lines = [for (final e in qty.entries) if ((milli(e.value.text) ?? 0) > 0) {'product_id': e.key, 'qty': qtyText(milli(e.value.text)!)}];
        return lines.isEmpty ? null : {'branch_id': widget.branch, 'needed_on': null, 'note': tr('fromSuggestions'), 'lines': lines};
      },
      fields: (context, set) => [
            for (final r in widget.rows)
              Row(children: [
                Expanded(
                    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(showCell(const {'type': 'name'}, r['name']), style: const TextStyle(fontWeight: FontWeight.w700)),
                  Text(['${r['supplier'] ?? ''}', if ('${r['pack'] ?? ''}'.isNotEmpty) '\u2066${r['pack']}\u2069'].where((s) => s.isNotEmpty).join(' · '), style: TextStyle(color: muted, fontSize: 12)),
                ])),
                const SizedBox(width: 12),
                SizedBox(
                    width: 110,
                    child: TextField(
                        controller: qty[r['_key']], textAlign: TextAlign.center, textDirection: TextDirection.ltr, keyboardType: const TextInputType.numberWithOptions(decimal: true),
                        decoration: InputDecoration(labelText: tr('qty')), onChanged: (_) => set(() {}))),
              ]),
          ]);
}
