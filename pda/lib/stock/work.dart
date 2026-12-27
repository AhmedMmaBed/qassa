import 'package:flutter/material.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/l10n.dart';
import '../core/outbox.dart';
import '../ui/kit.dart';
import 'counts.dart';
import 'lookup.dart';
import 'receive.dart';
import 'transfers.dart';

/// The day's work: my tasks on top, then everything this person may do here.
class WorkScreen extends StatelessWidget {
  const WorkScreen({super.key, required this.app});
  final App app;

  @override
  Widget build(BuildContext context) {
    final a = app;
    final tiles = <(String, IconData, Widget)>[
      ('lookup', Icons.qr_code_scanner, LookupScreen(app: a)),
      if (a.can('inventory.purchase')) ('receive', Icons.move_to_inbox, ReceiveScreen(app: a)),
      if (a.has('stocktaking') && a.can('inventory.count')) ('counts', Icons.checklist, CountsScreen(app: a)),
      if (a.has('stock_transfers') && a.can('inventory.view')) ('transfers', Icons.local_shipping_outlined, TransfersScreen(app: a)),
      if (a.has('warehouses') && a.warehouses.isNotEmpty && a.can('inventory.transfer')) ('relocate', Icons.swap_horiz, RelocateScreen(app: a)),
      if (a.can('inventory.adjust')) ('damaged', Icons.remove_circle_outline, WriteOffScreen(app: a)),
      if (a.has('batches')) ('expiry', Icons.event_busy, ExpiryScreen(app: a)),
      if (a.has('serials')) ('serials', Icons.pin_outlined, SerialsScreen(app: a)),
      ('labels', Icons.label_outline, LookupScreen(app: a, labels: true)),
    ];
    return Paged(
        key: ValueKey('${a.branchId}/${a.warehouse}'),
        empty: tr('noTasks'),
        header: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          GridView.extent(
              maxCrossAxisExtent: 190, childAspectRatio: 2.3, mainAxisSpacing: 8, crossAxisSpacing: 8, shrinkWrap: true, physics: const NeverScrollableScrollPhysics(),
              children: [
                for (final (key, icon, screen) in tiles)
                  Material(
                      color: Colors.white,
                      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12), side: const BorderSide(color: Color(0xFFDDE5E0))),
                      clipBehavior: Clip.antiAlias,
                      child: InkWell(
                          onTap: () => go(context, screen),
                          child: Padding(padding: const EdgeInsets.all(12), child: Row(children: [Icon(icon, color: green, size: 28), const SizedBox(width: 10), Expanded(child: Text(tr(key), style: const TextStyle(fontWeight: FontWeight.w700, height: 1.3)))])))),
              ]),
          Title2(tr('tasks')),
        ]),
        load: (n) async => asJ(await a.cget('/stock/tasks?branch_id=${a.branchId}&page=$n')),
        row: (c, t, reload) => TaskCard(app: a, task: t, reload: reload));
  }
}

class TaskCard extends StatelessWidget {
  const TaskCard({super.key, required this.app, required this.task, required this.reload});
  final App app;
  final J task;
  final VoidCallback reload;

  Widget? get _screen {
    if (task['count_id'] != null && app.can('inventory.count')) return CountScreen(app: app, id: task['count_id'] as int);
    if (task['order_id'] != null && app.can('inventory.purchase')) return OrderReceipt(app: app, id: task['order_id'] as int);
    if (task['transfer_id'] != null) return TransferScreen(app: app, id: task['transfer_id'] as int);
    return null;
  }

  @override
  Widget build(BuildContext context) {
    final t = task, late = t['late'] == true, screen = _screen;
    return Card(
        child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(children: [Expanded(child: Text('${t['title']}', style: const TextStyle(fontWeight: FontWeight.w800))), Pill(tr('task_${t['kind']}'), color: green)]),
              const SizedBox(height: 4),
              Text([app.place(t), if (t['due_on'] != null) tr('dueOn', {'d': '\u2066${t['due_on']}\u2069'})].join(' · '), style: TextStyle(color: late ? red : muted)),
              if ('${t['note']}'.isNotEmpty) Text('${t['note']}'),
              const SizedBox(height: 8),
              Wrap(spacing: 8, children: [
                if (screen != null) FilledButton(onPressed: () async { await go(context, screen); reload(); }, child: Text(tr('openDoc', {'n': '\u2066${t['document']}\u2069'}))),
                Act(label: tr('finish'), icon: Icons.check, outlined: true, run: () async {
                  final note = await askText(context, '${t['title']}', yes: tr('finish'), must: false);
                  if (note == null) return;
                  final s = await app.outbox.submit('/stock/tasks/${t['id']}/done', {'result': note}, '${tr('task_${t['kind']}')} · ${t['title']}');
                  if (context.mounted) told(context, s);
                  reload();
                }),
              ]),
            ])));
  }
}

