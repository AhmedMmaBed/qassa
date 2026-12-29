import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api.dart';
import '../l10n.dart';
import '../main.dart';
import '../theme.dart';
import '../ui.dart';

/// True when a server amount is more than nothing. Amounts stay the server's text: no sums are made here.
bool some(Object? amount) => amount is String && !amount.startsWith('-') && RegExp('[1-9]').hasMatch(amount);

/// Past invoices, newest first, with what is still owed on each and its rating.
class VisitsList extends StatefulWidget {
  const VisitsList({super.key, required this.c, required this.again});
  final AppController c;
  final int again;
  @override
  State<VisitsList> createState() => _VisitsListState();
}

class _VisitsListState extends State<VisitsList> {
  List<Json> items = [];
  int? next;
  bool more = false;

  Future<int> first() async {
    final r = await widget.c.api.visits();
    items = [for (final v in r['items'] as List) v as Json];
    next = r['next'] as int?;
    return 0;
  }

  Future<void> older() async {
    if (more || next == null) return;
    final from = next;
    setState(() => more = true);
    final messenger = ScaffoldMessenger.of(context);
    try {
      final r = await widget.c.api.visits(from);
      if (mounted && next == from) setState(() { items = [...items, for (final v in r['items'] as List) v as Json]; next = r['next'] as int?; });
    } on ApiError catch (e) {
      messenger.showSnackBar(SnackBar(content: Text(widget.c.t(errKey(e.code)))));
    } finally {
      if (mounted) setState(() => more = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.c;
    final t = c.t;
    return Loads<int>(lang: c.lang, again: widget.again, load: first, builder: (context, _, reload) => [
      if (items.isEmpty) Empty(t('no_visits')),
      for (final v in items) VisitCard(c: c, v: v, onRated: reload),
      if (next != null) Center(child: OutlinedButton(key: const Key('older'), onPressed: more ? null : older, child: Text(t('older')))),
    ]);
  }
}

class VisitCard extends StatelessWidget {
  const VisitCard({super.key, required this.c, required this.v, required this.onRated});
  final AppController c;
  final Json v;
  final VoidCallback onRated;
  @override
  Widget build(BuildContext context) {
    final t = c.t;
    final l = Look.of(context);
    final lines = [for (final x in v['lines'] as List) x as Json];
    Widget row(String a, String b, {Color? color}) => Padding(padding: const EdgeInsets.symmetric(vertical: 3), child: Row(children: [
          Expanded(child: Text(a, style: TextStyle(fontSize: 13, color: color))), const SizedBox(width: 10), Text(b, style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: color))]));
    return Padding(padding: const EdgeInsets.only(bottom: 8), child: Card(clipBehavior: Clip.antiAlias, child: Theme(
      data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
      child: ExpansionTile(
        tilePadding: const EdgeInsets.symmetric(horizontal: 12), childrenPadding: const EdgeInsets.fromLTRB(12, 0, 12, 12), iconColor: l.muted, collapsedIconColor: l.muted,
        title: Text(lines.map((x) => nameIn(c.lang, x)).join('، '), maxLines: 2, overflow: TextOverflow.ellipsis, style: TextStyle(fontWeight: FontWeight.w700, fontSize: 14, color: l.ink)),
        subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('${dayOf(v['date'] as String)} · ${nameIn(c.lang, v, 'branch')}', style: l.cap),
          Text(kwd(v['total'] as String, c.lang), style: TextStyle(fontWeight: FontWeight.w700, color: l.link)),
          if (some(v['owed'])) Text(t('left_to_pay', {'amount': kwd(v['owed'] as String, c.lang)}), style: TextStyle(fontSize: 12, color: l.bad, fontWeight: FontWeight.w600)),
          if (v['rating'] != null) Semantics(label: t('rated', {'n': '${v['rating']}'}), child: ExcludeSemantics(child: Row(children: [
            for (var i = 1; i <= 5; i++) Icon(i <= (v['rating'] as int) ? Icons.star_rounded : Icons.star_outline_rounded, size: 16, color: l.link)]))),
          if (v['can_rate'] == true) TextButton(key: Key('rate_${v['id']}'), style: TextButton.styleFrom(foregroundColor: l.link, padding: EdgeInsets.zero),
              onPressed: () async { if (await rateVisit(context, c, v['id'] as int)) onRated(); }, child: Text(t('rate'))),
        ]),
        children: [
          for (final x in lines) row(x['qty'] == '1' ? nameIn(c.lang, x) : '${nameIn(c.lang, x)} × ${x['qty']}', kwd(x['total'] as String, c.lang)),
          if (some(v['returned'])) row(t('returned'), kwd(v['returned'] as String, c.lang), color: l.bad),
          if ((v['points_redeemed'] as int) > 0) row(t('points_used'), '${v['points_redeemed']}'),
          row(t('invoice_no'), '\u2066${v['number']}\u2069', color: l.muted),
        ],
      ))));
  }
}

