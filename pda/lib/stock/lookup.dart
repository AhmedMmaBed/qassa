import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/catalog.dart';
import '../core/l10n.dart';
import '../core/label.dart';
import '../core/scan.dart';
import '../core/net_none.dart' if (dart.library.io) '../core/net_io.dart';
import '../ui/kit.dart';
import 'transfers.dart' show WriteOffScreen;

/// Scan anything: what it is, what it costs, where it is.
class LookupScreen extends StatefulWidget {
  const LookupScreen({super.key, required this.app, this.labels = false});
  final App app;
  final bool labels;
  @override
  State<LookupScreen> createState() => _LookupScreenState();
}

class _LookupScreenState extends State<LookupScreen> {
  Hit? hit;
  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(tr(widget.labels ? 'labels' : 'lookup'))),
      body: ListView(padding: const EdgeInsets.all(12), children: [
        ProductFinder(app: widget.app, onHit: (h) => setState(() => hit = h)),
        if (hit == null) const SizedBox(height: 60) else ProductView(key: ObjectKey(hit), app: widget.app, hit: hit!),
        if (hit == null) Icon(Icons.qr_code_scanner, size: 96, color: green.withValues(alpha: .25)),
      ]));
}

class ProductView extends StatefulWidget {
  const ProductView({super.key, required this.app, required this.hit});
  final App app;
  final Hit hit;
  @override
  State<ProductView> createState() => _ProductViewState();
}

class _ProductViewState extends State<ProductView> {
  late J p = widget.hit.product;
  List<J>? levels, batches;
  String? price;
  J? serial;
  bool fresh = false;

  @override
  void initState() {
    super.initState();
    price = p['sale_price'] as String?;
    _load();
  }

  Future<void> _load() async {
    final a = widget.app, id = p['id'];
    try {
      final r = await Future.wait([
        a.api.get('/retail/prices/check?branch_id=${a.branchId}&product_id=$id'),
        a.api.get('/stock/levels?product_id=$id&page_size=100'),
        if (a.has('batches') && p['track_batch'] == true) a.api.get('/stock/batches?product_id=$id&page_size=50&branch_id=${a.branchId}'),
      ]);
      if (!mounted) return;
      setState(() {
        price = asJ(r[0])['price'] as String? ?? price;
        levels = asList(asJ(r[1])['results']);
        batches = r.length > 2 ? asList(asJ(r[2])['results']) : null;
        fresh = true;
      });
    } on ApiError catch (e) {
      if (mounted && !e.later) toast(context, errText(e), bad: true);
    }
    if (widget.hit.serial != null && a.has('serials')) {
      try {
        final rows = asList(asJ(await a.api.get('/stock/serials?q=${Uri.encodeQueryComponent(widget.hit.serial!)}'))['results']);
        if (mounted) setState(() => serial = rows.firstOrNull);
      } on ApiError catch (_) {}
    }
  }

  @override
  Widget build(BuildContext context) {
    final a = widget.app, codes = (p['codes'] as List? ?? []);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Card(
          child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(nameOf(p), style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
                Ltr([p['sku'], ...codes.take(3).map((c) => c[0])].where((x) => '${x ?? ''}'.isNotEmpty).join(' · '), style: const TextStyle(color: muted)),
                const SizedBox(height: 10),
                Ltr(price ?? '—', style: const TextStyle(fontSize: 32, fontWeight: FontWeight.w800, color: green)),
                if (price == null) Text(tr('noPrice'), style: const TextStyle(color: amber)),
                const SizedBox(height: 10),
                Row(children: [_Num(tr('onShelf'), '${p['stock'] ?? '—'}'), const SizedBox(width: 24), if (a.warehouses.isNotEmpty) _Num(tr('inStore'), '${p['stored'] ?? '—'}')]),
                if (!fresh && a.catalog.at != null) Text(tr('offlineCopy', {'d': when(a.catalog.at!.toIso8601String())}), style: const TextStyle(color: amber, fontSize: 13)),
              ]))),
      if (serial != null) SerialCard(app: a, row: serial!),
      if (levels != null) ...[
        Title2(tr('whereItIs')),
        if (levels!.isEmpty) const Empty(),
        for (final l in levels!) Card(child: ListTile(dense: true, title: Text('${nameOf(l, 'branch_name')} · ${a.place(l)}'), subtitle: Text(tr('available', {'n': l['available']})), trailing: Text('${l['qty']}', style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)))),
      ],
      if (batches != null && batches!.isNotEmpty) ...[Title2(tr('batches')), for (final b in batches!) BatchCard(app: a, row: b)],
      const SizedBox(height: 10),
      Wrap(spacing: 8, runSpacing: 8, children: [
        OutlinedButton.icon(onPressed: price == null ? null : () => printLabel(context, p, price!), icon: const Icon(Icons.label_outline), label: Text(tr('labels'))),
        if (a.can('inventory.adjust')) OutlinedButton.icon(onPressed: () => go(context, WriteOffScreen(app: a, product: p)), icon: const Icon(Icons.remove_circle_outline), label: Text(tr('writeOff'))),
      ]),
    ]);
  }
}