/// What this device still holds, and what this person did.
class HistoryScreen extends StatefulWidget {
  const HistoryScreen({super.key, required this.app});
  final App app;
  @override
  State<HistoryScreen> createState() => _HistoryScreenState();
}

class _HistoryScreenState extends State<HistoryScreen> {
  bool all = false;
  @override
  Widget build(BuildContext context) {
    final a = widget.app;
    final head = Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: SegmentedButton<bool>(segments: [ButtonSegment(value: false, label: Text(tr('device'))), ButtonSegment(value: true, label: Text(tr('mine')))], selected: {all}, onSelectionChanged: (v) => setState(() => all = v.first)));
    if (all) {
      return Paged(
          header: head,
          load: (n) async => asJ(await a.cget('/stock/my-moves?page=$n')),
          row: (_, m, _) => Card(
              child: ListTile(
                  title: Text(nameOf(m)), subtitle: Text('${tr('k_${m['kind']}')} · ${nameOf(m, 'branch_name')} · ${a.place(m)}\n${when(m['at'])}${'${m['reason']}'.isEmpty ? '' : ' · ${m['reason']}'}'),
                  isThreeLine: true, trailing: Ltr('${'${m['qty']}'.startsWith('-') ? '' : '+'}${m['qty']}', style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w800)))));
    }
    return ListenableBuilder(
        listenable: a.outbox,
        builder: (context, _) {
          final jobs = a.outbox.mine.toList().reversed.toList()..sort((x, y) => x.state.index == y.state.index ? 0 : x.state == JobState.done ? 1 : y.state == JobState.done ? -1 : 0);
          return ListView(padding: const EdgeInsets.all(12), children: [
            head,
            if (a.outbox.waiting > 0) Act(label: '${tr('sendNow')} (${a.outbox.waiting})', icon: Icons.sync, outlined: true, run: a.outbox.flush),
            if (a.outbox.others > 0) Padding(padding: const EdgeInsets.all(8), child: Text(tr('othersLeft', {'n': a.outbox.others}), style: const TextStyle(color: amber))),
            if (jobs.isEmpty) const Empty(),
            for (final j in jobs) _JobCard(app: a, job: j),
          ]);
        });
  }
}

class _JobCard extends StatelessWidget {
  const _JobCard({required this.app, required this.job});
  final App app;
  final Job job;
  @override
  Widget build(BuildContext context) => Card(
      child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Icon(switch (job.state) { JobState.done => Icons.check_circle, JobState.failed => Icons.error, _ => Icons.schedule }, color: switch (job.state) { JobState.done => green, JobState.failed => red, _ => amber }),
              const SizedBox(width: 8),
              Expanded(child: Text(job.title, style: const TextStyle(fontWeight: FontWeight.w700))),
            ]),
            Text('${when(job.at.toUtc().toIso8601String())}${job.result == null ? '' : ' · \u2066${job.result}\u2069'}', style: const TextStyle(color: muted, fontSize: 13)),
            if (job.state == JobState.failed) ...[
              Text(errText(ApiError(422, job.error ?? 'unknown', '', job.details)), style: const TextStyle(color: red)),
              Wrap(spacing: 8, children: [
                TextButton(onPressed: () => app.outbox.retry(job), child: Text(tr('retry'))),
                TextButton(
                    onPressed: () async {
                      if (await ask(context, tr('discardAsk'), yes: tr('discard'), danger: true)) await app.outbox.discard(job);
                    },
                    child: Text(tr('discard'), style: const TextStyle(color: red))),
              ]),
            ],
          ])));
}
