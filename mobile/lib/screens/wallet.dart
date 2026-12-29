import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:kuw1_ui/kuw1_ui.dart' show Falcon;

import '../api.dart';
import '../l10n.dart';
import '../main.dart';
import '../theme.dart';
import '../ui.dart';
import 'visits.dart' show some;

/// The balance of points, on the design's dark card.
class PointsCard extends StatelessWidget {
  const PointsCard({super.key, required this.c, this.onTap, this.min});
  final AppController c;
  final VoidCallback? onTap;
  final int? min;   // the fewest that can be spent
  @override
  Widget build(BuildContext context) {
    final l = Look.of(context);
    final ground = l.kuw1 ? const Color(0xFF0F2745) : Look.onDark;
    return Padding(padding: const EdgeInsets.only(bottom: 12), child: Material(
      color: ground, shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(20), side: BorderSide(color: Theme.of(context).brightness == Brightness.dark ? l.lineStrong : ground)),
      child: InkWell(borderRadius: BorderRadius.circular(20), onTap: onTap, child: Padding(padding: const EdgeInsets.all(16), child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text(c.t('your_points'), style: const TextStyle(color: Colors.white70, fontSize: 13)),
        Text('${c.me!.points}', style: TextStyle(color: l.kuw1 ? const Color(0xFF6BA6FF) : l.accent, fontSize: 34, fontWeight: FontWeight.w800, height: 1.1)),
        Text(min != null && c.me!.points! < min! ? c.t('points_min', {'n': '$min'}) : c.t('points_hint'), style: const TextStyle(color: Colors.white70, fontSize: 12)),
      ])))));
  }
}

/// Everything the customer holds at this company. Read only, beside joining a programme: all of it is spent at the counter.
class WalletTab extends StatefulWidget {
  const WalletTab({super.key, required this.c, required this.again});
  final AppController c;
  final int again;
  @override
  State<WalletTab> createState() => _WalletTabState();
}

class _WalletTabState extends State<WalletTab> {
  int? joining;

  AppController get c => widget.c;

  Future<Json> load() async {
    final r = await Future.wait([c.api.wallet(), c.refreshMe().then((_) => <String, dynamic>{})]);
    return r.first;
  }

  Future<void> join(int id, VoidCallback reload) async {
    if (joining != null) return;
    final messenger = ScaffoldMessenger.of(context);
    setState(() => joining = id);
    try {
      await c.api.joinProgram(id);
      reload();
    } on ApiError catch (e) {
      messenger.showSnackBar(SnackBar(content: Text(c.t(errKey(e.code)))));
    }
    if (mounted) setState(() => joining = null);
  }

