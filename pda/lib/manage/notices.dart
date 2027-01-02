// The notification centre. The server decides who is told what; opening one goes only to a screen this person is offered anyway.
import 'package:flutter/material.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/l10n.dart';
import '../stock/work.dart';
import '../ui/kit.dart';
import 'approvals.dart';
import 'day.dart';
import 'insights.dart';

class NoticesScreen extends StatefulWidget {
  const NoticesScreen({super.key, required this.app});
  final App app;
  @override
  State<NoticesScreen> createState() => _NoticesScreenState();
}

class _NoticesScreenState extends State<NoticesScreen> {
  int turn = 0;
  App get a => widget.app;

  Future<J> _load(int page) async {
    final r = asJ(await a.api.get('/alerts?page=$page'));
    a.setUnread(r['unread'] as int);
    return r;
  }

  Future<void> _read([List<int>? ids]) async => a.setUnread(asJ(await a.api.post('/alerts/read', {'ids': ?ids}))['unread'] as int);

  /// Where it leads, or null when this person has no such screen here.
  Widget? _target(J n) {
    final kind = '${n['kind']}';
    Widget page(String title, Widget body) => Scaffold(appBar: AppBar(title: Text(title)), body: body);
    if (kind.startsWith('approval.') && a.offers('approvals')) return page(tr('approvals'), ApprovalsScreen(app: a));
    if (kind == 'task.mine' && a.offers('stock_work')) return page(tr('work'), WorkScreen(app: a));
    if (kind == 'stock.low' && a.offers('day')) return page(tr('manage'), DayScreen(app: a, approvals: () {}));
    if (kind == 'day.summary' && a.offers('day')) return page(tr('manage'), DayScreen(app: a, approvals: () {}, start: DateTime.tryParse('${asJ(n['data'])['date']}')));
    if (kind.startsWith('insight.') && a.offers('insights')) return page(tr('insights'), InsightsScreen(app: a, only: kind.substring(8), branch: n['branch_id'] as int?));
    return null;
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(tr('notices')), actions: [
        IconButton(tooltip: tr('readAll'), icon: const Icon(Icons.done_all), onPressed: () async {
          try {
            await _read();
            setState(() => turn++);
          } catch (e) {
            if (context.mounted) toast(context, errText(e), bad: true);
          }
        }),
        IconButton(tooltip: tr('noticeKinds'), icon: const Icon(Icons.tune), onPressed: () async {
          await go(context, NoticeKinds(app: a));
          setState(() => turn++);
        }),
      ]),
      body: Paged(
          key: ValueKey(turn), empty: tr('noNotices'), load: _load,
          row: (context, n, reload) {
            final kind = '${n['kind']}', fresh = n['read'] != true && n['settled'] != true, data = asJ(n['data']);
            final what = '${data['number'] ?? data['count'] ?? data['date'] ?? ''}', target = _target(n);
            return Card(
                child: ListTile(
                    leading: Icon(kind == 'approval.drawer' ? Icons.point_of_sale : kind.startsWith('approval.') ? Icons.rule : kind == 'task.mine' ? Icons.assignment_ind_outlined : kind == 'order.new' ? Icons.local_shipping_outlined : kind == 'stock.low' ? Icons.inventory_2_outlined : kind.startsWith('insight.') ? Icons.lightbulb_outline : Icons.insights,
                        color: !fresh ? muted : n['severity'] == 'urgent' ? red : accent),
                    title: Text(known('n_$kind') ? tr('n_$kind') : kind, style: TextStyle(fontWeight: fresh ? FontWeight.w800 : FontWeight.w500)),
                    subtitle: Text([if (what.isNotEmpty) '\u2066$what\u2069', nameOf(n, 'branch_name'), when(n['created_at'])].where((x) => x.isNotEmpty).join(' · ')),
                    trailing: n['settled'] == true ? Pill(tr('settledTag')) : target == null ? null : const Icon(Icons.chevron_right),
                    onTap: () async {
                      try {
                        if (n['read'] != true) await _read([n['id'] as int]);
                      } on ApiError catch (_) {/* it stays unread; the screen opens all the same */}
                      if (target != null && context.mounted) await go(context, target);
                      reload();
                    }));
          }));
}

class NoticeKinds extends StatelessWidget {
  const NoticeKinds({super.key, required this.app});
  final App app;
  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(tr('noticeKinds'))),
      body: Loaded<J>(
          load: () async => asJ(await app.api.get('/alerts/preferences')),
          builder: (context, d, reload) {
            final muted = ((d['muted'] as List?) ?? []).cast<String>();
            Future<void> save(J body) async {
              try {
                await app.api.patch('/alerts/preferences', body);
                await reload();
              } catch (e) {
                if (context.mounted) toast(context, errText(e), bad: true);
              }
            }
            return ListView(padding: const EdgeInsets.all(12), children: [
              for (final k in (d['kinds'] as List).cast<String>())
                SwitchListTile(title: Text(known('n_$k') ? tr('n_$k') : k), value: !muted.contains(k), onChanged: (on) => save({'muted': on ? (muted.toList()..remove(k)) : [...muted, k]})),
              if (d['push_available'] != true) Padding(padding: const EdgeInsets.all(12), child: Text(tr('pushOff'))),
            ]);
          }));
}
