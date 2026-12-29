// Purchase orders: following them, writing a simple one, sending it for approval, and recording the supplier's invoice for what came.
// Receiving the goods stays with the stock screens; approving, with the approvals.
import 'package:flutter/material.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/l10n.dart';
import '../core/qty.dart';
import '../manage/approvals.dart';
import '../manage/common.dart';
import '../manage/day.dart' show amount;
import '../ui/kit.dart';
import 'entry.dart';

const _open = 'draft,submitted,approved,partial';
Color _tone(String st) => switch (st) { 'draft' => muted, 'submitted' => amber, 'approved' || 'partial' => accent, 'received' => good, _ => red };

class BuyingScreen extends StatefulWidget {
  const BuyingScreen({super.key, required this.app});
  final App app;
  @override
  State<BuyingScreen> createState() => _BuyingScreenState();
}

class _BuyingScreenState extends State<BuyingScreen> {
  String q = '';
  bool open = true;
  int? branch;
  int turn = 0;
  String get _path => '/purchasing/orders?${[if (branch != null) 'branch_id=$branch', if (open) 'status=$_open', if (q.isNotEmpty) 'q=${Uri.encodeQueryComponent(q)}'].join('&')}';
  @override
  Widget build(BuildContext context) => Column(children: [
        Padding(padding: const EdgeInsets.fromLTRB(12, 12, 12, 0), child: SearchBox(hint: tr('findOrder'), onChanged: (v) => setState(() => q = v))),
        Padding(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
            child: Align(
                alignment: AlignmentDirectional.centerStart,
                child: Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  if (widget.app.can('inventory.order')) Act(label: tr('newOrder'), icon: Icons.add, run: () async { if (await go<dynamic>(context, OrderForm(app: widget.app)) != null && mounted) setState(() => turn++); }),
                  FilterChip(label: Text(tr('openOnly')), selected: open, onSelected: (v) => setState(() => open = v)),
                  BranchPick(widget.app, branch, (b) => setState(() => branch = b)),
                ]))),
        Expanded(
            child: Paged(
                key: ValueKey('$_path$turn'),
                load: (p) async => asJ(await widget.app.api.get('$_path&page=$p')),
                row: (context, o, reload) => Card(
                    child: ListTile(
                        title: Text('${o['supplier']}', style: const TextStyle(fontWeight: FontWeight.w700)),
                        subtitle: Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                          Ltr('${o['number']}'), Pill(tr('po_${o['status']}'), color: _tone('${o['status']}')), if (o['late'] == true) Pill(tr('lateNow'), color: red),
                          if (asJ(o['match'])['state'] == 'different') Pill(tr('billDiffers'), color: red) else if (asJ(o['match'])['state'] == 'waiting') Pill(tr('unbilled'), color: amber),
                        ]),
                        trailing: Ltr(amount(o['total']), style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w800)),
                        onTap: () async { await go(context, OrderScreen(app: widget.app, id: o['id'] as int)); reload(); })))),
      ]);
}

class OrderScreen extends StatelessWidget {
  const OrderScreen({super.key, required this.app, required this.id});
  final App app;
  final int id;

  Future<void> _bill(BuildContext c, J r, Future<void> Function() reload) async {
    final full = asJ(await app.api.get('/purchasing/receipts/${r['id']}'));
    if (!c.mounted) return;
    final sum = TextEditingController(text: '${full['expected_bill']}'), tax = TextEditingController(), ref = TextEditingController(), note = TextEditingController();
    DateTime? due;
    var accept = false;
    final done = await go<dynamic>(c, MoneyForm(
        app: app, title: tr('recordBill'), path: '/inventory/receipts/${r['id']}/bill', help: '\u2066${r['number']}\u2069 · ${tr('expectedBill', {'n': '\u2066${amount(full['expected_bill'])}\u2069'})}',
        body: () {
          final t = tax.text.trim().isEmpty ? 0 : milli(tax.text) ?? -1;
          return money(sum.text) == null || ref.text.trim().isEmpty || t < 0
              ? null
              : {'supplier_ref': ref.text.trim(), 'amount': money(sum.text), 'tax': fils(t), 'due_date': due == null ? null : iso(due!), 'accept_difference': accept, 'note': note.text.trim()};
        },
        fields: (_, set) => [
              WordField(ref, tr('billNumber'), () => set(() {}), max: 60, ltr: true), AmountField(sum, () => set(() {})), AmountField(tax, () => set(() {}), label: tr('taxInside')),
              DayField('${tr('dueDate')} (${tr('optional')})', due, (d) => set(() => due = d), future: true),
              if (app.can('accounting.journal.post')) SwitchListTile(contentPadding: EdgeInsets.zero, title: Text(tr('acceptDifference')), value: accept, onChanged: (v) => set(() => accept = v)),
              WordField(note, tr('note'), () => set(() {}), max: 200, must: false),
            ]));
    if (done != null) await reload();
  }

