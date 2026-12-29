// The people who work here: their hours, time off and commission; what customers said; and each employee's own page.
// Paying a commission out is money leaving the business and stays on the dashboard.
import 'package:flutter/material.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/l10n.dart';
import '../ui/kit.dart';
import 'bookings.dart' show bookingColor, staffName;
import 'common.dart';
import 'day.dart' show amount;

const _week = [5, 6, 0, 1, 2, 3, 4]; // Saturday first; the server counts from Monday

List<(String, String)> _hours(List<J> rows, String Function(J) branch) => [
      for (final d in _week)
        for (final h in rows.where((h) => h['weekday'] == d)) ([tr('wd$d'), branch(h)].where((x) => x.isNotEmpty).join(' · '), '${h['starts_at']} – ${h['ends_at']}'),
    ];

List<(String, String)> _entries(List<J> rows) => [for (final e in rows) (['${known('ck_${e['kind']}') ? tr('ck_${e['kind']}') : e['kind']}', '\u2066${e['reference']}\u2069', when(e['created_at'])].where((x) => x.length > 2).join(' · '), amount(e['amount']))];

class TeamScreen extends StatelessWidget {
  const TeamScreen({super.key, required this.app});
  final App app;

  Future<List<J>> _load() async {
    final people = app.can('staff.view') ? asList(await app.api.get('/staff')) : <J>[];
    final paid = app.can('commission.view.all') ? asList(await app.api.get('/commissions?branch_id=${app.branchId}')) : <J>[];
    // an accountant may see commissions without the list of staff
    return people.isEmpty && !app.can('staff.view')
        ? [for (final c in paid) {'id': c['staff_id'], 'full_name_ar': c['name_ar'], 'full_name_en': c['name_en'], 'is_active': true, 'paid': c}]
        : [for (final p in people) if ((p['branch_ids'] as List).contains(app.branchId)) {...p, 'paid': paid.where((c) => c['staff_id'] == p['id']).firstOrNull}];
  }

  @override
  Widget build(BuildContext context) => Loaded<List<J>>(
      key: ValueKey(app.branchId),
      load: _load,
      builder: (context, rows, reload) => RefreshIndicator(
          onRefresh: reload,
          child: ListView(padding: const EdgeInsets.all(12), physics: const AlwaysScrollableScrollPhysics(), children: [
            if (rows.isEmpty) const Empty(),
            for (final p in rows)
              Card(
                  child: ListTile(
                      title: Text(staffName(p), style: const TextStyle(fontWeight: FontWeight.w700)),
                      subtitle: p['paid'] == null ? null : Text('${tr('monthCommission')}: \u2066${amount(p['paid']['month'])}\u2069'),
                      trailing: p['is_active'] == true ? const Icon(Icons.chevron_right) : Pill(tr('inactive')),
                      onTap: () async {
                        await go(context, StaffScreen(app: app, person: p));
                        reload();
                      })),
          ])));
}

class StaffScreen extends StatelessWidget {
  const StaffScreen({super.key, required this.app, required this.person});
  final App app;
  final J person;
  int get id => person['id'] as int;

  Future<J> _load() async {
    final a = app.api;
    final got = await Future.wait([
      app.can('staff.view') ? a.get('/staff/$id/schedule') : Future.value(),
      app.can('users.manage') ? a.get('/staff/$id/login').catchError((_) => null) : Future.value(), // an older server has no such address
      app.can('commission.view.all') ? a.get('/staff/tips') : Future.value(),
    ]);
    return {'schedule': got[0], 'login': got[1], 'tips': got[2] == null ? null : asList(got[2]).where((t) => t['staff_id'] == id).firstOrNull?['owed']};
  }

  Future<void> _off(BuildContext c, Future<void> Function() reload) async {
    final t = shopToday();
    final r = await showDateRangePicker(context: c, firstDate: t, lastDate: addDays(t, 730));
    if (r == null || !c.mounted) return;
    final why = await askText(c, tr('addTimeOff'), yes: tr('saveIt'), must: false);
    if (why == null) return;
    await app.api.post('/staff/$id/time-off', {'starts_at': '${iso(r.start)}T00:00:00+03:00', 'ends_at': '${iso(addDays(r.end, 1))}T00:00:00+03:00', 'reason': why});
    await reload();
  }

