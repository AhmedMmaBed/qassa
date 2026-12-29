// What this device still holds, and what became of what it sent. Nothing can be deleted from here.
import 'package:flutter/material.dart';
import 'package:kuw1_ui/kuw1_ui.dart';

import '../l10n.dart';
import '../receipts.dart' show when;
import '../retail/money.dart';
import '../state.dart';

class SyncScreen extends StatefulWidget {
  const SyncScreen({super.key, required this.app});
  final AppState app;
  @override
  State<SyncScreen> createState() => _SyncScreenState();
}

class _SyncScreenState extends State<SyncScreen> {
  AppState get a => widget.app;
  List<J> waiting = [], refused = [], held = [];
  String? pricesAt;
  bool busy = false;

  @override
  void initState() {
    super.initState();
    seen = (a.pending, a.lastSync);
    a.addListener(changed);
    load();
  }

  @override
  void dispose() {
    a.removeListener(changed);
    super.dispose();
  }

  (int, DateTime?)? seen;

  /// Receipts were kept or sent in the background: the lists follow.
  void changed() {
    final now = (a.pending, a.lastSync);
    if (now == seen) return;
    seen = now;
    load();
  }

  Future<void> load() async {
    final q = await a.store.queue(), f = await a.store.failed(), shop = a.isShop && a.branch?['id'] != null ? await a.snapshots.load(a.branch!['id'] as int) : null;
    if (!mounted) return;
    setState(() { waiting = q; refused = f; pricesAt = shop?.bundle['generated_at'] as String?; });
    if (a.offline || !a.can('pos.invoices.view')) return;
    try {
      final r = [for (final s in ['conflict', 'review']) ...asList(await a.api.get('/pos/offline/sales?status=$s'))];
      if (mounted) setState(() => held = r);
    } catch (_) {/* what is on this device is shown all the same */}
  }

  Future<void> run(Future<void> Function() f) async {
    setState(() => busy = true);
    await f();
    await load();
    if (mounted) setState(() => busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final tone = Tones.of(context);
    Widget head(String t, int n, [String? help]) => Padding(padding: const EdgeInsets.only(top: 18, bottom: 4), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('$t ($n)', style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800)), if (help != null) Text(help, style: TextStyle(color: tone.muted, fontSize: 13))]));
    Widget row(IconData i, Color c, String ref, String? at, Object? total, [String? why]) => Card(child: ListTile(leading: Icon(i, color: c), title: Text(ref, textDirection: TextDirection.ltr, textAlign: isAr ? TextAlign.right : TextAlign.left), subtitle: Text([when(at), ?why].join('\n')),
        trailing: total == null ? null : Text(show(total), textDirection: TextDirection.ltr, style: const TextStyle(fontWeight: FontWeight.w800))));
    String ref(J x) => 'OFF-${x['device_id']}-${(x['payload'] as Map)['seq']}';
    return Scaffold(
        appBar: AppBar(title: Text(tr('sync'))),
        body: ListenableBuilder(listenable: a, builder: (context, _) => RefreshIndicator(
            onRefresh: load,
            child: Center(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 720), child: ListView(padding: const EdgeInsets.all(16), children: [
              Card(child: ListTile(
                  leading: Icon(a.offline ? Icons.cloud_off : Icons.cloud_done_outlined, color: a.offline ? tone.warn : tone.good),
                  title: Text(tr(a.offline ? 'noInternet' : 'online'), style: const TextStyle(fontWeight: FontWeight.w800)),
                  subtitle: Text([
                    if (a.lastSync != null) '${tr('lastSync')}: ${when(a.lastSync!.toUtc().toIso8601String())}',
                    if (a.isShop) pricesAt == null ? tr('noPrices') : '${tr('pricesAt')} ${when(pricesAt)}',
                    if (a.api.device == null) tr('tabletNotRegistered'),
                    if (a.syncError != null) errText(a.syncError!),
                  ].join('\n')))),
              const SizedBox(height: 8),
              FilledButton.icon(onPressed: busy ? null : () => run(a.syncNow), icon: const Icon(Icons.sync), label: Text(tr('sendNow'))),
              if (waiting.isEmpty && refused.isEmpty && held.isEmpty) Notice(text: tr('allSent')),
              if (waiting.isNotEmpty) head(tr('waiting'), waiting.length),
              for (final x in waiting) row(Icons.schedule, tone.warn, ref(x), (x['payload'] as Map)['created_at'] as String?, (x['payload'] as Map)['total']),
              if (refused.isNotEmpty) ...[
                head(tr('refused'), refused.length, tr('refusedHelp')),
                for (final x in refused)
                  if (x['payload'] == null) row(Icons.error_outline, tone.bad, '${x['uuid']}'.split('-').first, null, null, '${errText('${x['rejected']}')}\n${tr('numberOnly')}')
                  else row(Icons.error_outline, tone.bad, ref(x), (x['payload'] as Map)['created_at'] as String?, (x['payload'] as Map)['total'], errText('${x['rejected']}')),
                if (refused.any((x) => x['payload'] != null)) OutlinedButton.icon(onPressed: busy || a.offline ? null : () => run(a.retryFailed), icon: const Icon(Icons.refresh), label: Text(tr('retryRefused'))),
              ],
              if (held.isNotEmpty) ...[
                head(tr('onServer'), held.length, tr('onServerHelp')),
                for (final x in held) row(Icons.rule, tone.warn, '${x['ref']}', x['created_at'] as String?, x['total'], [tr('status_${x['status']}'), if ('${x['error'] ?? ''}'.isNotEmpty) errText('${x['error']}'), if (x['invoice_number'] != null) '${x['invoice_number']}'].join(' · ')),
              ],
            ]))))));
  }
}