/// Five stars and a comment, once for each visit. True when it was sent.
Future<bool> rateVisit(BuildContext context, AppController c, int visit) async =>
    await showModalBottomSheet<bool>(context: context, isScrollControlled: true, builder: (_) => _RateSheet(c: c, visit: visit)) ?? false;

class _RateSheet extends StatefulWidget {
  const _RateSheet({required this.c, required this.visit});
  final AppController c;
  final int visit;
  @override
  State<_RateSheet> createState() => _RateSheetState();
}

class _RateSheetState extends State<_RateSheet> {
  final comment = TextEditingController();
  int stars = 0;
  bool busy = false;
  String? error, review;   // review: the company's public review page, after a good rating; '' when it has none

  @override
  void dispose() {
    comment.dispose();
    super.dispose();
  }

  Future<void> send() async {
    setState(() { busy = true; error = null; });
    try {
      final r = await widget.c.api.rate(widget.visit, stars, comment.text.trim());
      widget.c.loadNotices();
      if (mounted) setState(() => review = r['review_url'] as String);
    } on ApiError catch (e) {
      if (mounted) setState(() => error = errKey(e.code));
    }
    if (mounted) setState(() => busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final t = widget.c.t;
    final l = Look.of(context);
    return PopScope(canPop: review == null && !busy, onPopInvokedWithResult: (did, _) { if (!did && review != null) Navigator.of(context).pop(true); },
      child: SingleChildScrollView(padding: EdgeInsets.fromLTRB(20, 0, 20, 20 + MediaQuery.viewInsetsOf(context).bottom + MediaQuery.paddingOf(context).bottom), child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch, children: review != null ? [
          Icon(Icons.check_circle_outline, size: 48, color: l.link),
          const SizedBox(height: 8),
          Text(t('thanks'), textAlign: TextAlign.center, style: title18),
          const SizedBox(height: 16),
          if (review!.startsWith('https://')) ...[
            FilledButton(onPressed: () => launchUrl(Uri.parse(review!), mode: LaunchMode.externalApplication), child: Text(t('review_public'))),
            const SizedBox(height: 8),
          ],
          OutlinedButton(key: const Key('rate_done'), style: OutlinedButton.styleFrom(minimumSize: const Size(0, 48)), onPressed: () => Navigator.of(context).pop(true), child: Text(t('done'))),
        ] : [
          Text(t('rate_title'), textAlign: TextAlign.center, style: title18),
          const SizedBox(height: 10),
          Row(mainAxisAlignment: MainAxisAlignment.center, children: [
            for (var i = 1; i <= 5; i++) IconButton(key: Key('star$i'), iconSize: 38, color: l.link, tooltip: t('stars', {'n': '$i'}), isSelected: i <= stars,
                onPressed: busy ? null : () => setState(() => stars = i), icon: Icon(i <= stars ? Icons.star_rounded : Icons.star_outline_rounded)),
          ]),
          const SizedBox(height: 10),
          TextField(controller: comment, maxLength: 500, minLines: 2, maxLines: 4, decoration: InputDecoration(hintText: t('rate_comment'))),
          if (error != null) Notice(t(error!), bad: true),
          FilledButton(key: const Key('rate_send'), onPressed: busy || stars == 0 ? null : send, child: Text(t('send'))),
        ])));
  }
}
