import 'dart:async';

import 'package:flutter/material.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/count_queue.dart';
import '../core/l10n.dart';
import '../core/qty.dart';
import 'package:kuw1_hardware/kuw1_hardware.dart';
import '../ui/kit.dart';
import 'transfers.dart' show stateColor;

class CountsScreen extends StatelessWidget {
  const CountsScreen({super.key, required this.app});
  final App app;

  Future<void> _new(BuildContext c, VoidCallback reload) async {
    final scope = await showModalBottomSheet<String>(
        context: c,
        builder: (d) => SafeArea(
                child: Column(mainAxisSize: MainAxisSize.min, children: [
              Padding(padding: const EdgeInsets.all(16), child: Text('${tr('newCount')} · ${app.placeName}', style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 17))),
              ListTile(leading: const Icon(Icons.inventory_2_outlined), title: Text(tr('countFull')), onTap: () => Navigator.pop(d, 'full')),
              ListTile(leading: const Icon(Icons.checklist), title: Text(tr('countCycle')), onTap: () => Navigator.pop(d, 'cycle')),
            ])));
    if (scope == null || !c.mounted) return;
    try {
      final r = asJ(await app.api.post('/stock/counts', {'branch_id': app.branchId, 'warehouse_id': app.warehouse, 'scope': scope}));
      if (c.mounted) await go(c, CountScreen(app: app, id: r['id'] as int));
    } catch (e) {
      if (c.mounted) toast(c, errText(e), bad: true);
    }
    reload();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(tr('counts'))),
      body: _Reloading(
          builder: (reload, turn) => Paged(
              key: ValueKey(turn),
              header: Act(label: tr('newCount'), icon: Icons.add, outlined: true, run: () => _new(context, reload)),
              load: (n) async => asJ(await app.cget('/stock/counts?branch_id=${app.branchId}&status=open&page=$n')),
              row: (c, x, again) => Card(
                  child: ListTile(
                      title: Row(children: [Ltr('${x['number']}', style: const TextStyle(fontWeight: FontWeight.w800)), const SizedBox(width: 8), Pill(tr('st_${x['status']}'), color: stateColor(x['status'] == 'review' ? 'requested' : 'approved'))]),
                      subtitle: Text('${app.place(x)} · ${tr('countedOf', {'a': x['counted'], 'b': x['lines']})}'),
                      trailing: const Icon(Icons.chevron_right),
                      onTap: () async {
                        await go(c, CountScreen(app: app, id: x['id'] as int));
                        again();
                      })))));
}

class _Reloading extends StatefulWidget {
  const _Reloading({required this.builder});
  final Widget Function(VoidCallback reload, int turn) builder;
  @override
  State<_Reloading> createState() => _ReloadingState();
}

class _ReloadingState extends State<_Reloading> {
  int turn = 0;
  @override
  Widget build(BuildContext context) => widget.builder(() => setState(() => turn++), turn);
}

class CountScreen extends StatelessWidget {
  const CountScreen({super.key, required this.app, required this.id});
  final App app;
  final int id;
  @override
  Widget build(BuildContext context) => Loaded<J>(load: () async => asJ(await app.cget('/stock/counts/$id?show=counted&page_size=20')), builder: (_, c, _) => _CountForm(app: app, count: c));
}

class _CountForm extends StatefulWidget {
  const _CountForm({required this.app, required this.count});
  final App app;
  final J count;
  @override
  State<_CountForm> createState() => _CountFormState();
}

class _CountFormState extends State<_CountForm> {
  late J c = widget.count;
  late final queue = CountQueue(widget.app.api, c['id'] as int, widget.app.userId);
  late List<J> last = asList(asJ(c['items'])['results']);
  final List<String> refused = [];
  int each = 1000;
  Timer? _again;
  bool get counting => c['status'] == 'counting';

  @override
  void initState() {
    super.initState();
    queue.load().then((_) {
      if (mounted) setState(() {});
      _flush();
    });
    _again = Timer.periodic(const Duration(seconds: 15), (_) => _flush());
  }

  @override
  void dispose() {
    _again?.cancel();
    super.dispose();
  }

