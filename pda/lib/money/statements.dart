// The books to read: income statement, balance sheet, trial balance, cash flow, and one account's movements. Every figure is the
// server's, from posted entries; the app adds nothing up. Entries, closing and the chart stay on the web.
import 'package:flutter/material.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/l10n.dart';
import '../core/qty.dart';
import '../manage/common.dart';
import '../manage/day.dart' show amount;
import '../manage/reports.dart' show PeriodPick;
import '../ui/kit.dart';
import 'entry.dart';

class StatementsScreen extends StatefulWidget {
  const StatementsScreen({super.key, required this.app});
  final App app;
  @override
  State<StatementsScreen> createState() => _StatementsScreenState();
}

class _StatementsScreenState extends State<StatementsScreen> {
  String kind = 'pl', q = '';
  late DateTime to = calendarToday(), from = DateTime(to.year, to.month);
  App get a => widget.app;
  late int? branch = allBranches(a) ? null : a.branchId;
  String get _where => 'legal_entity_id=${entityOf(a, branch)}${branch == null ? '' : '&branch_id=$branch'}';
  String get _path => switch (kind) {
        'pl' => '/accounting/income-statement?$_where&from=${iso(from)}&to=${iso(to)}',
        'bs' => '/accounting/balance-sheet?legal_entity_id=${entityOf(a, branch)}&as_of=${iso(to)}',
        'tb' => '/accounting/trial-balance?$_where&from=${iso(from)}&to=${iso(to)}',
        _ => '/accounting/cash-flow?$_where&from=${iso(from)}&to=${iso(to)}',
      };

  void _account(J r) {
    if (a.has('retail_accounting')) go(context, AccountMoves(app: a, account: r, from: kind == 'bs' ? DateTime(to.year) : from, to: to, where: kind == 'bs' ? 'legal_entity_id=${entityOf(a, branch)}' : _where));
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              // each row slides sideways: the figures keep the screen
              SingleChildScrollView(scrollDirection: Axis.horizontal, child: Wrap(spacing: 8, children: [for (final k in ['pl', if (allBranches(a)) 'bs', 'tb', if (a.has('retail_accounting')) 'cf']) ChoiceChip(label: Text(tr('st_$k')), selected: kind == k, onSelected: (_) => setState(() => kind = k))])),
              if (kind == 'bs')
                DayBar(to, (d) => setState(() { to = d; if (from.isAfter(to)) from = DateTime(to.year, to.month); }), last: calendarToday())
              else
                SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    child: Row(children: [
                      BranchPick(a, branch, (b) => setState(() => branch = b ?? (allBranches(a) ? null : a.branchId))),
                      if (a.branches.length > 1) const SizedBox(width: 8),
                      PeriodPick(from, to, (x, y) => setState(() { from = x; to = y; })),
                    ])),
            ])),
        Expanded(
            child: Loaded<J>(
                key: ValueKey(_path),
                load: () async => asJ(await a.api.get(_path)),
                builder: (context, d, reload) => RefreshIndicator(
                    onRefresh: reload,
                    child: ListView(padding: const EdgeInsets.all(12), physics: const AlwaysScrollableScrollPhysics(), children: [
                      ...switch (kind) { 'pl' => _income(d), 'bs' => _sheet(d), 'tb' => _trial(d), _ => _flow(d) },
                      Padding(padding: const EdgeInsets.symmetric(vertical: 12), child: Text(tr('booksDraft'), style: TextStyle(color: muted, fontSize: 12))),
                    ])))),
      ]);

  Widget _part(String title, List<J> rows, String total, dynamic sum) => _Part(title: title, rows: rows, total: total, sum: sum, onTap: a.has('retail_accounting') ? _account : null);
  Widget _balanced(bool yes) => Card(child: ListTile(leading: Icon(yes ? Icons.check_circle_outline : Icons.error_outline, color: yes ? good : red), title: Text(tr(yes ? 'balancedYes' : 'balancedNo'))));

  List<Widget> _income(J d) => [
        Figures([for (final k in ['total_revenue', 'gross_profit', 'total_expenses', 'net_profit']) (tr('x_$k'), amount(d[k]))]),
        _part(tr('x_revenue'), asList(d['revenue']), tr('x_total_revenue'), d['total_revenue']),
        _part(tr('expenses'), asList(d['expenses']), tr('x_total_expenses'), d['total_expenses']),
      ];
  List<Widget> _sheet(J d) => [
        _balanced(d['balanced'] == true),
        _part(tr('x_assets'), asList(d['assets']), tr('x_total_assets'), d['total_assets']),
        _part(tr('x_liabilities'), asList(d['liabilities']), tr('x_total_liabilities'), d['total_liabilities']),
        _part(tr('x_equity'), [...asList(d['equity']), {'name_ar': tr('x_unclosed'), 'name_en': tr('x_unclosed'), 'amount': d['unclosed_profit']}], tr('x_total_equity'), d['total_equity']),
      ];
  List<Widget> _trial(J d) => [
        _balanced(d['balanced'] == true),
        Figures([(tr('debit'), amount(d['total_debit'])), (tr('credit'), amount(d['total_credit']))]),
        const SizedBox(height: 8),
        SearchBox(hint: tr('findAccount'), onChanged: (v) => setState(() => q = v.toLowerCase())),
        for (final r in asList(d['rows']))
          if (q.isEmpty || '${r['code']} ${r['name_ar']} ${r['name_en']}'.toLowerCase().contains(q))
            Card(
                clipBehavior: Clip.antiAlias,
                child: ExpansionTile(
                    shape: const Border(), title: Text(nameOf(r)), subtitle: Ltr('${r['code']}', style: TextStyle(color: muted)), trailing: Ltr(amount(r['closing']), style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w800)),
                    childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
                    children: [
                      for (final (k, v) in [('opening', 'opening'), ('debit', 'debit'), ('credit', 'credit'), ('closing', 'closing')])
                        Padding(padding: const EdgeInsets.symmetric(vertical: 3), child: Row(children: [Expanded(child: Text(tr(k), style: TextStyle(color: muted))), Ltr(amount(r[v]))])),
                      if (a.has('retail_accounting')) Align(alignment: AlignmentDirectional.centerStart, child: TextButton(onPressed: () => _account(r), child: Text(tr('movements')))),
                    ])),
      ];
  List<Widget> _flow(J d) => [
        if (d['balanced'] != true) Card(child: ListTile(leading: Icon(Icons.error_outline, color: red), title: Text(tr('flowOff')))),
        Figures([(tr('opening'), amount(d['opening'])), (tr('netMove'), amount(d['net'])), (tr('closing'), amount(d['closing']))], note: tr('flowHelp')),
        for (final s in ['operating', 'investing', 'financing'])
          for (final g in asList(d['groups']).where((g) => g['section'] == s)) _part('${tr('sec_$s')} · ${tr('fl_${g['key']}')}', asList(g['accounts']), tr('total'), g['amount']),
      ];
}