  Future<void> _login(BuildContext c, J login, Future<void> Function() reload) async {
    final v = await showModalBottomSheet<int>(
        context: c, isScrollControlled: true,
        builder: (s) => SafeArea(
            child: ConstrainedBox(
                constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(s).height * .75),
                child: ListView(shrinkWrap: true, padding: const EdgeInsets.all(12), children: [
                  Padding(padding: const EdgeInsets.all(8), child: Text(tr('loginNote'), style: TextStyle(color: muted))),
                  ListTile(title: Text(tr('noLogin')), trailing: login['user_id'] == null ? const Icon(Icons.check) : null, onTap: () => Navigator.pop(s, 0)),
                  for (final u in asList(login['choices'])) ListTile(title: Text('${u['name']}'), subtitle: Ltr('${u['email']}'), trailing: login['user_id'] == u['user_id'] ? const Icon(Icons.check) : null, onTap: () => Navigator.pop(s, u['user_id'] as int)),
                ]))));
    if (v == null) return;
    await app.api.put('/staff/$id/login', {'user_id': v == 0 ? null : v});
    await reload();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(staffName(person))),
      body: Loaded<J>(
          load: _load,
          builder: (context, d, reload) {
            final paid = person['paid'] as Map?, plan = d['schedule'] as Map?, login = d['login'] as Map?, manage = app.can('staff.manage');
            String branch(J h) => nameOf(app.branches.where((b) => b['id'] == h['branch_id']).firstOrNull);
            return RefreshIndicator(
                onRefresh: reload,
                child: ListView(padding: const EdgeInsets.all(12), children: [
                  if ('${person['phone'] ?? ''}'.isNotEmpty) Card(child: ListTile(leading: const Icon(Icons.phone_outlined), title: SelectableText('\u2066${person['phone']}\u2069'))),
                  if (paid != null) ...[
                    Figures([(tr('monthCommission'), amount(paid['month'])), (tr('unpaidCommission'), amount(paid['balance'])), if (d['tips'] != null) (tr('tipsOwed'), amount(d['tips']))], title: tr('commissions')),
                    if (asList(paid['recent']).isNotEmpty) Figures(_entries(asList(paid['recent'])), title: tr('lastEntries')),
                  ],
                  if (plan != null) ...[
                    Title2(tr('schedule')),
                    if (asList(plan['hours']).isEmpty) Card(child: Empty(tr('noSchedule'))) else Figures(_hours(asList(plan['hours']), branch)),
                    Row(children: [Expanded(child: Title2(tr('timeOff'))), if (manage) Act(label: tr('addTimeOff'), icon: Icons.add, outlined: true, run: () => _off(context, reload))]),
                    if (asList(plan['time_off']).isEmpty) Card(child: Empty(tr('noTimeOff'))),
                    for (final t in asList(plan['time_off'])) OffCard(t, remove: !manage ? null : () async {
                      if (!await ask(context, tr('remove'), yes: tr('remove'), danger: true)) return;
                      await app.api.delete('/staff/$id/time-off/${t['id']}');
                      await reload();
                    }),
                  ],
                  if (login != null) ...[
                    Title2(tr('staffLogin')),
                    Card(
                        child: ListTile(
                            title: Text(asList(login['choices']).where((u) => u['user_id'] == login['user_id']).map((u) => '${u['name']}').firstOrNull ?? tr('noLogin')), trailing: const Icon(Icons.edit_outlined, size: 18),
                            onTap: () async {
                              try {
                                await _login(context, asJ(login), reload);
                              } catch (e) {
                                if (context.mounted) toast(context, errText(e), bad: true);
                              }
                            })),
                  ],
                  const SizedBox(height: 24),
                ]));
          }));
}

/// "3/1 – 5/1", or the hours when it is part of a day.
class OffCard extends StatelessWidget {
  const OffCard(this.off, {super.key, this.remove});
  final J off;
  final Future<void> Function()? remove;
  @override
  Widget build(BuildContext context) {
    final a = kuwait(off['starts_at']), b = kuwait(off['ends_at']), whole = a.hour + a.minute + b.hour + b.minute == 0, last = whole ? b.subtract(const Duration(days: 1)) : b;
    return Card(
        child: ListTile(
            dense: true,
            title: Ltr(!whole ? '${iso(a)} ${clock(off['starts_at'])} – ${iso(b)} ${clock(off['ends_at'])}' : DateUtils.isSameDay(a, last) ? iso(a) : '${iso(a)} – ${iso(last)}'),
            subtitle: '${off['reason']}'.isEmpty ? null : Text('${off['reason']}'),
            trailing: remove == null ? null : IconButton(tooltip: tr('remove'), icon: const Icon(Icons.delete_outline), onPressed: () async {
              try {
                await remove!();
              } catch (e) {
                if (context.mounted) toast(context, errText(e), bad: true);
              }
            })));
  }
}

class RatingsScreen extends StatefulWidget {
  const RatingsScreen({super.key, required this.app});
  final App app;
  @override
  State<RatingsScreen> createState() => _RatingsScreenState();
}