  Future<void> _flush() async {
    if (queue.waiting.isEmpty) return;
    try {
      await queue.flush(onLot: (done) {
        if (!mounted) return;
        setState(() {
          for (final d in done) {
            if (d['ok'] == true) {
              final line = asJ(d['line']);
              last.removeWhere((x) => x['id'] == line['id']);
              last.insert(0, line);
            } else {
              final e = asJ(d['entry'] ?? {});
              if (e['batch_number'] != null) batchOf.remove(e['product_id']); // a wrong number is asked for again
              final p = widget.app.catalog.products.where((p) => p['id'] == e['product_id']).firstOrNull;
              refused.insert(0, tr('scanRefused', {'c': '\u2066${e['code'] ?? nameOf(p)}\u2069', 'e': errText(ApiError(422, '${d['code']}', '', asJ(d['details'] ?? {})))}));
            }
          }
        });
      });
      await _head();
    } catch (_) {/* they stay in the queue and go with the next try */}
    if (mounted) setState(() {});
  }

  Future<void> _head() async {
    try {
      final r = asJ(await widget.app.api.get('/stock/counts/${c['id']}?show=counted&page_size=20'));
      if (mounted) setState(() { c = r; last = asList(asJ(r['items'])['results']); });
    } catch (_) {}
  }

  /// The batch being counted, per product: asked for at the first scan and kept until it is taken off.
  final Map<int, (J, String)> batchOf = {};
  bool _asking = false;

  Future<void> _scan(String code) async {
    final hit = widget.app.catalog.find(code);
    if (hit != null && hit.product['track_batch'] == true) {
      if (_asking) return; // a scan while the question is open would go to nobody
      final now = batchOf[hit.product['id']]?.$2;
      if (now == null) return _pick(hit.product, start: times(hit.qty, each));
      return _add(hit.product, times(hit.qty, each), now);
    }
    // the server reads the code itself (cartons, scale labels, serial numbers); an amount goes along only when one was set
    await queue.add(code: code, qty: each == 1000 ? null : qtyText(each));
    if (mounted) setState(() {});
    await _flush();
  }

  Future<void> _add(J p, int qty, String batch) async {
    await queue.add(productId: p['id'] as int, qty: qtyText(qty), batch: batch.isEmpty ? null : batch);
    if (mounted) setState(() {});
    await _flush();
  }

  Future<void> _pick(J p, {int start = 0}) async {
    if (p['track_serial'] == true) return toast(context, tr('scanSerial'));
    _asking = true;
    var batches = <String>[];
    if (p['track_batch'] == true) {
      try {
        final a = widget.app, wh = c['warehouse_id'] ?? 0;
        batches = [for (final b in asList(asJ(await a.cget('/stock/batches?branch_id=${c['branch_id']}&warehouse_id=$wh&product_id=${p['id']}&page_size=50'))['results'])) '${b['number']}'];
      } catch (_) {/* the number can be typed */}
    }
    if (!mounted) return;
    final r = await showDialog<(int, String)>(context: context, builder: (_) => _Amount(product: p, start: start, batches: batches));
    _asking = false;
    if (r == null || r.$1 == 0) return;
    if (r.$2.isNotEmpty) batchOf[p['id'] as int] = (p, r.$2);
    await _add(p, r.$1, r.$2);
  }

  Future<void> _submit() async {
    await _flush();
    if (queue.waiting.isNotEmpty) throw ApiError(0, 'network');
    if (!mounted || !await ask(context, tr('sendCountAsk'))) return;
    final r = asJ(await widget.app.api.post('/stock/counts/${c['id']}/submit', {}));
    if (!mounted) return;
    toast(context, tr('savedN', {'n': r['number']}));
    Navigator.pop(context);
  }