class _Num extends StatelessWidget {
  const _Num(this.label, this.value);
  final String label, value;
  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [Text(label, style: const TextStyle(color: muted, fontSize: 13)), Ltr(value, style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800))]);
}

Future<LabelSetup> labelSetup() async {
  final raw = (await SharedPreferences.getInstance()).getString('label');
  return raw == null ? const LabelSetup() : LabelSetup.fromJson(asJ(jsonDecode(raw)));
}

Future<void> printLabel(BuildContext context, J p, String price) async {
  final setup = await labelSetup();
  if (!context.mounted) return;
  if (setup.ip.isEmpty) return toast(context, tr('noPrinter'), bad: true);
  var copies = 1000;
  final go = await showDialog<bool>(
      context: context,
      builder: (d) => AlertDialog(
              title: Text(nameOf(p), style: const TextStyle(fontSize: 17)),
              content: QtyField(value: copies, width: 160, label: tr('copies'), onChanged: (v) => copies = v),
              actions: [TextButton(onPressed: () => Navigator.pop(d), child: Text(tr('cancel'))), FilledButton(onPressed: () => Navigator.pop(d, true), child: Text(tr('print')))]));
  if (go != true || !context.mounted) return;
  final codes = p['codes'] as List? ?? [];
  try {
    await sendTo(setup.ip, await labelBytes(nameOf(p), price, codes.isEmpty ? '${p['sku'] ?? ''}' : '${codes.first[0]}', copies ~/ 1000, setup));
    if (context.mounted) toast(context, tr('printed'));
  } catch (_) {
    if (context.mounted) toast(context, errText(ApiError(0, 'printer_unreachable')), bad: true);
  }
}

class BatchCard extends StatelessWidget {
  const BatchCard({super.key, required this.app, required this.row, this.named = false, this.reload});
  final App app;
  final J row;
  final bool named;
  final VoidCallback? reload;
  @override
  Widget build(BuildContext context) {
    final left = row['days_left'] as int?;
    final tone = row['status'] != 'active' || (left != null && left < 0) ? red : left != null && left <= 30 ? amber : muted;
    return Card(
        child: ListTile(
            title: named ? Text(nameOf(row)) : Ltr('${row['number']}'),
            subtitle: Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
              if (named) Ltr('${row['number']}'),
              if (row['expires_on'] != null) Text(tr('expires', {'d': '\u2066${row['expires_on']}\u2069'})),
              if (left != null) Pill(left < 0 ? tr('expiredAgo', {'n': -left}) : tr('daysLeft', {'n': left}), color: tone),
              if (row['status'] != 'active') Pill(tr('held'), color: red),
            ]),
            trailing: Text('${row['qty']}', style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
            onTap: !app.can('inventory.adjust') ? null : () async {
              await go(context, WriteOffScreen(app: app, product: {...row, 'id': row['product_id']}, batch: row, cause: left != null && left < 0 ? 'expired' : 'damaged'));
              reload?.call();
            }));
  }
}

