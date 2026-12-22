// Supplier purchases on the tablet: what came in, from whom, and whether it is paid. One screen to record a delivery:
// supplier and products (new ones are added on the way), quantities and costs, and how the supplier was paid.
import 'package:flutter/material.dart';

import '../api.dart' show ApiError, newKey;
import '../l10n.dart';
import '../receipts.dart';
import '../state.dart';
import '../numpad.dart';
import 'return.dart' show fils, kd;

class PurchasesScreen extends StatefulWidget {
  const PurchasesScreen({super.key, required this.app});
  final AppState app;
  @override
  State<PurchasesScreen> createState() => _PurchasesScreenState();
}

class _PurchasesScreenState extends State<PurchasesScreen> {
  AppState get a => widget.app;
  List<J> rows = [];
  bool loading = false;
  String? error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    if (a.branch?['id'] == null) return;
    setState(() { loading = true; error = null; });
    try {
      rows = asList(await a.api.get('/inventory/purchases?branch_id=${a.branch!['id']}'));
    } catch (e) {
      error = errText(e);
    }
    if (mounted) setState(() => loading = false);
  }

  Future<void> _new([J? again]) async {
    final ok = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => NewPurchaseScreen(app: a, history: rows, again: again)));
    if (ok == true) { _load(); a.refreshBranch(); }
  }

  void _toast(String t) => ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t)));

  Future<void> _pay(J r) async {
    final bill = asJ(r['bill']);
    final amt = TextEditingController(text: '${bill['balance']}'), ref = TextEditingController();
    var how = 'cash';
    final key = newKey();
    await showDialog<void>(context: context, builder: (d) => StatefulBuilder(builder: (d, set) => AlertDialog(
      title: Text('${tr('payPurchase')} · ${r['supplier_name']}'),
      content: SizedBox(width: 420, child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        SegmentedButton<String>(segments: [
          ButtonSegment(value: 'cash', label: Text(tr('payCash'))),
          ButtonSegment(value: 'transfer', label: Text(tr('payTransfer'))),
        ], selected: {how}, onSelectionChanged: (x) => set(() => how = x.first)),
        const SizedBox(height: 6),
        Text(tr(how == 'cash' ? 'payCashHelp' : 'payTransferHelp'), style: const TextStyle(fontSize: 13, color: Colors.black54)),
        const SizedBox(height: 10),
        NumField(controller: amt, textDirection: TextDirection.ltr, keyboardType: const TextInputType.numberWithOptions(decimal: true),
            decoration: InputDecoration(border: const OutlineInputBorder(), labelText: tr('amount'))),
        if (how == 'transfer') ...[
          const SizedBox(height: 10),
          TextField(controller: ref, textDirection: TextDirection.ltr, decoration: InputDecoration(border: const OutlineInputBorder(), labelText: tr('transferRef'))),
        ],
      ])),
      actions: [
        TextButton(onPressed: () => Navigator.pop(d), child: Text(tr('cancel'))),
        FilledButton(onPressed: () async {
          try {
            await a.api.post('/inventory/bills/${bill['id']}/payments', {'amount': kd(fils(amt.text)), 'method': how, 'reference': ref.text.trim()}, key);
            if (d.mounted) Navigator.pop(d);
            _toast(tr('saved'));
            _load();
            if (how == 'cash') a.refreshShift();
          } catch (e) {
            _toast(errText(e));
          }
        }, child: Text(tr('pay'))),
      ],
    )));
  }

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      Padding(
        padding: const EdgeInsets.all(16),
        child: Row(children: [
          Text(tr('purchases'), style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
          const Spacer(),
          IconButton(onPressed: _load, icon: const Icon(Icons.refresh)),
          const SizedBox(width: 8),
          FilledButton.icon(
            style: FilledButton.styleFrom(minimumSize: const Size(0, 48)),
            onPressed: () => _new(),
            icon: const Icon(Icons.local_shipping_outlined), label: Text(tr('newPurchase'))),
        ]),
      ),
      if (error != null) Text(error!, style: const TextStyle(color: Colors.red)),
      Expanded(child: loading
          ? const Center(child: CircularProgressIndicator())
          : rows.isEmpty
              ? Center(child: Text(tr('noPurchases'), textAlign: TextAlign.center))
              : ListView.separated(
                  padding: const EdgeInsets.symmetric(horizontal: 16),
                  itemCount: rows.length,
                  separatorBuilder: (_, __) => const SizedBox(height: 6),
                  itemBuilder: (_, i) {
                    final r = rows[i];
                    final bill = r['bill'] == null ? null : asJ(r['bill']);
                    final owed = bill != null && bill['balance'] != '0.000';
                    return Card(child: ListTile(
                      title: Text('${r['supplier_name']} · ${r['received_on']}', style: const TextStyle(fontWeight: FontWeight.w700)),
                      subtitle: Text(asList(r['lines']).map((l) => '${l['name_ar']} ×${num.parse('${l['qty']}')}').join('، '), maxLines: 2),
                      trailing: Row(mainAxisSize: MainAxisSize.min, children: [
                        Text(kwd(r['total']), textDirection: TextDirection.ltr, style: const TextStyle(fontWeight: FontWeight.w800)),
                        const SizedBox(width: 10),
                        if (owed)
                          ActionChip(avatar: const Icon(Icons.payments_outlined, size: 18), label: Text('${tr('remaining')} ${kwd(bill['balance'])}'),
                              backgroundColor: const Color(0xFFFFF2D6), onPressed: () => _pay(r))
                        else
                          Chip(label: Text(tr('paid')), backgroundColor: const Color(0xFFDDF6E8)),
                        const SizedBox(width: 8),
                        OutlinedButton.icon(onPressed: () => _new(r), icon: const Icon(Icons.replay), label: Text(tr('repeatPurchase'))),
                      ]),
                    ));
                  },
                )),
    ]);
  }
}

