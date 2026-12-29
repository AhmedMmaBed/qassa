// KNET, the gateway and the company's own payment methods: what the bank has not received yet, and recording what it did.
import 'package:flutter/material.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/l10n.dart';
import '../core/qty.dart';
import '../manage/common.dart';
import '../manage/day.dart' show amount;
import '../ui/kit.dart';
import 'entry.dart';

class SettlementsScreen extends StatelessWidget {
  const SettlementsScreen({super.key, required this.app});
  final App app;
  String get _q => '?legal_entity_id=${entityOf(app)}';

  Future<List<J>> _load() async => [
        asJ(await app.api.get('/accounting/settlements$_q')),
        app.has('retail_accounting') ? asJ(await app.api.get('/accounting/method-settlements$_q')) : <String, dynamic>{},
      ];

  /// [own]: one of the company's own methods; otherwise KNET or the gateway, which may also keep back refunds.
  Future<void> _new(BuildContext c, List<(String, String)> channels, bool own, Future<void> Function() reload) async {
    final gross = TextEditingController(), fees = TextEditingController(), back = TextEditingController(), ref = TextEditingController();
    var on = calendarToday(), channel = channels.first.$1;
    String? extra(TextEditingController t) => t.text.trim().isEmpty ? '0.000' : (milli(t.text) ?? -1) < 0 ? null : fils(milli(t.text)!);
    final r = await go<dynamic>(c, MoneyForm(
        app: app, title: tr('newSettlement'), path: own ? '/accounting/method-settlements$_q' : '/accounting/settlements$_q', help: tr('settleHelp'),
        sure: () => '${channels.firstWhere((x) => x.$1 == channel).$2} · \u2066${iso(on)}\u2069\n${tr('gross')} \u2066${amount(money(gross.text))}\u2069 · ${tr('fees')} \u2066${amount(extra(fees))}\u2069',
        body: () => money(gross.text) == null || extra(fees) == null || extra(back) == null || ref.text.trim().isEmpty
            ? null
            : {if (own) 'method_id': int.parse(channel) else 'channel': channel, 'settled_on': iso(on), 'gross': money(gross.text), 'fees': extra(fees), if (!own) 'refunds': extra(back), 'reference': ref.text.trim()},
        fields: (_, set) => [
              if (channels.length > 1) Choice<String>(tr('channel'), channel, channels, (v) => set(() => channel = v)),
              AmountField(gross, () => set(() {}), label: tr('gross')), AmountField(fees, () => set(() {}), label: tr('fees')),
              if (!own) AmountField(back, () => set(() {}), label: tr('heldRefunds')),
              DayField(tr('settledOn'), on, (d) => set(() => on = d)), WordField(ref, tr('reportNumber'), () => set(() {}), ltr: true),
            ]));
    if (r != null) await reload();
  }

  @override
  Widget build(BuildContext context) => Loaded<List<J>>(
      key: ValueKey(_q),
      load: _load,
      builder: (context, d, reload) {
        final post = app.can('accounting.journal.post'), status = asList(d[0]['status']), methods = asList(d[1]['methods'] ?? []);
        return RefreshIndicator(
            onRefresh: reload,
            child: ListView(padding: const EdgeInsets.all(12), physics: const AlwaysScrollableScrollPhysics(), children: [
              Figures([for (final s in status) (tr('ch_${s['channel']}'), amount(s['open_balance']))], title: tr('waitingBank'), note: [for (final s in status) if (s['last_settlement'] != null) '${tr('ch_${s['channel']}')}: ${tr('lastSettled', {'d': '\u2066${s['last_settlement']}\u2069'})}'].join('\n')),
              if (post) Padding(padding: const EdgeInsets.symmetric(vertical: 8), child: Act(label: tr('newSettlement'), icon: Icons.add, run: () => _new(context, [for (final s in status) ('${s['channel']}', tr('ch_${s['channel']}'))], false, reload))),
              for (final s in asList(d[0]['settlements'])) _row(context, s, tr('ch_${s['channel']}'), '/accounting/settlements/${s['id']}/cancel', reload),
              if (methods.isNotEmpty) ...[
                Figures([for (final m in methods) (nameOf(m), amount(m['open']))], title: tr('otherMethods')),
                if (post) Padding(padding: const EdgeInsets.symmetric(vertical: 8), child: Act(label: tr('newSettlement'), icon: Icons.add, outlined: true, run: () => _new(context, [for (final m in methods) ('${m['id']}', nameOf(m))], true, reload))),
                for (final s in asList(d[1]['rows'])) _row(context, s, nameOf(s, 'method'), '/accounting/method-settlements/${s['id']}/cancel$_q', reload),
              ],
              const SizedBox(height: 24),
            ]));
      });

  Widget _row(BuildContext context, J s, String name, String path, Future<void> Function() reload) {
    final gone = s['cancelled'] == true;
    return Card(
        clipBehavior: Clip.antiAlias,
        child: ExpansionTile(
            shape: const Border(), title: Text(name, style: const TextStyle(fontWeight: FontWeight.w700)),
            subtitle: Wrap(spacing: 8, children: [Ltr('${s['settled_on']}'), if (gone) Pill(tr('cancelled'), color: red)]),
            trailing: Ltr(amount(s['net']), style: TextStyle(fontSize: 15, fontWeight: FontWeight.w800, decoration: gone ? TextDecoration.lineThrough : null)),
            childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12), expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              for (final (k, v) in [('gross', amount(s['gross'])), ('fees', amount(s['fees'])), ('netBank', amount(s['net'])), ('reportNumber', '${s['reference']}')])
                Padding(padding: const EdgeInsets.symmetric(vertical: 3), child: Row(children: [Expanded(child: Text(tr(k), style: TextStyle(color: muted))), Flexible(child: Ltr(v))])),
              if (!gone && app.can('accounting.journal.reverse'))
                Padding(padding: const EdgeInsets.only(top: 8), child: Act(label: tr('takeBack'), outlined: true, danger: true, run: () async { if (await takeBack(context, app, path, '$name · \u2066${amount(s['net'])}\u2069')) await reload(); })),
            ]));
  }
}