  @override
  Widget build(BuildContext context) => Loaded<J>(
      load: () async => asJ(await app.api.get('/purchasing/orders/$id')),
      builder: (context, o, reload) {
        final st = '${o['status']}', m = asJ(o['match']);
        Future<void> step(String action, [J body = const {}]) async {
          await app.api.post('/purchasing/orders/$id/$action', body);
          await reload();
        }

        return Scaffold(
            appBar: AppBar(title: Ltr('${o['number']}')),
            body: RefreshIndicator(
                onRefresh: reload,
                child: ListView(padding: const EdgeInsets.all(12), physics: const AlwaysScrollableScrollPhysics(), children: [
                  Card(
                      child: ListTile(
                          title: Text('${o['supplier']}', style: const TextStyle(fontWeight: FontWeight.w800)), trailing: Pill(tr('po_$st'), color: _tone(st)),
                          subtitle: Text([nameOf(o, 'branch'), if (o['warehouse'] != null) '${o['warehouse']}', if (o['expected_on'] != null) tr('expectedBy', {'d': '\u2066${o['expected_on']}\u2069'}), if ('${o['note']}'.isNotEmpty) '${o['note']}', if ('${o['reason']}'.isNotEmpty) '${o['reason']}'].join('\n')))),
                  Figures([for (final (k, v) in [('ordered', 'ordered'), ('receivedValue', 'received'), ('billedValue', 'billed')]) (tr(k), amount(m[v]))]),
                  Title2(tr('items')),
                  for (final l in asList(o['lines']))
                    Card(
                        child: ListTile(
                            title: Text(nameOf(l)), subtitle: Text('\u2066${l['qty']}\u2069 ${l['unit_name'] ?? ''} × \u2066${amount(l['unit_cost'])}\u2069 · ${tr('arrivedN', {'a': '\u2066${l['received']}\u2069', 'b': '\u2066${l['base_qty']}\u2069'})}'),
                            trailing: Ltr(amount(l['net']), style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700)))),
                  if (asList(o['receipts']).isNotEmpty) Title2(tr('receipts')),
                  for (final r in asList(o['receipts']))
                    Card(
                        child: Padding(
                            padding: const EdgeInsets.all(14),
                            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                              Row(children: [Expanded(child: Text('\u2066${r['number']}\u2069 · \u2066${r['received_on']}\u2069')), Ltr(amount(r['total']), style: const TextStyle(fontWeight: FontWeight.w700))]),
                              if (r['bill'] != null) Text(tr('billIs', {'r': '\u2066${r['bill']['supplier_ref']}\u2069', 'n': '\u2066${amount(r['bill']['amount'])}\u2069'}), style: TextStyle(color: muted))
                              else if (app.can('inventory.purchase')) Padding(padding: const EdgeInsets.only(top: 8), child: Act(label: tr('recordBill'), outlined: true, run: () => _bill(context, r, reload)))
                              else Text(tr('unbilled'), style: TextStyle(color: amber)),
                            ]))),
                  const SizedBox(height: 12),
                  if (st == 'draft' && app.can('inventory.order')) Act(label: tr('sendApproval'), icon: Icons.send, run: () async { if (await ask(context, tr('sendApprovalAsk'), yes: tr('sendApproval'))) await step('submit'); }),
                  if (st == 'submitted' && app.can('inventory.order.approve'))
                    Act(label: tr('decide'), icon: Icons.rule, run: () async {
                      await go(context, DecisionScreen(app: app, item: {'kind': 'order', 'id': id, 'number': o['number'], 'total': o['total'], 'branch_name': o['branch'], 'branch_name_en': o['branch_en'], 'party': o['supplier'], 'by': o['created']?['by'] ?? '', 'at': o['at']}));
                      await reload();
                    }),
                  if (_open.contains(st) && app.can('inventory.order'))
                    Padding(
                        padding: const EdgeInsets.only(top: 8),
                        child: Act(label: tr(st == 'partial' ? 'closeOrder' : 'cancelOrder'), outlined: true, danger: true, run: () async {
                          final why = await askText(context, tr(st == 'partial' ? 'closeOrder' : 'cancelOrder'));
                          if (why != null) await step('close', {'reason': why});
                        })),
                  const SizedBox(height: 24),
                ])));
      });
}

