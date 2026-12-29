// Reports as the server works them out: the sales of a period, and a shop's own list of reports. No figure is added up here.
import 'package:flutter/material.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/l10n.dart';
import '../core/qty.dart';
import '../ui/kit.dart';
import 'common.dart';
import 'day.dart' show amount;

String titleOf(J x, [String key = '']) => '${x[isAr ? '${key}ar' : '${key}en'] ?? x['${key}ar'] ?? ''}';

/// One value of a report, as its column's type is written.
String showCell(J col, dynamic v) => v == null || v == '' ? '—' : switch (col['type']) {
      'name' => '${(v as List)[isAr || '${v[1]}'.isEmpty ? 0 : 1]}',
      'money' => amount(v),
      'percent' => '\u2066$v%\u2069',
      'time' => when(v),
      'text' => '$v',
      _ => '\u2066$v\u2069',
    };

/// A period: the usual ones at a touch, any other from the calendar.
class PeriodPick extends StatelessWidget {
  const PeriodPick(this.from, this.to, this.onChanged, {super.key});
  final DateTime from, to;
  final void Function(DateTime, DateTime) onChanged;
  @override
  Widget build(BuildContext context) {
    final t = shopToday();
    final usual = [('today', t, t), ('days7', addDays(t, -6), t), ('thisMonth', DateTime(t.year, t.month), t), ('lastMonth', DateTime(t.year, t.month - 1), DateTime(t.year, t.month, 0))];
    final known = usual.any((u) => u.$2 == from && u.$3 == to);
    return Wrap(spacing: 8, runSpacing: 2, children: [
      for (final (k, a, b) in usual) ChoiceChip(label: Text(tr(k)), selected: a == from && b == to, onSelected: (_) => onChanged(a, b)),
      ChoiceChip(
          avatar: const Icon(Icons.date_range, size: 16), selected: !known, label: Text(known ? tr('otherDates') : '\u2066${iso(from)} – ${iso(to)}\u2069'),
          onSelected: (_) async {
            final v = await showDateRangePicker(context: context, firstDate: DateTime(2020), lastDate: t, initialDateRange: DateTimeRange(start: from, end: to));
            if (v != null) onChanged(DateUtils.dateOnly(v.start), DateUtils.dateOnly(v.end));
          }),
    ]);
  }
}

class ReportsScreen extends StatelessWidget {
  const ReportsScreen({super.key, required this.app});
  final App app;
  @override
  Widget build(BuildContext context) => Loaded<List<J>>(
      load: () async => app.has('retail_reports') ? asList(await app.api.get('/reports/retail')) : <J>[],
      builder: (context, rows, reload) => RefreshIndicator(
          onRefresh: reload,
          child: ListView(padding: const EdgeInsets.all(12), physics: const AlwaysScrollableScrollPhysics(), children: [
            Card(child: ListTile(leading: Icon(Icons.insights, color: accent), title: Text(tr('salesReport'), style: const TextStyle(fontWeight: FontWeight.w700)), trailing: const Icon(Icons.chevron_right), onTap: () => go(context, SalesReport(app: app)))),
            for (final g in ['sales', 'stock', 'buying', 'finance'])
              if (rows.any((r) => r['group'] == g)) ...[
                Title2(tr('g_$g')),
                Card(
                    child: Column(children: [
                  for (final r in rows.where((r) => r['group'] == g)) ListTile(dense: true, title: Text(titleOf(r)), trailing: const Icon(Icons.chevron_right), onTap: () => go(context, ShopReport(app: app, report: r))),
                ])),
              ],
          ])));
}

class SalesReport extends StatefulWidget {
  const SalesReport({super.key, required this.app});
  final App app;
  @override
  State<SalesReport> createState() => _SalesReportState();
}

