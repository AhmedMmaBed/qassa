// The manager's day on one screen: sales, branches, shifts, what needs attention, who owes whom. Only with a connection: old figures
// shown as today's would be worse than none.
import 'package:flutter/material.dart';
import 'package:kuw1_ui/kuw1_ui.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/l10n.dart';
import '../core/qty.dart';
import '../ui/kit.dart';

/// "1234567.500" → 1,234,567.500; the amount itself is never recalculated here.
String amount(dynamic v) {
  final s = '${v ?? '0.000'}'.replaceFirstMapped(RegExp(r'(\.\d{3}\d*?)0+$'), (m) => m[1]!), neg = s.startsWith('-'), p = (neg ? s.substring(1) : s).split('.');
  final whole = p[0].replaceAllMapped(RegExp(r'\B(?=(\d{3})+$)'), (_) => ',');
  return '${neg ? '-' : ''}$whole${p.length > 1 ? '.${p[1]}' : ''}';
}

/// +12% / -5%; null when there was nothing to compare with.
int? percent(dynamic now, dynamic then) {
  final a = milli('$now') ?? 0, b = milli('$then') ?? 0;
  return b <= 0 ? null : ((a - b) * 100 / b).round();
}

class DayScreen extends StatefulWidget {
  const DayScreen({super.key, required this.app, required this.approvals, this.start});
  final App app;
  final DateTime? start; // opened from a notification about that day
  final VoidCallback approvals;
  @override
  State<DayScreen> createState() => _DayScreenState();
}

class _DayScreenState extends State<DayScreen> {
  late DateTime? day = widget.start; // null: today, as the server counts it
  int days = 1;
  int? branch;
  String get _q => [if (day != null) 'date=${day!.toIso8601String().substring(0, 10)}', if (days > 1) 'days=$days', if (branch != null) 'branch_id=$branch'].join('&');

  Future<J> _load() async {
    final a = widget.app;
    final d = asJ(await a.api.get('/manage/summary?$_q'));
    if (a.approver) {
      try {
        d['approvals'] = ((await a.api.get('/manage/approvals')) as List).length;
      } on ApiError catch (_) {}
    }
    return d;
  }

  @override
  Widget build(BuildContext context) => Loaded<J>(
      key: ValueKey(_q),
      load: _load,
      builder: (context, d, reload) => RefreshIndicator(
          onRefresh: reload,
          child: ListView(padding: const EdgeInsets.all(12), physics: const AlwaysScrollableScrollPhysics(), children: [
            Wrap(spacing: 8, runSpacing: 4, children: [
              ActionChip(
                  avatar: const Icon(Icons.calendar_today, size: 16), label: Text(days > 1 ? '\u2066${d['from']} – ${d['date']}\u2069' : day == null ? '${tr('today')} · \u2066${d['date']}\u2069' : '\u2066${d['date']}\u2069'),
                  onPressed: () async {
                    final now = DateTime.now();
                    final v = await showDatePicker(context: context, initialDate: day ?? now, firstDate: DateTime(2020), lastDate: now);
                    if (v != null) setState(() { day = DateUtils.isSameDay(v, now) ? null : v; days = 1; });
                  }),
              if (day != null || days > 1) ActionChip(label: Text(tr('today')), onPressed: () => setState(() { day = null; days = 1; })),
              if (d['days'] != null) for (final n in const [7, 30]) if (days != n) ActionChip(label: Text(tr('days$n')), onPressed: () => setState(() { day = null; days = n; })),
              if (widget.app.branches.length > 1)
                PopupMenuButton<int>(
                    onSelected: (v) => setState(() => branch = v == 0 ? null : v),
                    itemBuilder: (_) => [PopupMenuItem(value: 0, child: Text(tr('allBranches'))), for (final b in widget.app.branches) PopupMenuItem(value: b['id'] as int, child: Text(nameOf(b)))],
                    child: Chip(avatar: const Icon(Icons.store, size: 16), label: Text(branch == null ? tr('allBranches') : nameOf(widget.app.branches.firstWhere((b) => b['id'] == branch))))),
            ]),
            if (d['as_of'] != null) Padding(padding: const EdgeInsets.only(top: 4), child: Text(tr('updatedAt', {'d': when(d['as_of'])}), style: TextStyle(color: muted, fontSize: 12))),
            ..._body(context, d),
          ])));