/// One product in the delivery: an existing one ([product]) or one added on the way ([newProduct]).
class _Line {
  _Line({this.product, this.newProduct, String qty = '1', String cost = ''})
      : qty = TextEditingController(text: qty), cost = TextEditingController(text: cost);
  final J? product;
  final J? newProduct;
  final TextEditingController qty, cost;
  int get total => ((double.tryParse(qty.text) ?? 0) * fils(cost.text)).round();
  void step(int by) {
    final v = (double.tryParse(qty.text) ?? 0) + by;
    qty.text = _num(v < 1 ? 1 : v);
  }
}

String _num(num v) => v == v.roundToDouble() ? '${v.round()}' : '$v';

/// A delivery in three taps: the supplier, the products that arrived (the last cost is filled in), how it was paid.
class NewPurchaseScreen extends StatefulWidget {
  const NewPurchaseScreen({super.key, required this.app, this.history = const [], this.again});
  final AppState app;
  final List<J> history; // earlier purchases, newest first: last costs and usual suppliers
  final J? again; // an earlier purchase to repeat
  @override
  State<NewPurchaseScreen> createState() => _NewPurchaseScreenState();
}

class _NewPurchaseScreenState extends State<NewPurchaseScreen> {
  AppState get a => widget.app;
  final supplierRef = TextEditingController(), ref = TextEditingController(), search = TextEditingController();
  final lines = <_Line>[];
  List<J> suppliers = [], products = [];
  J? supplier; // {id, name}; id is null for a new one
  String pay = 'cash';
  bool busy = false;
  String? error;
  final key = newKey();

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final res = await Future.wait([a.api.get('/inventory/suppliers'), a.api.get('/inventory/products?branch_id=${a.branch!['id']}')]);
      suppliers = asList(res[0]).where((s) => s['is_active'] != false).toList();
      products = asList(res[1]).where((p) => p['is_active'] == true).toList();
      final again = widget.again;
      if (again != null) {
        supplier = suppliers.where((s) => s['id'] == again['supplier']).firstOrNull;
        for (final l in asList(again['lines'])) {
          final p = products.where((p) => p['id'] == l['product_id']).firstOrNull;
          if (p != null) lines.add(_Line(product: p, qty: _num(num.parse('${l['qty']}')), cost: kd(fils('${l['unit_cost']}'))));
        }
      }
    } catch (e) {
      error = errText(e);
    }
    if (mounted) setState(() {});
  }

  int get total => lines.fold(0, (s, l) => s + l.total);

  /// What this product cost last time (from the chosen supplier if they sold it before), or ''.
  String lastCost(Object? productId) {
    String? any;
    for (final g in widget.history) {
      for (final l in asList(g['lines'])) {
        if (l['product_id'] != productId) continue;
        if (supplier != null && g['supplier'] == supplier!['id']) return kd(fils('${l['unit_cost']}'));
        any ??= kd(fils('${l['unit_cost']}'));
      }
    }
    return any ?? '';
  }

  /// Suppliers used most recently first, then the rest.
  List<J> get orderedSuppliers {
    final recent = <Object?>{for (final g in widget.history) g['supplier']}.toList();
    int rank(J s) => recent.contains(s['id']) ? recent.indexOf(s['id']) : recent.length;
    return [...suppliers]..sort((x, y) => rank(x).compareTo(rank(y)));
  }

  /// Products matching the search; what the chosen supplier brought before comes first.
  List<J> get shownProducts {
    final q = search.text.trim().toLowerCase();
    final theirs = {
      for (final g in widget.history) if (supplier != null && g['supplier'] == supplier!['id']) for (final l in asList(g['lines'])) l['product_id'],
    };
    final m = products.where((p) => q.isEmpty || '${p['name_ar']} ${p['name_en'] ?? ''} ${p['sku'] ?? ''}'.toLowerCase().contains(q));
    return [...m.where((p) => theirs.contains(p['id'])), ...m.where((p) => !theirs.contains(p['id']))];
  }

  void _tap(J p) => setState(() {
        error = null;
        final l = lines.where((l) => l.product?['id'] == p['id']).firstOrNull;
        l == null ? lines.add(_Line(product: p, cost: lastCost(p['id']))) : l.step(1);
      });

  Future<void> _addSupplier() async {
    final c = TextEditingController();
    final n = await showDialog<String>(context: context, builder: (d) => AlertDialog(
      title: Text(tr('newSupplier')),
      content: TextField(controller: c, autofocus: true, onSubmitted: (v) => Navigator.pop(d, v),
          decoration: InputDecoration(border: const OutlineInputBorder(), labelText: tr('supplier'))),
      actions: [
        TextButton(onPressed: () => Navigator.pop(d), child: Text(tr('cancel'))),
        FilledButton(onPressed: () => Navigator.pop(d, c.text), child: Text(tr('add'))),
      ],
    ));
    final name = n?.trim() ?? '';
    if (name.isEmpty || !mounted) return;
    setState(() {
      supplier = suppliers.where((s) => '${s['name']}'.trim() == name).firstOrNull;
      if (supplier == null) {
        supplier = {'id': null, 'name': name};
        suppliers.add(supplier!);
      }
      error = null;
    });
  }

  Future<void> _addProduct() async {
    final name = TextEditingController(text: search.text.trim()), cost = TextEditingController(), price = TextEditingController();
    var kind = 'retail';
    String? err;
    final line = await showDialog<_Line>(context: context, builder: (d) => StatefulBuilder(builder: (d, set) => AlertDialog(
      title: Text(tr('newProduct')),
      content: SizedBox(width: 420, child: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        TextField(controller: name, autofocus: name.text.isEmpty, decoration: InputDecoration(border: const OutlineInputBorder(), labelText: tr('product'))),
        const SizedBox(height: 12),
        SegmentedButton<String>(segments: [
          ButtonSegment(value: 'retail', label: Text(tr('kindRetail'))),
          ButtonSegment(value: 'supply', label: Text(tr('kindSupply'))),
        ], selected: {kind}, onSelectionChanged: (x) => set(() => kind = x.first)),
        const SizedBox(height: 12),
        NumField(controller: cost, keyboardType: const TextInputType.numberWithOptions(decimal: true),
            decoration: InputDecoration(border: const OutlineInputBorder(), labelText: tr('unitCost'))),
        if (kind == 'retail') ...[
          const SizedBox(height: 12),
          NumField(controller: price, keyboardType: const TextInputType.numberWithOptions(decimal: true),
              decoration: InputDecoration(border: const OutlineInputBorder(), labelText: tr('salePrice'))),
        ],
        if (err != null) Padding(padding: const EdgeInsets.only(top: 10), child: Text(err!, style: const TextStyle(color: Colors.red))),
      ]))),
      actions: [
        TextButton(onPressed: () => Navigator.pop(d), child: Text(tr('cancel'))),
        FilledButton(onPressed: () {
          final n = name.text.trim();
          if (n.isEmpty) return set(() => err = tr('needProduct'));
          if (kind == 'retail' && fils(price.text) <= 0) return set(() => err = tr('needSalePrice'));
          final known = products.where((p) => '${p['name_ar']}'.trim() == n).firstOrNull;
          Navigator.pop(d, known != null
              ? _Line(product: known, cost: cost.text)
              : _Line(newProduct: {'name_ar': n, 'kind': kind, if (kind == 'retail') 'sale_price': kd(fils(price.text))}, cost: cost.text));
        }, child: Text(tr('add'))),
      ],
    )));
    if (line == null || !mounted) return;
    setState(() { lines.add(line); search.clear(); error = null; });
  }

  String _name(_Line l) => l.product != null ? a.name(l.product!) : '${l.newProduct!['name_ar']}';

  Future<void> save() async {
    if (supplier == null) return setState(() => error = tr('needSupplier'));
    if (lines.isEmpty) return setState(() => error = tr('needProduct'));
    final noCost = lines.where((l) => l.cost.text.trim().isEmpty).firstOrNull;
    if (noCost != null) return setState(() => error = '${tr('needCost')} ${_name(noCost)}');
    if (pay == 'transfer' && ref.text.trim().isEmpty) return setState(() => error = errText(ApiError(422, 'payment_reference_required')));
    setState(() { busy = true; error = null; });
    try {
      await a.api.post('/inventory/purchases', {
        'branch_id': a.branch!['id'], 'supplier_id': supplier!['id'], 'supplier_name': '${supplier!['name']}'.trim(), 'supplier_ref': supplierRef.text.trim(),
        'pay': pay, 'reference': pay == 'transfer' ? ref.text.trim() : '',
        'lines': [for (final l in lines) {
          if (l.product != null) 'product_id': l.product!['id'] else 'new_product': l.newProduct,
          'qty': l.qty.text.trim(), 'unit_cost': kd(fils(l.cost.text)),
        }],
      }, key);
      if (pay == 'cash') a.refreshShift();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(tr('purchaseSaved'))));
        Navigator.pop(context, true);
      }
    } catch (e) {
      if (mounted) setState(() { busy = false; error = errText(e); });
    }
  }

  Widget _products() => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text(tr('chooseSupplier'), style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 16)),
        const SizedBox(height: 6),
        SizedBox(height: 48, child: ListView(scrollDirection: Axis.horizontal, children: [
          Padding(padding: const EdgeInsetsDirectional.only(end: 8), child: ActionChip(avatar: const Icon(Icons.add), label: Text(tr('newSupplier')), onPressed: _addSupplier)),
          for (final s in orderedSuppliers) Padding(padding: const EdgeInsetsDirectional.only(end: 8), child: ChoiceChip(
              label: Text('${s['name']}'), selected: identical(s, supplier), onSelected: (_) => setState(() { supplier = s; error = null; }))),
        ])),
        const SizedBox(height: 12),
        Text(tr('tapProducts'), style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 16)),
        const SizedBox(height: 6),
        Row(children: [
          Expanded(child: TextField(controller: search, onChanged: (_) => setState(() {}),
              decoration: InputDecoration(border: const OutlineInputBorder(), isDense: true, prefixIcon: const Icon(Icons.search), hintText: tr('searchProduct')))),
          const SizedBox(width: 8),
          OutlinedButton.icon(style: OutlinedButton.styleFrom(minimumSize: const Size(0, 48)), onPressed: _addProduct,
              icon: const Icon(Icons.add), label: Text(tr('newProduct'))),
        ]),
        const SizedBox(height: 10),
        Expanded(child: GridView.builder(
          gridDelegate: const SliverGridDelegateWithMaxCrossAxisExtent(maxCrossAxisExtent: 190, mainAxisExtent: 92, crossAxisSpacing: 8, mainAxisSpacing: 8),
          itemCount: shownProducts.length,
          itemBuilder: (_, i) {
            final p = shownProducts[i];
            final cost = lastCost(p['id']);
            final on = lines.any((l) => l.product?['id'] == p['id']);
            return Card(
              margin: EdgeInsets.zero,
              color: on ? const Color(0xFFDDF6E8) : null,
              child: InkWell(onTap: () => _tap(p), child: Padding(padding: const EdgeInsets.all(10), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Expanded(child: Text(a.name(p), maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(fontWeight: FontWeight.w700))),
                if (cost.isNotEmpty) Text(kwd(cost), textDirection: TextDirection.ltr, style: const TextStyle(fontSize: 13, color: Colors.black54)),
              ]))),
            );
          },
        )),
      ]);

  Widget _basket() => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Expanded(child: ListView(children: [
          for (final l in lines) Card(key: ObjectKey(l), child: Padding(padding: const EdgeInsets.all(10), child: Column(children: [
            Row(children: [
              Expanded(child: Text(_name(l), style: const TextStyle(fontWeight: FontWeight.w700))),
              Text(kwd(kd(l.total)), textDirection: TextDirection.ltr, style: const TextStyle(fontWeight: FontWeight.w700)),
              IconButton(onPressed: () => setState(() => lines.remove(l)), icon: const Icon(Icons.close)),
            ]),
            Row(children: [
              IconButton.filledTonal(onPressed: () => setState(() => l.step(-1)), icon: const Icon(Icons.remove)),
              SizedBox(width: 72, child: NumField(controller: l.qty, textAlign: TextAlign.center, onChanged: (_) => setState(() {}),
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: InputDecoration(border: const OutlineInputBorder(), isDense: true, labelText: tr('qty')))),
              IconButton.filledTonal(onPressed: () => setState(() => l.step(1)), icon: const Icon(Icons.add)),
              const SizedBox(width: 8),
              Expanded(child: NumField(controller: l.cost, onChanged: (_) => setState(() {}),
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: InputDecoration(border: const OutlineInputBorder(), isDense: true, labelText: tr('unitCost'), hintText: '0.000'))),
            ]),
          ]))),
          const SizedBox(height: 8),
          Text(tr('howPaid'), style: const TextStyle(fontWeight: FontWeight.w700)),
          const SizedBox(height: 6),
          Wrap(spacing: 8, runSpacing: 8, children: [
            for (final (v, k, i) in [('cash', 'payCash', Icons.payments_outlined), ('transfer', 'payTransfer', Icons.account_balance_outlined), ('later', 'payLater', Icons.schedule)])
              ChoiceChip(avatar: Icon(i, size: 18), showCheckmark: false, label: Text(tr(k)), selected: pay == v, onSelected: (_) => setState(() => pay = v)),
          ]),
          const SizedBox(height: 6),
          Text(tr(pay == 'cash' ? 'payCashHelp' : pay == 'transfer' ? 'payTransferHelp' : 'payLaterHelp'), style: const TextStyle(fontSize: 13, color: Colors.black54)),
          if (pay == 'transfer') Padding(padding: const EdgeInsets.only(top: 10), child: TextField(controller: ref, textDirection: TextDirection.ltr,
              decoration: InputDecoration(border: const OutlineInputBorder(), isDense: true, labelText: tr('transferRef')))),
          const SizedBox(height: 10),
          TextField(controller: supplierRef, textDirection: TextDirection.ltr,
              decoration: InputDecoration(border: const OutlineInputBorder(), isDense: true, labelText: tr('supplierRefOpt'))),
        ])),
        if (error != null) Padding(padding: const EdgeInsets.symmetric(vertical: 8), child: Text(error!, style: const TextStyle(color: Colors.red, fontWeight: FontWeight.w700))),
        FilledButton.icon(style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(54)), onPressed: busy ? null : save,
            icon: const Icon(Icons.check), label: Text('${tr('savePurchase')} · ${kwd(kd(total))}')),
      ]);

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text('${tr('newPurchase')}${supplier == null ? '' : ' · ${supplier!['name']}'}')),
        body: SafeArea(child: Padding(padding: const EdgeInsets.all(16), child: LayoutBuilder(builder: (_, box) => box.maxWidth >= 720
            ? Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Expanded(flex: 3, child: _products()),
                const SizedBox(width: 16),
                Expanded(flex: 2, child: _basket()),
              ])
            : Column(children: [Expanded(child: _products()), const Divider(), Expanded(child: _basket())])))),
      );
}