class _SalesReportState extends State<SalesReport> {
  late DateTime to = shopToday(), from = DateTime(to.year, to.month);
  int? branch;
  String get _path => '/reports/sales?from=${iso(from)}&to=${iso(to)}${branch == null ? '' : '&branch_id=$branch'}';

  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(tr('salesReport'))),
      body: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [PeriodPick(from, to, (a, b) => setState(() { from = a; to = b; })), BranchPick(widget.app, branch, (b) => setState(() => branch = b))])),
        Expanded(
            child: Loaded<J>(
                key: ValueKey(_path),
                load: () async => asJ(await widget.app.api.get(_path)),
                builder: (context, d, reload) => RefreshIndicator(onRefresh: reload, child: ListView(padding: const EdgeInsets.all(12), children: _body(d))))),
      ]));

  List<Widget> _body(J d) {
    final s = asJ(d['stats']), days = asList(d['days']), later = d['deferred'] as Map?, money = d['money'] as Map?, profit = d['profit'] as Map?;
    return [
      Figures([
        (tr('netSales'), amount(s['sales'])), (tr('invoices'), '${s['invoices']}'), (tr('average'), amount(s['average'])),
        (tr('discounts'), amount(s['discounts'])), (tr('returns'), amount(s['returns'])), (tr('tips'), amount(s['tips'])),
        if ((milli('${s['gift_cards']}') ?? 0) != 0) (tr('giftCards'), amount(s['gift_cards'])), (tr('customers'), '${s['customers']}'),
      ]),
      if (days.length > 1) ...[Title2(tr('byDay')), DayBars(days)],
      Figures([for (final m in asList(d['methods'])) (known('m_${m['method']}') ? tr('m_${m['method']}') : nameOf(m), amount(m['total']))], title: tr('payments')),
      Figures([for (final i in asList(d['items'])) ('${nameOf(i)} · \u2066${i['qty']}\u2069', amount(i['total']))], title: tr('topItems')),
      if (asList(d['staff']).isNotEmpty) Figures([for (final x in asList(d['staff'])) ('${nameOf(x)} · \u2066${x['count']}\u2069', amount(x['total']))], title: tr('byStaff')),
      if (asList(d['hours']).isNotEmpty) Figures([for (final h in asList(d['hours'])) ('\u2066${'${h['hour']}'.padLeft(2, '0')}:00\u2069', '${h['invoices']}')], title: tr('byHour')),
      if (profit != null)
        Figures([for (final (k, v) in [('revenue', 'revenue'), ('cogs', 'cogs'), ('grossProfit', 'gross'), ('commissions', 'commissions'), ('expenses', 'expenses'), ('netProfit', 'net')]) (tr(k), amount(profit[v]))], title: tr('booksProfit'), note: tr('booksNote')),
      if (money != null) Figures([(tr('moneyIn'), amount(money['received'])), (tr('moneyBack'), amount(money['refunded']))], title: tr('moneyIn')),
      if (later != null) Figures([(tr('packages'), amount(later['packages_balance'])), (tr('depositsHeld'), amount(later['deposits_balance']))], title: tr('notYetEarned')),
      const SizedBox(height: 24),
    ];
  }
}

/// One measure over the days, in one colour. The figure of a day shows on touch; the axis has its first and last day.
class DayBars extends StatefulWidget {
  const DayBars(this.days, {super.key});
  final List<J> days;
  @override
  State<DayBars> createState() => _DayBarsState();
}

class _DayBarsState extends State<DayBars> {
  int? at;
  @override
  Widget build(BuildContext context) {
    final v = [for (final d in widget.days) milli('${d['total']}') ?? 0], top = v.fold<int>(1, (m, x) => x > m ? x : m);
    final best = v.indexOf(v.fold<int>(v.first, (m, x) => x > m ? x : m)), shown = widget.days[at != null && at! < v.length ? at! : best];
    return Card(
        child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Row(children: [Expanded(child: Ltr('${shown['date']}', style: TextStyle(color: muted))), Ltr(amount(shown['total']), style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 16))]),
              const SizedBox(height: 10),
              LayoutBuilder(
                  builder: (context, box) => GestureDetector(
                      onTapDown: (e) => _touch(e.localPosition.dx, box.maxWidth, context), onHorizontalDragUpdate: (e) => _touch(e.localPosition.dx, box.maxWidth, context),
                      child: SizedBox(
                          height: 110,
                          child: Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
                            for (final (i, x) in v.indexed)
                              Expanded(
                                  child: Container(
                                      height: x <= 0 ? 2 : 4 + 104 * x / top, margin: EdgeInsets.symmetric(horizontal: v.length > 60 ? 0 : 1),
                                      decoration: BoxDecoration(color: widget.days[i] == shown ? accent : accent.withValues(alpha: .45), borderRadius: const BorderRadius.vertical(top: Radius.circular(3))))),
                          ])))),
              const SizedBox(height: 6),
              Row(children: [Ltr('${widget.days.first['date']}', style: TextStyle(color: muted, fontSize: 12)), const Spacer(), Ltr('${widget.days.last['date']}', style: TextStyle(color: muted, fontSize: 12))]),
            ])));
  }

  void _touch(double x, double width, BuildContext c) {
    final n = widget.days.length, i = (x / width * n).floor().clamp(0, n - 1);
    setState(() => at = Directionality.of(c) == TextDirection.rtl ? n - 1 - i : i);
  }
}