  List<Widget> _body(BuildContext context, J d) {
    final s = asJ(d['sales']), cmp = asJ(d['compare']);
    final rows = asList(d['branches']), top = rows.fold<int>(1, (m, b) => (milli('${b['today']}') ?? 0) > m ? milli('${b['today']}')! : m);
    return [
      Card(
          color: Brand.night,
          child: Padding(
              padding: const EdgeInsets.all(18),
              child: DefaultTextStyle.merge(
                  style: const TextStyle(color: Colors.white),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text(tr('netSales')),
                    FittedBox(child: Ltr(amount(s['sales']), style: const TextStyle(fontSize: 38, fontWeight: FontWeight.w800, color: Brand.sky))),
                    _Versus(tr(days > 1 ? 'vsPeriod' : 'vsBefore'), cmp['today'], cmp['before']),
                    if (cmp.containsKey('week_ago')) _Versus(tr('vsWeek'), cmp['today'], cmp['week_ago']),
                    const SizedBox(height: 14),
                    Row(children: [for (final (k, v) in [('invoices', '${s['invoices']}'), ('average', amount(s['average'])), ('returns', amount(s['returns']))]) Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [Text(tr(k), style: const TextStyle(fontSize: 12, color: Color(0xFFB9C7C0))), Ltr(v, style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w700))]))]),
                  ])))),
      Title2(tr('alerts')),
      ..._alerts(d),
      if (rows.length > 1) ...[
        Title2(tr('branches')),
        Card(
            child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(children: [
                  for (final b in rows)
                    Padding(
                        padding: const EdgeInsets.symmetric(vertical: 6),
                        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                          Row(children: [Expanded(child: Text(nameOf(b))), Ltr(amount(b['today']), style: const TextStyle(fontWeight: FontWeight.w800)), const SizedBox(width: 8), SizedBox(width: 56, child: _Pct(percent(b['today'], b['before'])))]),
                          const SizedBox(height: 4),
                          LinearProgressIndicator(value: ((milli('${b['today']}') ?? 0) / top).clamp(0, 1).toDouble(), minHeight: 6, borderRadius: BorderRadius.circular(6), backgroundColor: tones.line),
                        ])),
                ]))),
      ],
      if (d['shifts'] != null) ...[
        Title2(tr('shifts')),
        ..._shifts(asList(d['shifts'])),
      ],
      _Table(tr('payments'), [for (final m in asList(d['methods'])) (known('m_${m['method']}') ? tr('m_${m['method']}') : nameOf(m), amount(m['total']))]),
      _Table(tr('topItems'), [for (final i in asList(d['items'])) (nameOf(i), amount(i['total'] ?? i['revenue'] ?? i['sales']))]),
      if (d['customers'] != null) _Table(tr('customers'), [(tr(days > 1 ? 'boughtPeriod' : 'boughtN'), '${d['customers']['bought']}'), (tr('newN'), '${d['customers']['new']}')]),
      if (d['suppliers_owed'] != null || d['customers_owe'] != null) ...[
        _Table(tr('debts'), [if (d['suppliers_owed'] != null) (tr('weOwe'), amount(d['suppliers_owed']['total'])), if (d['customers_owe'] != null) (tr('theyOwe'), amount(d['customers_owe']))]),
        if (d['suppliers_owed'] != null) Align(alignment: AlignmentDirectional.centerStart, child: TextButton(onPressed: () => go(context, SuppliersOwed(app: widget.app)), child: Text(tr('suppliersOwed')))),
      ],
      if (d['profit'] != null) _Table(tr(days > 1 ? 'profitPeriod' : 'profitDay'), [for (final (k, v) in [('revenue', 'revenue'), ('costs', 'costs'), ('netProfit', 'net')]) (tr(k), amount(d['profit'][v]))]),
      const SizedBox(height: 24),
    ];
  }

  List<Widget> _alerts(J d) {
    final stock = asJ(d['stock'] ?? {}), owed = asJ(d['suppliers_owed'] ?? {});
    int n(dynamic v) => (v as int?) ?? 0;
    final all = <(String, String, Color, VoidCallback?)>[
      if (n(d['approvals']) > 0) ('a_approvals', '${d['approvals']}', accent, widget.approvals),
      if (n(stock['expired']) > 0) ('a_expired', '${stock['expired']}', red, null),
      if (n(stock['out']) > 0) ('a_out', '${stock['out']}', red, null),
      if (n(stock['low']) > n(stock['out'])) ('a_low', '${n(stock['low']) - n(stock['out'])}', amber, null),
      if (n(stock['near']) > 0) ('a_near', '${stock['near']}', amber, null),
      if ((milli('${owed['overdue'] ?? 0}') ?? 0) > 0) ('a_overdue', '\u2066${amount(owed['overdue'])}\u2069', red, () => go(context, SuppliersOwed(app: widget.app))),
    ];
    if (all.isEmpty) return [Card(child: ListTile(leading: Icon(Icons.check_circle, color: good), title: Text(tr('allGood'))))];
    return [for (final (k, v, c, f) in all) Card(child: ListTile(dense: true, leading: Icon(f == null || c != accent ? Icons.warning_amber : Icons.rule, color: c), title: Text(tr(k, {'n': v})), trailing: f == null ? null : const Icon(Icons.chevron_right), onTap: f))];
  }
}