class OrderForm extends StatefulWidget {
  const OrderForm({super.key, required this.app});
  final App app;
  @override
  State<OrderForm> createState() => _OrderFormState();
}

class _Want {
  _Want(this.product);
  final J product;
  final qty = TextEditingController(text: '1'), cost = TextEditingController();
}

/// Up to six decimals, as the server keeps a cost; the text goes as it was typed.
String? cost(String v) {
  final s = latin(v).trim().replaceAll('٫', '.');
  return RegExp(r'^\d{1,9}(\.\d{1,6})?$').hasMatch(s) ? s : null;
}

class _OrderFormState extends State<OrderForm> {
  final wants = <_Want>[], note = TextEditingController();
  int? supplier;
  DateTime? on;
  App get a => widget.app;

  @override
  void dispose() {
    note.dispose();
    for (final w in wants) { w.qty.dispose(); w.cost.dispose(); }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Loaded<List<J>>(
      load: () async => asList(await a.api.get('/inventory/suppliers')).where((s) => s['is_active'] != false).toList(),
      builder: (context, suppliers, _) => MoneyForm(
          app: a, title: tr('newOrder'), path: '/purchasing/orders', help: tr('orderDraft', {'b': nameOf(a.branch)}),
          body: () => supplier == null || wants.isEmpty || wants.any((w) => (milli(w.qty.text) ?? 0) <= 0 || cost(w.cost.text) == null)
              ? null
              : {
                  'branch_id': a.branchId, 'warehouse_id': a.warehouse, 'supplier_id': supplier, 'expected_on': on == null ? null : iso(on!), 'note': note.text.trim(),
                  'lines': [for (final w in wants) {'product_id': w.product['id'], 'qty': qtyText(milli(w.qty.text)!), 'unit_cost': cost(w.cost.text)}]
                },
          fields: (context, set) => [
                Choice<int>(tr('supplier'), supplier, [for (final s in suppliers) (s['id'] as int, '${s['name']}')], (v) => set(() => supplier = v)),
                for (final w in wants)
                  Card(
                      child: Padding(
                          padding: const EdgeInsets.fromLTRB(14, 6, 6, 12),
                          child: Column(children: [
                            Row(children: [Expanded(child: Text(nameOf(w.product), style: const TextStyle(fontWeight: FontWeight.w700))), IconButton(tooltip: tr('remove'), icon: const Icon(Icons.close), onPressed: () => set(() => wants.remove(w)))]),
                            Row(children: [
                              Expanded(child: TextField(controller: w.qty, textDirection: TextDirection.ltr, keyboardType: const TextInputType.numberWithOptions(decimal: true), decoration: InputDecoration(labelText: tr('qty')), onChanged: (_) => set(() {}))),
                              const SizedBox(width: 10),
                              Expanded(child: TextField(controller: w.cost, textDirection: TextDirection.ltr, keyboardType: const TextInputType.numberWithOptions(decimal: true), decoration: InputDecoration(labelText: tr('unitCost')), onChanged: (_) => set(() {}))),
                            ]),
                          ]))),
                OutlinedButton.icon(
                    icon: const Icon(Icons.add), label: Text(tr('addItem')),
                    onPressed: () async {
                      final p = await go<J>(context, ProductPick(app: a));
                      if (p != null && !wants.any((w) => w.product['id'] == p['id'])) set(() => wants.add(_Want(p)));
                    }),
                DayField('${tr('arrivalDate')} (${tr('optional')})', on, (d) => set(() => on = d), future: true),
                WordField(note, tr('note'), () => set(() {}), max: 300, must: false),
              ]));
}

class ProductPick extends StatefulWidget {
  const ProductPick({super.key, required this.app});
  final App app;
  @override
  State<ProductPick> createState() => _ProductPickState();
}

class _ProductPickState extends State<ProductPick> {
  String q = '';
  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(tr('addItem'))),
      body: Column(children: [
        Padding(padding: const EdgeInsets.fromLTRB(12, 12, 12, 0), child: SearchBox(hint: tr('findProduct'), onChanged: (v) => setState(() => q = v))),
        Expanded(
            child: Paged(
                key: ValueKey(q),
                load: (p) async => asJ(await widget.app.api.get('/retail/products?page=$p&q=${Uri.encodeQueryComponent(q)}')),
                row: (context, p, _) => p['is_active'] == false || p['stocked'] == false ? const SizedBox.shrink() : Card(child: ListTile(title: Text(nameOf(p)), subtitle: Ltr('${p['sku']}'), onTap: () => Navigator.pop(context, p))))),
      ]));
}