/// One of the shop's reports. Cards with the first figures and all of them on touch, or the whole table with its first column held.
class ShopReport extends StatefulWidget {
  const ShopReport({super.key, required this.app, required this.report});
  final App app;
  final J report;
  @override
  State<ShopReport> createState() => _ShopReportState();
}

class _ShopReportState extends State<ShopReport> {
  late DateTime to = shopToday(), from = DateTime(to.year, to.month);
  int? branch;
  String sort = '';
  bool? table; // null: as the width allows
  bool _has(String f) => (widget.report['filters'] as List).contains(f);

  String _path(int page) => '/reports/retail/${widget.report['code']}?${[
        'lang=${lang.value}', 'page=$page',
        if (_has('period')) ...['from=${iso(from)}', 'to=${iso(to)}'],
        if (_has('branch') && branch != null) 'branch_id=$branch',
        if (sort.isNotEmpty) 'sort=${Uri.encodeQueryComponent(sort)}',
      ].join('&')}';

  void _sortBy(String k) => setState(() => sort = sort == '-$k' ? k : '-$k');

  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(titleOf(widget.report))),
      body: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              if (_has('period')) PeriodPick(from, to, (a, b) => setState(() { from = a; to = b; })),
              if (_has('branch')) BranchPick(widget.app, branch, (b) => setState(() => branch = b)),
              if (titleOf(widget.report, 'note_').isNotEmpty) Text(titleOf(widget.report, 'note_'), style: TextStyle(color: muted, fontSize: 12)),
            ])),
        Expanded(child: _Rows(key: ValueKey('${_path(0)}$table'), load: (p) async => asJ(await widget.app.api.get(_path(p))), sort: sort, sortBy: _sortBy, table: table ?? MediaQuery.sizeOf(context).width >= 700, onTable: (v) => setState(() => table = v))),
      ]));
}

class _Rows extends StatefulWidget {
  const _Rows({super.key, required this.load, required this.sort, required this.sortBy, required this.table, required this.onTable});
  final Future<J> Function(int page) load;
  final String sort;
  final void Function(String) sortBy;
  final bool table;
  final void Function(bool) onTable;
  @override
  State<_Rows> createState() => _RowsState();
}

