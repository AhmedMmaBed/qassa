// The company's own cash: what each drawer, safe and petty cash holds, and moving it between them, the bank and the owner.
import 'package:flutter/material.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/l10n.dart';
import '../core/qty.dart';
import '../manage/common.dart';
import '../manage/day.dart' show amount;
import '../ui/kit.dart';
import 'entry.dart';

/// "safe:3", "drawer:3:7" (branch 3, register 7; 0 is the branch's only drawer), "bank".
String placeKey(String kind, dynamic branch, [dynamic register]) => kind == 'drawer' ? 'drawer:$branch:${register ?? 0}' : branch == null ? kind : '$kind:$branch';

String placeName(App a, List<J> places, String key) {
  final [kind, ...at] = key.split(':');
  final branch = at.isEmpty ? null : a.branches.where((b) => '${b['id']}' == at[0]).firstOrNull;
  final till = kind != 'drawer' ? null : places.where((p) => placeKey('${p['kind']}', p['branch'], p['register']) == key).firstOrNull?['name'];
  final name = '${till ?? ''}'.isNotEmpty ? '$till' : tr(kind == 'safe' && at.isEmpty ? 'mainSafe' : 'pl_$kind');
  return branch == null || a.branches.length < 2 ? name : '$name · ${nameOf(branch)}';
}

class TreasuryScreen extends StatelessWidget {
  const TreasuryScreen({super.key, required this.app});
  final App app;

  Future<void> _confirm(BuildContext c, J x, String what, Future<void> Function() reload) async {
    final slip = TextEditingController(text: '${x['reference'] ?? ''}');
    var on = calendarToday();
    if (await go<dynamic>(c, MoneyForm(
            app: app, title: tr('reachedBank'), path: '/accounting/transfers/${x['id']}/confirm', help: what,
            body: () => slip.text.trim().isEmpty ? null : {'confirmed_on': iso(on), 'reference': slip.text.trim()},
            fields: (_, set) => [WordField(slip, tr('bankSlip'), () => set(() {}), ltr: true), DayField(tr('slipDate'), on, (d) => set(() => on = d))])) != null) {
      await reload();
    }
  }

  @override
  Widget build(BuildContext context) => Loaded<J>(
      key: ValueKey(entityOf(app)),
      load: () async => asJ(await app.api.get('/accounting/treasury?legal_entity_id=${entityOf(app)}')),
      builder: (context, d, reload) {
        final places = asList(d['places']), moves = asList(d['transfers']), manager = app.can('cash.variance.approve');
        return RefreshIndicator(
            onRefresh: reload,
            child: ListView.builder(
                padding: const EdgeInsets.all(12), physics: const AlwaysScrollableScrollPhysics(), itemCount: moves.length + 2,
                itemBuilder: (context, i) => i == 0
                    ? Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                        if (manager || app.can('cash.session.open') || app.can('accounting.journal.post'))
                          Act(label: tr('moveCash'), icon: Icons.swap_horiz, run: () async { if (await go<dynamic>(context, MoveCash(app: app, places: places)) != null) await reload(); }),
                        Figures([
                          for (final p in places)
                            if (p['kind'] != 'petty' || (milli('${p['amount']}') ?? 1) != 0)
                              (p['kind'] == 'bank' ? tr('bankBooks') : placeName(app, places, placeKey('${p['kind']}', p['branch'], p['register'])), amount(p['amount'])),
                        ], title: tr('whereCash')),
                        Title2(tr('cashMoves')),
                      ])
                    : i > moves.length ? (moves.isEmpty ? const Empty() : const SizedBox(height: 24)) : _card(context, places, moves[i - 1], manager, reload)));
      });

  Widget _card(BuildContext context, List<J> places, J x, bool manager, Future<void> Function() reload) {
    final st = '${x['status']}', from = placeName(app, places, placeKey('${x['from_kind']}', x['from_branch'], x['from_register'])), to = placeName(app, places, placeKey('${x['to_kind']}', x['to_branch'], x['to_register']));
    final what = '${tr('from')} $from ${tr('to')} $to · \u2066${amount(x['amount'])}\u2069';
    final buttons = [
      if (st == 'pending' && manager)
        Act(label: tr('approve'), run: () async {
          if (!await ask(context, '${tr('approveMove')}\n$what', yes: tr('approve'))) return;
          await app.api.post('/accounting/transfers/${x['id']}/approve', {});
          await reload();
        }),
      if (st == 'in_transit' && (manager || app.can('accounting.journal.post'))) Act(label: tr('reachedBank'), outlined: true, run: () => _confirm(context, x, what, reload)),
      if (st != 'cancelled' && x['opening_session'] == null && (manager || app.can('accounting.journal.reverse') || (st == 'pending' && x['created_by'] == app.userId)))
        Act(label: tr('takeBack'), outlined: true, danger: true, run: () async { if (await takeBack(context, app, '/accounting/transfers/${x['id']}/cancel', what)) await reload(); }),
    ];
    return Card(
        child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Row(children: [Expanded(child: Text('$from ${isAr ? '←' : '→'} $to', style: const TextStyle(fontWeight: FontWeight.w700))), const SizedBox(width: 8), Ltr(amount(x['amount']), style: const TextStyle(fontWeight: FontWeight.w800))]),
              const SizedBox(height: 4),
              Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                Pill(tr('tr_$st'), color: switch (st) { 'pending' => amber, 'in_transit' => accent, 'done' => good, _ => red }), Ltr('${x['moved_on']}'), Text('${x['created_by_name']}', style: TextStyle(color: muted)),
              ]),
              for (final t in ['${x['approved_by_name'] ?? ''}'.isEmpty ? '' : '${tr('approvedBy')}: ${x['approved_by_name']}', '${x['reference'] ?? ''}'.isEmpty ? '' : '\u2066${x['reference']}\u2069', '${x['note'] ?? ''}', '${x['cancel_reason'] ?? ''}'])
                if (t.isNotEmpty) Text(t, style: TextStyle(color: muted, fontSize: 13)),
              if (buttons.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 8), child: Wrap(spacing: 8, runSpacing: 8, children: buttons)),
            ])));
  }
}