class _RatingsScreenState extends State<RatingsScreen> {
  int? branch;
  bool low = false;
  @override
  Widget build(BuildContext context) => Loaded<J>(
      key: ValueKey(branch),
      load: () async => asJ(await widget.app.api.get('/feedback${branch == null ? '' : '?branch_id=$branch'}')),
      builder: (context, d, reload) {
        final rows = asList(d['items']).where((r) => !low || (r['rating'] as int) <= 3).toList(), spread = asJ(d['distribution']), n = d['rated'] as int;
        return RefreshIndicator(
            onRefresh: reload,
            child: ListView(padding: const EdgeInsets.all(12), physics: const AlwaysScrollableScrollPhysics(), children: [
              Align(
                  alignment: AlignmentDirectional.centerStart,
                  child: Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                    BranchPick(widget.app, branch, (b) => setState(() => branch = b)),
                    FilterChip(label: Text('${tr('lowRatings')} (${d['low']})'), selected: low, onSelected: (v) => setState(() => low = v)),
                  ])),
              Card(
                  child: Padding(
                      padding: const EdgeInsets.all(14),
                      child: Column(children: [
                        Row(children: [
                          Icon(Icons.star, color: amber), const SizedBox(width: 6),
                          Ltr('${d['average'] ?? '—'}', style: const TextStyle(fontSize: 26, fontWeight: FontWeight.w800)), const SizedBox(width: 12),
                          Expanded(child: Text(tr('ratedOf', {'a': n, 'b': d['sent']}), textAlign: TextAlign.end, style: TextStyle(color: muted))),
                        ]),
                        for (var i = 5; i > 0; i--)
                          Padding(
                              padding: const EdgeInsets.symmetric(vertical: 3),
                              child: Row(children: [
                                SizedBox(width: 18, child: Text('$i')),
                                Expanded(child: LinearProgressIndicator(value: n == 0 ? 0 : (spread['$i'] as int) / n, minHeight: 8, borderRadius: BorderRadius.circular(8), backgroundColor: tones.line, color: accent)),
                                SizedBox(width: 40, child: Text('${spread['$i']}', textAlign: TextAlign.end)),
                              ])),
                      ]))),
              if (rows.isEmpty) Empty(tr('noRatings')),
              for (final r in rows)
                Card(
                    child: ListTile(
                        title: Row(children: [Pill('★ ${r['rating']}', color: (r['rating'] as int) <= 3 ? red : good), const SizedBox(width: 8), Expanded(child: Text('${r['customer']}', overflow: TextOverflow.ellipsis))]),
                        subtitle: Text(['${r['comment'] ?? ''}', ['\u2066+${r['phone']}\u2069', '\u2066${r['invoice']}\u2069', nameOf(r, 'branch'), when(r['rated_at'])].where((x) => x.length > 2).join(' · ')].where((x) => x.isNotEmpty).join('\n')))),
              const SizedBox(height: 24),
            ]));
      });
}

/// The signed-in employee's own day. The server finds the person from the login; the app sends no name and no number.
class MyWorkScreen extends StatefulWidget {
  const MyWorkScreen({super.key, required this.app});
  final App app;
  @override
  State<MyWorkScreen> createState() => _MyWorkScreenState();
}

class _MyWorkScreenState extends State<MyWorkScreen> {
  DateTime day = shopToday();
  @override
  Widget build(BuildContext context) => Loaded<J>(
      key: ValueKey(day),
      load: () async => asJ(await widget.app.api.get('/staff/me?date=${iso(day)}')),
      builder: (context, d, reload) {
        final visits = d['appointments'] == null ? null : asList(d['appointments']), own = d['commission'] as Map?, off = asList(d['time_off']);
        final hours = asList(d['hours']), today = hours.where((h) => h['weekday'] == day.weekday - 1).toList();
        return RefreshIndicator(
            onRefresh: reload,
            child: ListView(padding: const EdgeInsets.all(12), physics: const AlwaysScrollableScrollPhysics(), children: [
              Align(alignment: AlignmentDirectional.centerStart, child: DayBar(day, (v) => setState(() => day = v), first: addDays(shopToday(), -31), last: addDays(shopToday(), 31))),
              Card(child: ListTile(leading: const Icon(Icons.schedule), title: Text(nameOf(d)), subtitle: Text(today.isEmpty ? tr('noSchedule') : today.map((h) => '\u2066${h['starts_at']} – ${h['ends_at']}\u2069 · ${nameOf(h, 'branch_name')}').join('\n')))),
              if (visits != null) ...[
                Title2(tr('appointments')),
                if (visits.isEmpty) Card(child: Empty(tr('noAppointments'))),
                for (final v in visits)
                  Card(
                      child: ListTile(
                          title: Wrap(spacing: 8, runSpacing: 4, alignment: WrapAlignment.spaceBetween, children: [Ltr('${clock(v['starts_at'])} – ${clock(v['ends_at'])}', style: const TextStyle(fontWeight: FontWeight.w800)), Pill(tr('bk_${v['status']}'), color: bookingColor('${v['status']}'))]),
                          subtitle: Text(['${v['who']}', nameOf(v, 'service_name'), if (widget.app.branches.length > 1) nameOf(v, 'branch_name'), '${v['notes'] ?? ''}'].where((x) => x.isNotEmpty).join(' · ')))),
              ],
              if (own != null) ...[
                Figures([(tr('monthCommission'), amount(own['month'])), (tr('unpaidCommission'), amount(own['balance']))], title: tr('myCommission')),
                if (asList(own['recent']).isNotEmpty) Figures(_entries(asList(own['recent'])), title: tr('lastEntries')),
              ],
              if (hours.isNotEmpty) Figures(_hours(hours, (h) => nameOf(h, 'branch_name')), title: tr('schedule')),
              if (off.isNotEmpty) ...[Title2(tr('timeOff')), for (final t in off) OffCard(t)],
              const SizedBox(height: 24),
            ]));
      });
}
