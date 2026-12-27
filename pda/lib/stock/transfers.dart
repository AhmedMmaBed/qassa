import 'package:flutter/material.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/l10n.dart';
import '../core/qty.dart';
import '../ui/kit.dart';
import 'basket.dart';
import 'receive.dart' show PlaceLine;

String sideText(J s) => '${nameOf(s, 'branch_name')} · ${'${s['place']}'.isEmpty ? tr('floor') : s['place']}';
Color stateColor(String s) => switch (s) { 'done' => green, 'cancelled' => muted, 'review' => red, _ => amber };

class TransfersScreen extends StatelessWidget {
  const TransfersScreen({super.key, required this.app});
  final App app;
  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(tr('transfers'))),
      floatingActionButton: app.can('inventory.transfer') ? FloatingActionButton.extended(onPressed: () => go(context, NewTransfer(app: app)), icon: const Icon(Icons.add), label: Text(tr('newTransfer'))) : null,
      body: Paged(
          load: (n) async => asJ(await app.cget('/stock/transfers?branch_id=${app.branchId}&status=open&page=$n')),
          row: (c, t, reload) => Card(
              child: ListTile(
                  title: Row(children: [Ltr('${t['number']}', style: const TextStyle(fontWeight: FontWeight.w800)), const SizedBox(width: 8), Pill(tr('st_${t['status']}'), color: stateColor('${t['status']}'))]),
                  subtitle: Text('${sideText(asJ(t['from']))}  ←  ${sideText(asJ(t['to']))}\n${tr('itemsN', {'n': (t['lines'] as List).length})}'.replaceAll('←', isAr ? '←' : '→')),
                  isThreeLine: true,
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () async {
                    await go(c, TransferScreen(app: app, id: t['id'] as int));
                    reload();
                  }))));
}

class TransferScreen extends StatelessWidget {
  const TransferScreen({super.key, required this.app, required this.id});
  final App app;
  final int id;
  @override
  Widget build(BuildContext context) => Loaded<J>(load: () async => asJ(await app.cget('/stock/transfers/$id')), builder: (_, t, _) => _TransferForm(app: app, t: t));
}

class _TransferForm extends StatefulWidget {
  const _TransferForm({required this.app, required this.t});
  final App app;
  final J t;
  @override
  State<_TransferForm> createState() => _TransferFormState();
}

class _TransferFormState extends State<_TransferForm> {
  late final J t = widget.t;
  late final String status = '${t['status']}';
  late final bool sending = status == 'approved', taking = status == 'sent';
  late final basket = Basket(document: true, lines: [
    for (final l in asList(t['lines']))
      if ((milli('${l[sending ? 'approved' : taking ? 'sent' : 'qty']}') ?? 0) > 0) Line(l, id: l['id'] as int, max: milli('${l[sending ? 'approved' : taking ? 'sent' : 'qty']}'), info: tr(sending || taking ? 'leftN' : 'orderedN', {'n': l[sending ? 'approved' : taking ? 'sent' : 'qty']}))
  ]);

  late final path = '/stock/transfers/${t['id']}/${sending ? 'send' : 'receive'}';
  bool get _held => widget.app.outbox.holds(path);

  bool get _mine {
    final a = widget.app, side = asJ(t[sending ? 'from' : 'to']);
    return a.can('inventory.transfer') && side['mine'] == true && (a.places.isEmpty || a.places.contains(side['warehouse_id'] ?? 0));
  }

  void _all() {
    for (final l in basket.lines.where((l) => !l.pieces)) {
      l.qty = l.max!;
    }
    basket.changed();
  }