class MoveCash extends StatefulWidget {
  const MoveCash({super.key, required this.app, required this.places});
  final App app;
  final List<J> places;
  @override
  State<MoveCash> createState() => _MoveCashState();
}

class _MoveCashState extends State<MoveCash> {
  final sum = TextEditingController(), note = TextEditingController(), ref = TextEditingController();
  App get a => widget.app;
  late final List<String> all = {
    for (final p in widget.places) placeKey('${p['kind']}', p['branch'], p['register']),
    for (final b in a.branches) if (b['legal_entity'] == entityOf(a)) ...['safe:${b['id']}', 'petty:${b['id']}'],
    'safe', 'bank', 'owner',
  }.toList();
  late String from = all.firstWhere((p) => p.startsWith('drawer:${a.branchId}:'), orElse: () => all.first), to = 'safe:${a.branchId}';
  bool slip = false;
  DateTime on = calendarToday();

  @override
  void dispose() {
    for (final t in [sum, note, ref]) { t.dispose(); }
    super.dispose();
  }

  J _side(String side, String key) {
    final [kind, ...at] = key.split(':');
    return {'${side}_kind': kind, '${side}_branch_id': at.isEmpty ? null : int.parse(at[0]), '${side}_register': at.length < 2 ? null : int.parse(at[1])};
  }

  @override
  Widget build(BuildContext context) {
    final names = [for (final p in all) (p, placeName(a, widget.places, p))];
    String name(String k) => names.firstWhere((n) => n.$1 == k).$2;
    return MoneyForm(
        app: a, title: tr('moveCash'), path: '/accounting/transfers', help: tr('moveHelp'), button: tr('moveCash'),
        sure: () => '${tr('from')} ${name(from)} ${tr('to')} ${name(to)}\n\u2066${amount(money(sum.text))}\u2069 ${tr('kwd')}',
        body: () {
          final banked = to == 'bank' && slip;
          if (money(sum.text) == null || from == to || (banked && ref.text.trim().isEmpty)) return null;
          return {
            'legal_entity_id': entityOf(a), ..._side('from', from), ..._side('to', to), 'amount': money(sum.text), 'note': note.text.trim(),
            'reference': banked || from == 'bank' ? ref.text.trim() : '', 'confirmed_on': banked ? iso(on) : null
          };
        },
        fields: (_, set) => [
              Choice<String>(tr('from'), from, names, (v) => set(() => from = v)),
              Choice<String>(tr('to'), to, names, (v) => set(() => to = v)),
              AmountField(sum, () => set(() {})),
              if (to == 'bank') SwitchListTile(contentPadding: EdgeInsets.zero, title: Text(tr('haveSlip')), value: slip, onChanged: (v) => set(() => slip = v)),
              if (to == 'bank' && slip) ...[WordField(ref, tr('bankSlip'), () => set(() {}), ltr: true), DayField(tr('slipDate'), on, (d) => set(() => on = d))]
              else if (from == 'bank') WordField(ref, tr('reference'), () => set(() {}), ltr: true, must: false),
              WordField(note, tr('note'), () => set(() {}), max: 200, must: false),
            ]);
  }
}