class _Versus extends StatelessWidget {
  const _Versus(this.label, this.now, this.then);
  final String label;
  final dynamic now, then;
  @override
  Widget build(BuildContext context) {
    final p = percent(now, then);
    return Text(p == null ? '$label: ${tr('noCompare')}' : '\u2066${p > 0 ? '▲' : p < 0 ? '▼' : '='} ${p.abs()}%\u2069 $label', style: const TextStyle(fontSize: 13, color: Color(0xFFD3E0F2)));
  }
}

class _Pct extends StatelessWidget {
  const _Pct(this.p);
  final int? p;
  @override
  Widget build(BuildContext context) => p == null ? const Text('—', textAlign: TextAlign.end) : Ltr('${p! > 0 ? '▲' : p! < 0 ? '▼' : '='} ${p!.abs()}%', style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: p! < 0 ? red : good));
}

class _Table extends StatelessWidget {
  const _Table(this.title, this.rows);
  final String title;
  final List<(String, String)> rows;
  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Title2(title),
        Card(child: rows.isEmpty ? const Empty() : Padding(padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8), child: Column(children: [for (final (a, b) in rows) Padding(padding: const EdgeInsets.symmetric(vertical: 5), child: Row(children: [Expanded(child: Text(a)), Ltr(b, style: const TextStyle(fontWeight: FontWeight.w700))]))]))),
      ]);
}

class SuppliersOwed extends StatelessWidget {
  const SuppliersOwed({super.key, required this.app});
  final App app;
  @override
  Widget build(BuildContext context) => Scaffold(appBar: AppBar(title: Text(tr('suppliersOwed'))), body: SuppliersOwedList(app: app));
}

class SuppliersOwedList extends StatelessWidget {
  const SuppliersOwedList({super.key, required this.app});
  final App app;
  @override
  Widget build(BuildContext context) => Loaded<J>(
          load: () async => asJ(await app.api.get('/inventory/payables')),
          builder: (_, d, reload) {
            final rows = asList(d['suppliers']);
            return RefreshIndicator(
                onRefresh: reload,
                child: ListView(padding: const EdgeInsets.all(12), children: [
                  Card(child: ListTile(title: Text(tr('total')), trailing: Ltr(amount(d['grand_total']), style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800)))),
                  if (rows.isEmpty) const Empty(),
                  for (final s in rows)
                    Card(
                        child: Builder(builder: (_) {
                      final late = asJ(s['buckets']).entries.where((e) => e.key != 'not_due').fold<int>(0, (n, e) => n + (milli('${e.value}') ?? 0));
                      return ListTile(
                          title: Text('${s['supplier']}'), trailing: Ltr(amount(s['total']), style: const TextStyle(fontWeight: FontWeight.w800)),
                          subtitle: late > 0 ? Text(tr('overdueN', {'n': '\u2066${amount((late / 1000).toStringAsFixed(3))}\u2069'}), style: TextStyle(color: red)) : null);
                    })),
                ]));
          });
}

List<Widget> _shifts(List<J> rows) => [
        if (rows.isEmpty) Empty(tr('noShifts')),
        for (final x in rows)
          Card(
              child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text(['${x['cashier']}', '${x['register']}'].where((t) => t.isNotEmpty).join(' · '), style: const TextStyle(fontWeight: FontWeight.w700)),
                    Text('${nameOf(x, 'branch_name')} · ${tr('since', {'d': when(x['opened_at'])})}', style: TextStyle(color: muted, fontSize: 13)),
                    const SizedBox(height: 4),
                    Text(tr('inDrawer', {'n': '\u2066${amount(x['cash'])}\u2069'}), style: const TextStyle(fontWeight: FontWeight.w800)),
                  ]))),
      ];

/// Every open drawer, longest open first. What is in it is the server's figure.
class ShiftsScreen extends StatelessWidget {
  const ShiftsScreen({super.key, required this.app});
  final App app;
  @override
  Widget build(BuildContext context) => Loaded<J>(
      load: () async => asJ(await app.api.get('/manage/summary')),
      builder: (_, d, reload) => RefreshIndicator(
          onRefresh: reload,
          child: ListView(padding: const EdgeInsets.all(12), physics: const AlwaysScrollableScrollPhysics(), children: [
            Title2(tr('shifts')),
            ..._shifts(asList(d['shifts'] ?? [])),
            if (d['as_of'] != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text(tr('updatedAt', {'d': when(d['as_of'])}), style: TextStyle(color: muted, fontSize: 12))),
          ])));
}
