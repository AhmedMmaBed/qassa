import 'package:flutter/material.dart';

import '../api.dart';
import '../main.dart';
import '../theme.dart';
import '../ui.dart';
import 'shell.dart';

/// What the customer should know now. A touch closes the page and gives the notice back, to be opened where it belongs.
class NoticesPage extends StatefulWidget {
  const NoticesPage({super.key, required this.c});
  final AppController c;
  @override
  State<NoticesPage> createState() => _NoticesPageState();
}

class _NoticesPageState extends State<NoticesPage> {
  late final fresh = {for (final n in widget.c.notices) if (!widget.c.seen.contains(n['key'])) n['key']};   // stay marked while the page is open

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => widget.c.markSeen());
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.c;
    final l = Look.of(context);
    return Scaffold(
      appBar: AppBar(title: Text(c.t('notices'))),
      body: ListView(padding: const EdgeInsets.all(14), children: [
        if (c.notices.isEmpty) Empty(c.t('no_notices')),
        for (final n in c.notices) if (noticeText(c, n) case (final icon, final title, final body)) SCard(
          onTap: () => Navigator.pop(context, n), leading: Dot(icon),
          child: Row(children: [
            Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [Text(title, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 14)), Text(body, style: l.cap)])),
            if (fresh.contains(n['key'])) Container(width: 9, height: 9, decoration: BoxDecoration(color: l.accent, shape: BoxShape.circle)),
          ])),
      ]),
    );
  }
}

/// Icon, title and one line. Null for a kind this version does not know: a newer server may send more.
(IconData, String, String)? noticeText(AppController c, Json n) {
  final on = n['on'] is String ? dayOf(n['on'] as String) : '';
  (IconData, String, String) say(IconData i, [Map<String, String> a = const {}]) => (i, c.t('n_${n['kind']}', a), c.t('n_${n['kind']}_body', a));
  return switch (n['kind']) {
    'booking' => say(Icons.event_available_outlined, {'when': whenLabel(c, n['at'] as String)}),
    'reward' => say(Icons.redeem_outlined, {'name': nameIn(c.lang, n), 'reward': (n['reward'] as String).isEmpty ? c.t('reward') : n['reward'] as String}),
    'package_ending' => say(Icons.hourglass_bottom_rounded, {'name': nameIn(c.lang, n), 'n': '${n['n']}', 'on': on}),
    'gift_ending' => say(Icons.card_giftcard, {'last4': n['last4'] as String, 'on': on}),
    'points_gift' => say(Icons.star_outline_rounded, {'n': '${n['n']}'}),
    'coupon' => say(Icons.local_offer_outlined, {'code': n['code'] as String, 'on': on}),
    'rate' => say(Icons.star_half_rounded, {'on': on}),
    _ => null,
  };
}
