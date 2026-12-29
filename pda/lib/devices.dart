import 'package:flutter/material.dart';

import 'core/api.dart';
import 'core/app.dart';
import 'core/l10n.dart';
import 'ui/kit.dart';

/// Where this person is signed in with the app, and signing a lost one out.
class DevicesScreen extends StatelessWidget {
  const DevicesScreen({super.key, required this.app});
  final App app;
  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(tr('devices'), style: const TextStyle(fontSize: 17))),
      body: Loaded<List<J>>(
          load: () async => asList(asJ(await app.api.get('/auth/app-devices'))['devices']),
          builder: (context, rows, reload) => RefreshIndicator(
              onRefresh: reload,
              child: ListView(padding: const EdgeInsets.all(12), physics: const AlwaysScrollableScrollPhysics(), children: [
                if (rows.isEmpty) const Empty(),
                for (final d in rows)
                  Card(
                      child: Padding(
                          padding: const EdgeInsets.all(14),
                          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                            Row(children: [
                              Icon(d['platform'] == 'ios' ? Icons.phone_iphone : Icons.phone_android, color: accent),
                              const SizedBox(width: 10),
                              Expanded(child: Text('${d['name']}'.isEmpty ? (d['platform'] == 'ios' ? 'iPhone / iPad' : tr('phone')) : '\u2066${d['name']}\u2069', style: const TextStyle(fontWeight: FontWeight.w800))),
                              if (d['current'] == true) Pill(tr('thisDevice'), color: good) else if (d['signed_in'] != true) Pill(tr('signedOutTag')),
                            ]),
                            const SizedBox(height: 4),
                            Text([tr('lastSeen', {'d': when(d['last_seen_at'])}), if ('${d['app_version']}'.isNotEmpty) '${tr('version')} \u2066${d['app_version']}\u2069'].join(' · '), style: TextStyle(color: muted, fontSize: 13)),
                            if (d['current'] != true && d['signed_in'] == true)
                              Align(
                                  alignment: AlignmentDirectional.centerEnd,
                                  child: Act(label: tr('signOutThere'), outlined: true, danger: true, run: () async {
                                    if (!await ask(context, tr('signOutAsk'), yes: tr('signOutThere'), danger: true)) return;
                                    await app.api.delete('/auth/app-devices/${d['id']}');
                                    await reload();
                                  })),
                          ]))),
                Padding(padding: const EdgeInsets.all(8), child: Text(tr('devicesNote'), style: TextStyle(color: muted, fontSize: 13))),
                if (rows.where((d) => d['signed_in'] == true && d['current'] != true).length > 1)
                  Act(label: tr('signOutOthers'), icon: Icons.logout, outlined: true, danger: true, run: () async {
                    if (!await ask(context, tr('signOutAsk'), yes: tr('signOutOthers'), danger: true)) return;
                    await app.api.delete('/auth/app-devices');
                    await reload();
                  }),
              ]))));
}