  void copy(String code) {
    Clipboard.setData(ClipboardData(text: code));
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(c.t('copied'))));
  }

  @override
  Widget build(BuildContext context) {
    final t = c.t;
    final l = Look.of(context);
    return Column(children: [
      PhHead(biz: c.biz, name: c.catalog!.salonName, title: t('wallet')),
      Expanded(child: Loads<Json>(lang: c.lang, again: widget.again, load: load, builder: (context, w, reload) {
        List<Json> list(String k) => [for (final x in w[k] as List) x as Json];
        final cards = list('cards'), joinable = list('joinable'), gifts = list('gift_cards'), coupons = list('coupons'), offers = list('offers'), history = list('points_history');
        final me = c.me;
        final out = [
          if (some(w['owed'])) Notice(t('owed', {'amount': kwd(w['owed'] as String, c.lang)})),
          if (me?.points != null) PointsCard(c: c, min: w['points_min'] as int?),
          if (history.isNotEmpty) Padding(padding: const EdgeInsets.only(bottom: 8), child: Card(clipBehavior: Clip.antiAlias, child: Theme(data: Theme.of(context).copyWith(dividerColor: Colors.transparent), child: ExpansionTile(
            title: Text(t('points_history'), style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: l.ink)), iconColor: l.muted, collapsedIconColor: l.muted, childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
            children: [for (final e in history) Padding(padding: const EdgeInsets.symmetric(vertical: 4), child: Row(children: [
              Expanded(child: Text('${t('pt_${e['kind']}')} · ${dayOf(e['at'] as String)}', style: small)),
              Text('\u2066${(e['points'] as int) > 0 ? '+' : ''}${e['points']}\u2069', style: const TextStyle(fontWeight: FontWeight.w700))]))])))),
          if (some(w['store_credit'])) SCard(leading: const Dot(Icons.account_balance_wallet_outlined), child: _Two(t('store_credit'), t('store_credit_hint'), end: kwd(w['store_credit'] as String, c.lang))),
          if (cards.isNotEmpty) Head(t('cards')),
          for (final k in cards) LoyaltyCard(c: c, k: k),
          if (joinable.isNotEmpty) Head(t('joinable')),
          for (final p in joinable) SCard(leading: Dot(p['kind'] == 'stamp' ? Icons.approval_outlined : Icons.star_outline_rounded), child: Row(children: [
            Expanded(child: _Two(nameIn(c.lang, p), promise(c, p))),
            FilledButton(key: Key('join_${p['program_id']}'), style: FilledButton.styleFrom(minimumSize: const Size(0, 44), padding: const EdgeInsets.symmetric(horizontal: 14), textStyle: Theme.of(context).textTheme.titleSmall),
                onPressed: joining != null ? null : () => join(p['program_id'] as int, reload), child: Text(t('join'))),
          ])),
          if (me != null && me.packages.isNotEmpty) ...[Head(t('packages')), for (final p in me.packages) SCard(leading: const Dot(Icons.layers_outlined), child: _Two(nameIn(c.lang, p),
              t('sessions_left', {'n': '${p['sessions_left']}', 'total': '${p['sessions_total']}', 'date': dayOf(p['expires_on'] as String)})))],
          if (gifts.isNotEmpty) Head(t('gift_cards')),
          for (final g in gifts) SCard(leading: const Dot(Icons.card_giftcard), child: _Two('\u2066•••• ${g['last4']}\u2069', [
            if (g['balance'] == null) t('gift_to', {'name': g['recipient'] as String}),
            if (g['state'] != 'active') t('gift_${g['state']}') else if (g['expires_on'] != null) t('until', {'on': dayOf(g['expires_on'] as String)}),
          ].join(' · '), end: kwd((g['balance'] ?? g['amount']) as String, c.lang))),
          if (gifts.isNotEmpty) Text(t('gift_hint'), style: l.cap),
          if (coupons.isNotEmpty) Head(t('coupons')),
          for (final k in coupons) SCard(leading: const Dot(Icons.local_offer_outlined), child: Row(children: [
            Expanded(child: _Two('\u2066${k['code']}\u2069', [worth(c, k), if (some(k['min_total'])) t('from_total', {'amount': kwd(k['min_total'] as String, c.lang)}), t('until', {'on': dayOf(k['valid_to'] as String)})].join(' · '))),
            IconButton(onPressed: () => copy(k['code'] as String), tooltip: t('copy'), icon: const Icon(Icons.copy_rounded, size: 20)),
          ])),
          if (offers.isNotEmpty) Head(t('offers')),
          for (final o in offers) SCard(leading: const Dot(Icons.campaign_outlined), child: _Two(nameIn(c.lang, o), [
            if ((o['branches'] as List).isNotEmpty) c.catalog!.branches.where((b) => (o['branches'] as List).contains(b.id)).map((b) => b.name(c.lang)).join('، '),
            o['valid_to'] == null ? t('offer_open') : t('until', {'on': dayOf(o['valid_to'] as String)}),
          ].where((x) => x.isNotEmpty).join(' · '))),
        ];
        return out.isEmpty ? [Empty(t('wallet_empty'), falcon: Falcon.success)] : out;
      })),
    ]);
  }
}