class _RowsState extends State<_Rows> {
  final more = <J>[];
  int page = 1;
  @override
  Widget build(BuildContext context) => Loaded<J>(
      load: () async {
        final d = await widget.load(1);
        more.clear();
        page = 1;
        return d;
      },
      builder: (context, d, reload) {
        final cols = asList(d['columns']), rows = [...asList(d['rows']), ...more], totals = asJ(d['totals'] ?? {}), facts = asList(d['facts']), n = d['count'] as int;
        return RefreshIndicator(
            onRefresh: reload,
            child: ListView(padding: const EdgeInsets.all(12), physics: const AlwaysScrollableScrollPhysics(), children: [
              if (facts.isNotEmpty || totals.isNotEmpty)
                Figures([
                  for (final f in facts) (titleOf(f), showCell(f, f['value'])),
                  for (final c in cols) if (totals[c['key']] != null) (titleOf(c), showCell(c, totals[c['key']])),
                ], title: tr('total')),
              Padding(
                  padding: const EdgeInsets.symmetric(vertical: 8),
                  child: Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                    Text(tr('rowsN', {'n': n}), style: TextStyle(color: muted)),
                    for (final t in [false, true]) ChoiceChip(label: Text(tr(t ? 'asTable' : 'asCards')), selected: widget.table == t, onSelected: (_) => widget.onTable(t)),
                    if (d['sortable'] == true && !widget.table)
                      PopupMenuButton<String>(
                          onSelected: widget.sortBy,
                          itemBuilder: (_) => [for (final c in cols) PopupMenuItem(value: '${c['key']}', child: Text('${titleOf(c)}${widget.sort == c['key'] ? ' ↑' : widget.sort == '-${c['key']}' ? ' ↓' : ''}'))],
                          child: Chip(avatar: const Icon(Icons.sort, size: 16), label: Text(tr('sortBy')))),
                  ])),
              if (rows.isEmpty) const Empty() else if (widget.table) _table(cols, rows, d['sortable'] == true) else for (final r in rows) RowCard(cols, r),
              if (page < (d['pages'] as int))
                Padding(
                    padding: const EdgeInsets.all(8),
                    child: Act(label: tr('more'), outlined: true, run: () async {
                      final next = await widget.load(page + 1);
                      if (mounted) setState(() { page++; more.addAll(asList(next['rows'])); });
                    })),
              const SizedBox(height: 24),
            ]));
      });

  Widget _table(List<J> cols, List<J> rows, bool sortable) {
    DataTable part(List<J> part) => DataTable(
        headingRowHeight: 48, dataRowMinHeight: 48, dataRowMaxHeight: 48, horizontalMargin: 12, columnSpacing: 18,
        columns: [
          for (final c in part)
            DataColumn(
                numeric: !const ['text', 'name', 'date', 'time'].contains(c['type']),
                label: InkWell(onTap: sortable ? () => widget.sortBy('${c['key']}') : null, child: Text('${titleOf(c)}${widget.sort == c['key'] ? ' ↑' : widget.sort == '-${c['key']}' ? ' ↓' : ''}', style: const TextStyle(fontWeight: FontWeight.w700)))),
        ],
        rows: [for (final r in rows) DataRow(cells: [for (final c in part) DataCell(ConstrainedBox(constraints: BoxConstraints(maxWidth: c == cols.first ? 130 : 220), child: Text(showCell(c, r[c['key']]), maxLines: 2, overflow: TextOverflow.ellipsis)))])]);
    return Card(
        clipBehavior: Clip.antiAlias,
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          DecoratedBox(decoration: BoxDecoration(border: BorderDirectional(end: BorderSide(color: tones.line))), child: part([cols.first])),
          Expanded(child: SingleChildScrollView(scrollDirection: Axis.horizontal, child: part(cols.skip(1).toList()))),
        ]));
  }
}

/// What the row is about, its last figure beside it, and two more under it; every column once opened.
class RowCard extends StatelessWidget {
  const RowCard(this.cols, this.r, {super.key, this.main});

  /// The column to set beside the name, with its own label; null in a report, where the choice is the same for every row.
  final String? main;
  final List<J> cols;
  final J r;
  @override
  Widget build(BuildContext context) {
    String v(J c) => showCell(c, r[c['key']]);
    final rest = cols.skip(1).toList(), top = rest.where((c) => c['key'] == main).firstOrNull ?? rest.where((c) => c['key'] == 'net' || c['key'] == 'total').firstOrNull ?? rest.where((c) => c['type'] == 'money').firstOrNull ?? rest.lastOrNull;
    final few = rest.where((c) => c != top && (main == null || c['key'] != 'sku') && '${r[c['key']] ?? ''}'.isNotEmpty).take(2).map((c) => '${titleOf(c)}: ${v(c)}').join(' · ');
    return Card(
        clipBehavior: Clip.antiAlias,
        child: ExpansionTile(
            shape: const Border(), title: Text(v(cols.first), style: const TextStyle(fontWeight: FontWeight.w700)), subtitle: few.isEmpty ? null : Text(few, style: TextStyle(color: muted, fontSize: 13)),
            trailing: top == null
                ? null
                : ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 130),
                    child: Text.rich(TextSpan(text: v(top), children: [if (main != null) TextSpan(text: '\n${titleOf(top)}', style: TextStyle(color: muted, fontSize: 11, fontWeight: FontWeight.w500))]), textAlign: TextAlign.end, style: const TextStyle(fontWeight: FontWeight.w800), maxLines: 3, overflow: TextOverflow.ellipsis)),
            childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
            children: [for (final c in cols) Padding(padding: const EdgeInsets.symmetric(vertical: 4), child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [Expanded(child: Text(titleOf(c), style: TextStyle(color: muted))), Flexible(child: Text(v(c), textAlign: TextAlign.end))]))]));
  }
}