/// What is out of date, what soon will be, and any batch by its number.
class ExpiryScreen extends StatefulWidget {
  const ExpiryScreen({super.key, required this.app});
  final App app;
  @override
  State<ExpiryScreen> createState() => _ExpiryScreenState();
}

class _ExpiryScreenState extends State<ExpiryScreen> {
  String show = 'expired', q = '';
  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(tr('expiry'))),
      body: Paged(
          key: ValueKey('$show$q'),
          header: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            ScanField(hint: tr('findBatch'), onCode: (v) => setState(() { q = v; show = 'stock'; })),
            const SizedBox(height: 8),
            Wrap(spacing: 8, children: [for (final (k, label) in [('expired', 'expired'), ('near', 'near'), ('held', 'held'), ('stock', 'inStock')]) ChoiceChip(label: Text(tr(label)), selected: show == k, onSelected: (_) => setState(() { show = k; q = ''; }))]),
            if (q.isNotEmpty) Align(alignment: AlignmentDirectional.centerStart, child: InputChip(label: Ltr(q), onDeleted: () => setState(() => q = ''))),
          ]),
          load: (n) async => asJ(await widget.app.cget('/stock/batches?branch_id=${widget.app.branchId}&${widget.app.whQuery}&show=$show&days=30&q=${Uri.encodeQueryComponent(q)}&page=$n')),
          row: (_, b, reload) => BatchCard(app: widget.app, row: b, named: true, reload: reload)));
}

class SerialCard extends StatelessWidget {
  const SerialCard({super.key, required this.app, required this.row});
  final App app;
  final J row;
  @override
  Widget build(BuildContext context) => Card(
      child: ListTile(
          title: Ltr('${row['serial']}', style: const TextStyle(fontWeight: FontWeight.w800)),
          subtitle: Text('${nameOf(row)}\n${nameOf(row, 'branch')} · ${app.place(row)}${row['warranty_until'] == null ? '' : '\n${tr(row['in_warranty'] == true ? 'warrantyUntil' : 'warrantyOver', {'d': '\u2066${row['warranty_until']}\u2069'})}'}'),
          isThreeLine: true,
          trailing: Pill(tr('s_${row['status']}'), color: row['status'] == 'in_stock' ? green : muted),
          onTap: () => go(context, SerialScreen(app: app, id: row['id'] as int))));
}

class SerialsScreen extends StatefulWidget {
  const SerialsScreen({super.key, required this.app});
  final App app;
  @override
  State<SerialsScreen> createState() => _SerialsScreenState();
}

class _SerialsScreenState extends State<SerialsScreen> {
  String q = '';
  @override
  Widget build(BuildContext context) => OnScan(
      onCode: (c) => setState(() => q = c),
      child: Scaffold(
          appBar: AppBar(title: Text(tr('serials'))),
          body: Paged(
              key: ValueKey(q),
              header: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [ScanField(hint: tr('findSerial'), onCode: (v) => setState(() => q = v)), if (q.isNotEmpty) InputChip(label: Ltr(q), onDeleted: () => setState(() => q = ''))]),
              load: (n) async => asJ(await widget.app.cget('/stock/serials?q=${Uri.encodeQueryComponent(q)}&page=$n${q.isEmpty ? '&branch_id=${widget.app.branchId}&status=in_stock' : ''}')),
              row: (_, s, _) => SerialCard(app: widget.app, row: s))));
}

class SerialScreen extends StatelessWidget {
  const SerialScreen({super.key, required this.app, required this.id});
  final App app;
  final int id;
  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(tr('serials'))),
      body: Loaded<J>(
          load: () async => asJ(await app.cget('/stock/serials/$id')),
          builder: (_, s, _) => ListView(padding: const EdgeInsets.all(12), children: [
                IgnorePointer(child: SerialCard(app: app, row: s)),
                Title2(tr('movesTitle')),
                for (final m in asList(s['moves'])) ListTile(dense: true, leading: Icon(m['in'] == true ? Icons.south_west : Icons.north_east, color: m['in'] == true ? green : amber), title: Text(tr('k_${m['kind']}')), subtitle: Text('${nameOf(m, 'branch')} · ${app.place(m)}'), trailing: Ltr(when(m['at']))),
              ])));
}