  Future<void> _go() async {
    final short = basket.lines.any((l) => l.qty < l.max!);
    if (taking && short && !await ask(context, tr('shortWarn'))) return;
    // every line goes along, a zero too: a line left out would mean "all of it"
    final s = await widget.app.outbox.submit(path, {'lines': [for (final l in basket.lines) basket.body(l)]}, '${tr(sending ? 'dispatch' : 'takeIn')} ${t['number']}');
    if (!mounted) return;
    told(context, s);
    Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    final head = [
      Row(children: [Pill(tr('st_$status'), color: stateColor(status))]),
      const SizedBox(height: 6),
      Text('${tr('from')}: ${sideText(asJ(t['from']))}'),
      Text('${tr('to')}: ${sideText(asJ(t['to']))}'),
      if ('${t['note']}'.isNotEmpty) Text('${t['note']}', style: const TextStyle(color: muted)),
      if ((sending || taking) && _held) Text(tr('holdsDoc'), style: const TextStyle(color: red)),
      const SizedBox(height: 8),
    ];
    if (!(sending || taking) || !_mine) {
      return Scaffold(
          appBar: AppBar(title: Text('${t['number']}')),
          body: ListView(padding: const EdgeInsets.all(12), children: [
            ...head,
            for (final l in asList(t['lines'])) Card(child: ListTile(title: Text(nameOf(l)), subtitle: Ltr('${l['sku']}'), trailing: Text('${l['qty']}', style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)))),
            if (sending || taking) Empty(tr('awayPlace')),
          ]));
    }
    return BasketPage(
        title: '${t['number']}',
        basket: basket,
        action: () => Act(label: tr(sending ? 'dispatch' : 'takeIn'), icon: sending ? Icons.local_shipping_outlined : Icons.move_to_inbox, enabled: !_held && basket.touched && !basket.over, run: _go),
        children: () => [...head, BasketView(app: widget.app, basket: basket), OutlinedButton(onPressed: _all, child: Text(tr('everything')))]);
  }
}

/// Ask another place for goods, or offer them: either end may be this place.
class NewTransfer extends StatefulWidget {
  const NewTransfer({super.key, required this.app});
  final App app;
  @override
  State<NewTransfer> createState() => _NewTransferState();
}

class _NewTransferState extends State<NewTransfer> {
  final basket = Basket();
  final note = TextEditingController();
  List<J> places = [];
  int? other;
  bool bring = true; // towards this place

  @override
  void initState() {
    super.initState();
    widget.app.cget('/stock/places').then((v) {
      if (!mounted) return;
      final a = widget.app;
      setState(() => places = asList(v).where((p) => !(p['branch_id'] == a.branchId && p['warehouse_id'] == a.warehouse)).toList());
    }, onError: (Object e) {
      if (mounted) toast(context, errText(e), bad: true);
    });
  }

  Future<void> _send() async {
    final a = widget.app, p = places[other!];
    final here = (a.branchId, a.warehouse), there = (p['branch_id'] as int, p['warehouse_id'] as int?);
    final (from, to) = bring ? (there, here) : (here, there);
    final s = await a.outbox.submit('/stock/transfers', {
      'from_branch_id': from.$1, 'from_warehouse_id': from.$2, 'to_branch_id': to.$1, 'to_warehouse_id': to.$2, 'note': note.text.trim(),
      'lines': [for (final l in basket.used) {'product_id': l.productId, 'qty': qtyText(l.qty)}],
    }, tr('newTransfer'));
    if (!mounted) return;
    told(context, s);
    Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) => BasketPage(
      title: tr('newTransfer'),
      basket: basket,
      action: () => Act(label: tr('newTransfer'), icon: Icons.send, enabled: other != null && basket.touched, run: _send),
      children: () => [
        SegmentedButton<bool>(segments: [ButtonSegment(value: true, label: Text(tr('from'))), ButtonSegment(value: false, label: Text(tr('to')))], selected: {bring}, onSelectionChanged: (v) => setState(() => bring = v.first)),
        const SizedBox(height: 8),
        DropdownButtonFormField<int>(
            initialValue: other, isExpanded: true, decoration: InputDecoration(labelText: tr('otherPlace')),
            items: [for (final (i, p) in places.indexed) DropdownMenuItem(value: i, child: Text('${nameOf(p, 'branch_name')} · ${p['kind'] == 'floor' ? tr('floor') : p['name']}', overflow: TextOverflow.ellipsis))],
            onChanged: (v) => setState(() => other = v)),
        const SizedBox(height: 8),
        _Wanted(app: widget.app, basket: basket),
        const SizedBox(height: 8),
        TextField(controller: note, maxLength: 300, decoration: InputDecoration(labelText: tr('note'))),
      ]);
}

