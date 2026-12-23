import 'package:flutter/material.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/l10n.dart';
import '../core/qty.dart';
import '../ui/kit.dart';
import 'basket.dart';

/// Orders on their way to this branch, and receiving without one.
class ReceiveScreen extends StatelessWidget {
  const ReceiveScreen({super.key, required this.app});
  final App app;
  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(tr('receive'))),
      floatingActionButton: app.can('inventory.purchase') ? FloatingActionButton.extended(onPressed: () => go(context, FreeReceipt(app: app)), icon: const Icon(Icons.add), label: Text(tr('noOrder'))) : null,
      body: !app.has('purchase_orders')
          ? Empty(tr('noOrder'))
          : Paged(
              load: (n) async => asJ(await app.cget('/purchasing/orders?branch_id=${app.branchId}&status=approved,partial&page=$n')),
              row: (c, o, reload) => Card(
                  child: ListTile(
                      title: Row(children: [Ltr('${o['number']}', style: const TextStyle(fontWeight: FontWeight.w800)), const SizedBox(width: 8), if (o['late'] == true) Pill(tr('late'), color: red)]),
                      subtitle: Text('${o['supplier']}${o['expected_on'] == null ? '' : ' · \u2066${o['expected_on']}\u2069'}'),
                      trailing: const Icon(Icons.chevron_right),
                      onTap: () async {
                        await go(c, OrderReceipt(app: app, id: o['id'] as int));
                        reload();
                      }))));
}

class OrderReceipt extends StatelessWidget {
  const OrderReceipt({super.key, required this.app, required this.id});
  final App app;
  final int id;
  @override
  Widget build(BuildContext context) => Loaded<J>(
      load: () async => asJ(await app.cget('/purchasing/orders/$id')),
      builder: (_, o, _) => _OrderForm(app: app, order: o));
}

class _OrderForm extends StatefulWidget {
  const _OrderForm({required this.app, required this.order});
  final App app;
  final J order;
  @override
  State<_OrderForm> createState() => _OrderFormState();
}

class _OrderFormState extends State<_OrderForm> {
  late final basket = Basket(document: true, incoming: true, lines: [
    for (final l in asList(widget.order['lines']))
      if ((milli('${l['left']}') ?? 0) > 0) Line(l, id: l['id'] as int, max: milli('${l['left']}'), info: '${tr('leftN', {'n': l['left']})} · ${tr('orderedN', {'n': l['base_qty']})}')
  ]);
  final ref = TextEditingController();

  late final path = '/purchasing/orders/${widget.order['id']}/receive';
  bool get _held => widget.app.outbox.holds(path);

  void _all() {
    for (final l in basket.lines.where((l) => !l.pieces && l.qty == 0)) {
      if (basket.asksBatches(l)) {
        l.batches
          ..clear()
          ..add(BatchRow()..qty = l.max!);
      }
      l.qty = l.max!;
    }
    basket.changed();
  }

  Future<void> _send() async {
    final a = widget.app;
    final s = await a.outbox.submit(path, {
      'warehouse_id': a.warehouse, 'supplier_ref': ref.text.trim(), 'pay': 'later', 'lines': [for (final l in basket.used) basket.body(l)],
    }, '${tr('receive')} ${widget.order['number']}');
    if (!mounted) return;
    told(context, s);
    Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) => BasketPage(
      title: '${tr('receive')} ${widget.order['number']}',
      basket: basket,
      action: () => Act(label: tr('confirmReceive'), icon: Icons.check, enabled: !_held && basket.touched && !basket.over && basket.batchesReady && widget.app.can('inventory.purchase'), run: _send),
      children: () => [
        Text('${widget.order['supplier']}', style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 17)),
        PlaceLine(app: widget.app),
        if (_held) Text(tr('holdsDoc'), style: const TextStyle(color: red)),
        const SizedBox(height: 8),
        BasketView(app: widget.app, basket: basket),
        OutlinedButton(onPressed: _all, child: Text(tr('allArrived'))),
        const SizedBox(height: 10),
        TextField(controller: ref, maxLength: 60, decoration: InputDecoration(labelText: tr('supplierRef'))),
      ]);
}

/// Where the goods go, said out loud on every form: the place chosen for the day.
class PlaceLine extends StatelessWidget {
  const PlaceLine({super.key, required this.app, this.text = 'receiveInto'});
  final App app;
  final String text;
  @override
  Widget build(BuildContext context) => Text(tr(text, {'p': '${nameOf(app.branch)} · ${app.placeName}'}), style: const TextStyle(color: muted));
}

class FreeReceipt extends StatefulWidget {
  const FreeReceipt({super.key, required this.app});
  final App app;
  @override
  State<FreeReceipt> createState() => _FreeReceiptState();
}

class _FreeReceiptState extends State<FreeReceipt> {
  final basket = Basket(incoming: true);
  List<J> suppliers = [];
  int? supplier;
  @override
  void initState() {
    super.initState();
    widget.app.cget('/inventory/suppliers').then((v) {
      if (mounted) setState(() => suppliers = asList(v).where((s) => s['is_active'] == true).toList());
    }, onError: (Object e) {
      if (mounted) toast(context, errText(e), bad: true);
    });
  }

  static final _cost = RegExp(r'^\d{1,12}(\.\d{1,6})?$');
  bool get _ready => supplier != null && basket.touched && basket.batchesReady && basket.used.every((l) => _cost.hasMatch(l.cost));

  Future<void> _send() async {
    final a = widget.app;
    final s = await a.outbox.submit('/inventory/receipts', {
      'branch_id': a.branchId, 'warehouse_id': a.warehouse, 'supplier_id': supplier, 'lines': [for (final l in basket.used) basket.body(l, cost: true)],
    }, '${tr('receive')} · ${suppliers.firstWhere((s) => s['id'] == supplier)['name']}');
    if (!mounted) return;
    told(context, s);
    Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) => BasketPage(
      title: tr('noOrder'),
      basket: basket,
      action: () => Act(label: tr('confirmReceive'), icon: Icons.check, enabled: _ready, run: _send),
      children: () => [
        DropdownButtonFormField<int>(initialValue: supplier, isExpanded: true, decoration: InputDecoration(labelText: tr('supplier')), items: [for (final s in suppliers) DropdownMenuItem(value: s['id'] as int, child: Text('${s['name']}'))], onChanged: (v) => setState(() => supplier = v)),
        PlaceLine(app: widget.app),
        const SizedBox(height: 8),
        BasketView(app: widget.app, basket: basket, cost: true),
      ]);
}