class _Two extends StatelessWidget {
  const _Two(this.title, this.sub, {this.end});
  final String title, sub;
  final String? end;
  @override
  Widget build(BuildContext context) => Row(children: [
        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(title, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 14)), if (sub.isNotEmpty) Text(sub, style: Look.of(context).cap)])),
        if (end != null) Flexible(child: Padding(padding: const EdgeInsetsDirectional.only(start: 10), child: Text(end!, textAlign: TextAlign.end, style: TextStyle(fontWeight: FontWeight.w800, color: Look.of(context).link)))),
      ]);
}

/// "15%" or "2.000 KWD off", or the offer's name.
String worth(AppController c, Json k) => switch (k['kind']) {
      'percent' => c.t('off', {'amount': '\u2066${(k['value'] as String).replaceFirst(RegExp(r'\.?0+$'), '')}%\u2069'}),
      'amount' => c.t('off', {'amount': kwd(k['value'] as String, c.lang)}),
      _ => nameIn(c.lang, k),
    };

/// What a programme gives, from its own rules. Empty when they do not say.
String promise(AppController c, Json p) {
  final r = p['rules'] as Json, reward = (r['reward'] as String?) ?? '';
  final n = p['kind'] == 'stamp' ? r['stamps_target'] : r['reward_points'];
  if (n == null) return reward;
  return c.t(p['kind'] == 'stamp' ? 'promise_stamp' : 'promise_points', {'n': '$n', 'reward': reward.isEmpty ? c.t('reward') : reward});
}

/// A card in a programme: stamps as circles, points as a bar, and the number the cashier asks for.
class LoyaltyCard extends StatelessWidget {
  const LoyaltyCard({super.key, required this.c, required this.k});
  final AppController c;
  final Json k;
  @override
  Widget build(BuildContext context) {
    final t = c.t;
    final l = Look.of(context);
    final stamp = k['kind'] == 'stamp', have = k[stamp ? 'stamps' : 'points'] as int, target = k['target'] as int, ready = k['reward_ready'] == true;
    final off = k['status'] != 'active';
    return Padding(padding: const EdgeInsets.only(bottom: 8), child: Card(child: Padding(padding: const EdgeInsets.all(14), child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Wrap(spacing: 8, runSpacing: 4, alignment: WrapAlignment.spaceBetween, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text(nameIn(c.lang, k), style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 15)),
        if (off) Pill(t('card_off')) else if (ready) Pill(t('reward_ready'), on: true) else if ((k['tier'] as String).isNotEmpty) Pill(k['tier'] as String, on: true),
      ]),
      const SizedBox(height: 8),
      if (target > 0) Semantics(label: t('progress', {'n': '$have', 'target': '$target'}), child: ExcludeSemantics(child: stamp
          ? Wrap(spacing: 8, runSpacing: 8, children: [for (var i = 0; i < target; i++) Container(width: 30, height: 30,
              decoration: BoxDecoration(shape: BoxShape.circle, color: i < have ? l.accent : l.surface2, border: Border.all(color: i < have ? l.accent : l.lineStrong)),
              child: Icon(i == target - 1 ? Icons.redeem : Icons.check_rounded, size: 17, color: i < have ? l.onAccent : i == target - 1 ? l.muted : Colors.transparent))])
          : ClipRRect(borderRadius: BorderRadius.circular(99), child: LinearProgressIndicator(value: (have / target).clamp(0, 1).toDouble(), minHeight: 10, color: l.accent, backgroundColor: l.surface2)))),
      const SizedBox(height: 8),
      Text(t(target > 0 ? 'progress' : stamp ? 'stamps_n' : 'points_n', {'n': '$have', 'target': '$target'}), style: small),
      if (promise(c, k).isNotEmpty) Text(promise(c, k), style: l.cap),
      Divider(height: 20, color: l.line),
      Text(t('card_no', {'n': '\u2066${k['number']}\u2069'}), style: l.cap),
    ]))));
  }
}