/// Asking needs amounts only; which pieces go is decided when they are sent.
class _Wanted extends StatelessWidget {
  const _Wanted({required this.app, required this.basket});
  final App app;
  final Basket basket;
  @override
  Widget build(BuildContext context) => ListenableBuilder(
      listenable: basket,
      builder: (context, _) => Column(children: [
            ProductFinder(app: app, onHit: (h) {
              final l = basket.lines.where((l) => l.productId == h.product['id']).firstOrNull;
              if (l == null) basket.lines.insert(0, Line({...h.product, 'track_serial': false}, qty: h.qty));
              l == null ? basket.changed() : basket.setQty(l, l.qty + h.qty);
            }),
            for (final l in basket.lines)
              Card(
                  child: ListTile(
                      title: Text(nameOf(l.product)), subtitle: Ltr('${l.product['sku']}'),
                      trailing: Row(mainAxisSize: MainAxisSize.min, children: [QtyField(value: l.qty, onChanged: (q) => basket.setQty(l, q)), IconButton(icon: const Icon(Icons.close), onPressed: () => basket.remove(l))]))),
          ]));
}

/// Between the shop floor and the warehouses of this branch, at once.
class RelocateScreen extends StatefulWidget {
  const RelocateScreen({super.key, required this.app});
  final App app;
  @override
  State<RelocateScreen> createState() => _RelocateScreenState();
}

class _RelocateScreenState extends State<RelocateScreen> {
  final basket = Basket();
  int? to; // 0 is the shop floor

  Future<void> _send() async {
    final a = widget.app;
    final s = await a.outbox.submit('/stock/relocate', {
      'branch_id': a.branchId, 'from_warehouse_id': a.warehouse, 'to_warehouse_id': to == 0 ? null : to, 'lines': [for (final l in basket.used) basket.body(l)],
    }, tr('relocate'));
    if (!mounted) return;
    told(context, s);
    Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    final a = widget.app;
    final targets = [if (a.warehouse != null) (0, tr('floor')), for (final w in a.warehouses) if (w['id'] != a.warehouse) (w['id'] as int, '${w['name']}')];
    return BasketPage(
        title: tr('relocate'),
        basket: basket,
        action: () => Act(label: tr('confirm'), icon: Icons.swap_horiz, enabled: to != null && basket.touched, run: _send),
        children: () => [
          Text('${tr('from')}: ${a.placeName}'),
          const SizedBox(height: 8),
          DropdownButtonFormField<int>(initialValue: to, decoration: InputDecoration(labelText: tr('to')), items: [for (final (id, name) in targets) DropdownMenuItem(value: id, child: Text(name))], onChanged: (v) => setState(() => to = v)),
          const SizedBox(height: 8),
          BasketView(app: a, basket: basket),
        ]);
  }
}

/// Goods that are broken, missing, out of date or used up leave the stock. One product at a time, and asked twice.
class WriteOffScreen extends StatefulWidget {
  const WriteOffScreen({super.key, required this.app, this.product, this.batch, this.cause = 'damaged'});
  final App app;
  final J? product, batch;
  final String cause;
  @override
  State<WriteOffScreen> createState() => _WriteOffScreenState();
}

class _WriteOffScreenState extends State<WriteOffScreen> {
  late String cause = widget.cause;
  late final basket = Basket(lines: [if (widget.product != null) Line(widget.product!, max: widget.batch == null ? null : milli('${widget.batch!['qty']}'))]);
  final reason = TextEditingController();
  List<J> batches = [];
  int? batch;

  @override
  void initState() {
    super.initState();
    batch = widget.batch?['id'] as int?;
    if (widget.batch != null) batches = [widget.batch!];
  }

  Future<void> _batches(int product) async {
    if (!widget.app.has('batches')) return;
    try {
      final r = asJ(await widget.app.cget('/stock/batches?branch_id=${widget.app.branchId}&${widget.app.whQuery}&product_id=$product'));
      if (mounted) setState(() { batches = asList(r['results']); batch = null; });
    } catch (_) {/* without the list the server takes the first to expire */}
  }