  List<J> found = [];
  @override
  Widget build(BuildContext context) => OnScan2(
      on: counting,
      onCode: _scan,
      child: Scaffold(
          appBar: AppBar(title: Text('${c['number']}')),
          bottomNavigationBar: counting ? SafeArea(child: Padding(padding: const EdgeInsets.all(12), child: Act(label: tr('sendCount'), icon: Icons.check, run: _submit))) : null,
          body: RefreshIndicator(
              onRefresh: _head,
              child: ListView(padding: const EdgeInsets.all(12), children: [
                Text('${nameOf(c, 'branch_name')} · ${widget.app.place(c)}', style: TextStyle(color: muted)),
                const SizedBox(height: 6),
                Text(tr('countedOf', {'a': c['counted'], 'b': c['lines']}), style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 17)),
                const SizedBox(height: 6),
                LinearProgressIndicator(value: (c['lines'] as int) == 0 ? 0 : (c['counted'] as int) / (c['lines'] as int), minHeight: 8, borderRadius: BorderRadius.circular(8)),
                const SizedBox(height: 12),
                if (counting) ...[
                  ScanField(onCode: _scan, onText: (v) => setState(() => found = v.trim().length < 2 ? [] : widget.app.catalog.search(v, max: 12))),
                  for (final p in found) ListTile(dense: true, title: Text(nameOf(p)), subtitle: Ltr('${p['sku']}'), onTap: () { setState(() => found = []); FocusScope.of(context).unfocus(); _pick(p); }),
                  const SizedBox(height: 8),
                  Row(children: [Expanded(child: Text(tr('eachScan'))), QtyField(value: each, onChanged: (q) => setState(() => each = q == 0 ? 1000 : q))]),
                  for (final e in batchOf.entries)
                    Align(alignment: AlignmentDirectional.centerStart, child: InputChip(label: Text('${nameOf(e.value.$1)} · ${tr('batchNo')} \u2066${e.value.$2}\u2069'), onDeleted: () => setState(() => batchOf.remove(e.key)))),
                ] else
                  Align(alignment: AlignmentDirectional.centerStart, child: Pill(tr('st_${c['status']}'))),
                if (queue.waiting.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 8), child: Text(tr('scansWaiting', {'n': queue.waiting.length}), style: TextStyle(color: amber, fontWeight: FontWeight.w700))),
                for (final r in refused.take(5)) Padding(padding: const EdgeInsets.only(top: 6), child: Text(r, style: TextStyle(color: red))),
                Title2(tr('lastScans')),
                if (last.isEmpty) const Empty(),
                for (final l in last)
                  Card(
                      child: ListTile(
                          title: Text(nameOf(l)), subtitle: Ltr('${l['sku']}${'${l['batch']}'.isEmpty ? '' : ' · ${l['batch']}'}'),
                          trailing: Text('${l['counted'] ?? '—'}', style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800)))),
              ]))));
}

class OnScan2 extends StatelessWidget {
  const OnScan2({super.key, required this.on, required this.onCode, required this.child});
  final bool on;
  final void Function(String) onCode;
  final Widget child;
  @override
  Widget build(BuildContext context) => on ? OnScan(onCode: onCode, child: child) : child;
}

class _Amount extends StatefulWidget {
  const _Amount({required this.product, required this.start, required this.batches});
  final J product;
  final int start;
  final List<String> batches;
  @override
  State<_Amount> createState() => _AmountState();
}

class _AmountState extends State<_Amount> {
  late int q = widget.start;
  final batch = TextEditingController();
  bool get tracked => widget.product['track_batch'] == true;

  @override
  void dispose() {
    batch.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
          title: Text(nameOf(widget.product), style: const TextStyle(fontSize: 17)),
          content: SingleChildScrollView(
              child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            QtyField(value: q, width: 160, label: tr('qty'), onChanged: (v) => setState(() => q = v)),
            if (tracked) ...[
              const SizedBox(height: 12),
              Wrap(spacing: 6, children: [for (final b in widget.batches) ChoiceChip(label: Ltr(b), selected: batch.text == b, onSelected: (_) => setState(() => batch.text = b))]),
              const SizedBox(height: 8),
              TextField(controller: batch, textDirection: TextDirection.ltr, decoration: InputDecoration(labelText: tr('batchNo')), onChanged: (_) => setState(() {})),
            ],
          ])),
          actions: [
            TextButton(onPressed: () => Navigator.pop(context), child: Text(tr('cancel'))),
            FilledButton(onPressed: q == 0 || (tracked && batch.text.trim().isEmpty) ? null : () => Navigator.pop(context, (q, batch.text.trim())), child: Text(tr('confirm'))),
          ]);
}