class _Part extends StatelessWidget {
  const _Part({required this.title, required this.rows, required this.total, required this.sum, this.onTap});
  final String title, total;
  final List<J> rows;
  final dynamic sum;
  final void Function(J)? onTap;
  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Title2(title),
        Card(
            clipBehavior: Clip.antiAlias,
            child: Column(children: [
              for (final r in rows)
                InkWell(
                    onTap: onTap == null || r['account_id'] == null ? null : () => onTap!(r),
                    child: Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                        child: Row(children: [Expanded(child: Text(nameOf(r))), const SizedBox(width: 12), Ltr(amount(r['amount']), style: TextStyle(color: (milli('${r['amount']}') ?? 0) < 0 ? red : null))]))),
              Container(
                  color: tones.line.withValues(alpha: .4), padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                  child: Row(children: [Expanded(child: Text(total, style: const TextStyle(fontWeight: FontWeight.w800))), const SizedBox(width: 12), Ltr(amount(sum), style: const TextStyle(fontWeight: FontWeight.w800))])),
            ])),
      ]);
}

/// The movements of one account, with the balance after each.
class AccountMoves extends StatefulWidget {
  const AccountMoves({super.key, required this.app, required this.account, required this.from, required this.to, required this.where});
  final App app;
  final J account;
  final DateTime from, to;
  final String where;
  @override
  State<AccountMoves> createState() => _AccountMovesState();
}

class _AccountMovesState extends State<AccountMoves> {
  J? sums;

  Future<J> _get(int page) async {
    final w = widget, d = asJ(await w.app.api.get('/accounting/account-ledger?${w.where}&account_id=${w.account['account_id']}&from=${iso(w.from)}&to=${iso(w.to)}&page=$page'));
    if (page == 1 && mounted) setState(() => sums = d);
    return d;
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(nameOf(widget.account))),
      body: Paged(
          load: _get,
          header: sums == null ? null : Figures([(tr('opening'), amount(sums!['opening'])), (tr('closing'), amount(sums!['closing']))], title: '\u2066${iso(widget.from)} – ${iso(widget.to)}\u2069'),
          row: (_, r, _) => Card(
              child: ListTile(
                  title: Text('${'${r['description']}'.isEmpty ? r['memo'] : r['description']}'), subtitle: Text(['\u2066${r['date']}\u2069', '\u2066${r['number'] ?? ''}\u2069', nameOf(r, 'branch')].where((x) => x.replaceAll(RegExp('[\u2066\u2069]'), '').isNotEmpty).join(' · ')),
                  trailing: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.end, children: [
                    Text((milli('${r['debit']}') ?? 1) != 0 ? '${tr('debit')} \u2066${amount(r['debit'])}\u2069' : '${tr('credit')} \u2066${amount(r['credit'])}\u2069', style: const TextStyle(fontWeight: FontWeight.w700)),
                    Ltr(amount(r['balance']), style: TextStyle(color: muted, fontSize: 12)),
                  ])))));
}