  Future<void> _send() async {
    final a = widget.app, l = basket.used.first, q = qtyText(l.qty);
    if (!await ask(context, tr('writeOffAsk', {'q': q, 'p': nameOf(l.product), 'w': a.placeName}), yes: tr('writeOff'), danger: true)) return;
    final s = await a.outbox.submit('/inventory/adjust', {
      'branch_id': a.branchId, 'warehouse_id': a.warehouse, 'product_id': l.productId, 'qty_delta': '-$q', 'cause': cause, 'reason': reason.text.trim(),
      if (batch != null) 'batches': [{'batch_id': batch, 'qty': q}],
      if (l.pieces) 'serials': l.serials,
    }, '${tr('cause_$cause')} · ${nameOf(l.product)} × $q');
    if (!mounted) return;
    told(context, s);
    Navigator.pop(context, true);
  }

  @override
  Widget build(BuildContext context) => BasketPage(
      title: tr('writeOff'),
      basket: basket,
      action: () => Act(label: tr('writeOff'), icon: Icons.remove_circle_outline, danger: true, enabled: basket.used.length == 1 && !basket.over && reason.text.trim().isNotEmpty, run: _send),
      children: () => [
        PlaceLine(app: widget.app, text: 'takenFrom'),
        const SizedBox(height: 8),
        if (basket.lines.isEmpty)
          ProductFinder(app: widget.app, onHit: (h) {
            basket.add(h);
            _batches(h.product['id'] as int);
          })
        else
          _OneLine(app: widget.app, basket: basket),
        if (batches.isNotEmpty && basket.lines.isNotEmpty && !basket.lines.first.pieces)
          Padding(
              padding: const EdgeInsets.only(top: 8),
              child: DropdownButtonFormField<int?>(
                  initialValue: batch, isExpanded: true, decoration: InputDecoration(labelText: tr('batchNo')),
                  items: [if (widget.batch == null) DropdownMenuItem(value: null, child: Text(tr('anyBatch'))), for (final b in batches) DropdownMenuItem(value: b['id'] as int, child: Text('\u2066${b['number']}\u2069 · ${b['expires_on'] ?? ''} · ${b['qty']}', overflow: TextOverflow.ellipsis))],
                  onChanged: (v) => setState(() => batch = v))),
        const SizedBox(height: 12),
        Wrap(spacing: 8, children: [for (final c in ['damaged', 'expired', 'shrinkage', 'consumed']) ChoiceChip(label: Text(tr('cause_$c')), selected: cause == c, onSelected: (_) => setState(() => cause = c))]),
        const SizedBox(height: 12),
        TextField(controller: reason, maxLength: 200, decoration: InputDecoration(labelText: tr('reason')), onChanged: (_) => basket.changed()),
      ]);
}

class _OneLine extends StatelessWidget {
  const _OneLine({required this.app, required this.basket});
  final App app;
  final Basket basket;
  @override
  Widget build(BuildContext context) {
    final l = basket.lines.first;
    return BasketViewFixed(app: app, basket: basket, key: ObjectKey(l));
  }
}

/// The chosen product only: scans add to it or name its pieces, and nothing else joins.
class BasketViewFixed extends StatelessWidget {
  const BasketViewFixed({super.key, required this.app, required this.basket});
  final App app;
  final Basket basket;
  @override
  Widget build(BuildContext context) {
    final l = basket.lines.first;
    basket.active ??= l;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Card(
          child: ListTile(
              title: Text(nameOf(l.product), style: const TextStyle(fontWeight: FontWeight.w700)), subtitle: Ltr('${l.product['sku'] ?? ''}'),
              trailing: l.pieces ? Text(qtyText(l.qty), style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800)) : QtyField(value: l.qty, onChanged: (q) => basket.setQty(l, q)))),
      if (l.max != null && l.qty > l.max!) Text(tr('overOrdered'), style: const TextStyle(color: red)),
      if (l.pieces) ...[
        ProductFinder(
            app: app, hint: tr('scanSerial'),
            onUnknown: (c) { if (!basket.addSerial(c)) toast(context, tr('serialTwice'), bad: true); return true; },
            onHit: (h) {
              if (h.product['id'] != l.productId) return toast(context, tr('notInList'), bad: true);
              if (h.serial != null && !basket.addSerial(h.serial!)) toast(context, tr('serialTwice'), bad: true);
            }),
        Wrap(spacing: 6, children: [for (final s in l.serials) InputChip(label: Ltr(s), onDeleted: () => basket.dropSerial(l, s))]),
      ],
    ]);
  }
}
