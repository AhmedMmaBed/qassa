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
            onPressed: () async {
              final ok = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => NewPurchaseScreen(app: a)));
              if (ok == true) { _load(); a.refreshBranch(); }
            },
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
                      ]),
                    ));
                  },
                )),
    ]);
  }
}

class _Line {
  final name = TextEditingController(), qty = TextEditingController(text: '1'), cost = TextEditingController();
  String kind = 'retail';
  int get total => ((double.tryParse(qty.text) ?? 0) * fils(cost.text)).round();
}

class NewPurchaseScreen extends StatefulWidget {
  const NewPurchaseScreen({super.key, required this.app});
  final AppState app;
  @override
  State<NewPurchaseScreen> createState() => _NewPurchaseScreenState();
}

class _NewPurchaseScreenState extends State<NewPurchaseScreen> {
  AppState get a => widget.app;
  final supplier = TextEditingController(), supplierRef = TextEditingController(), ref = TextEditingController();
  final lines = [_Line()];
  List<J> suppliers = [], products = [];
  String pay = 'cash';
  bool busy = false;
  String? error;
  final key = newKey();

  @override
  void initState() {
    super.initState();
    () async {
      try {
        suppliers = asList(await a.api.get('/inventory/suppliers'));
        products = asList(await a.api.get('/inventory/products')).where((p) => p['is_active'] == true).toList();
      } catch (_) {}
      if (mounted) setState(() {});
    }();
  }

  J? product(String n) => products.where((p) => p['name_ar'] == n.trim() || (p['name_en'] ?? '') == n.trim()).firstOrNull;
  bool knownSupplier(String n) => suppliers.any((s) => '${s['name']}'.trim() == n.trim());
  int get total => lines.fold(0, (s, l) => s + l.total);

  Future<void> save() async {
    final ls = lines.where((l) => l.name.text.trim().isNotEmpty && (double.tryParse(l.qty.text) ?? 0) > 0).toList();
    if (supplier.text.trim().isEmpty) return setState(() => error = tr('needSupplier'));
    if (ls.isEmpty) return setState(() => error = tr('needProduct'));
    if (pay == 'transfer' && ref.text.trim().isEmpty) return setState(() => error = errText(ApiError(422, 'payment_reference_required')));
    setState(() { busy = true; error = null; });
    try {
      final sup = suppliers.where((s) => '${s['name']}'.trim() == supplier.text.trim()).firstOrNull;
      await a.api.post('/inventory/purchases', {
        'branch_id': a.branch!['id'], 'supplier_id': sup?['id'], 'supplier_name': supplier.text.trim(), 'supplier_ref': supplierRef.text.trim(),
        'pay': pay, 'reference': ref.text.trim(),
        'lines': [for (final l in ls) {
          ...(product(l.name.text) != null ? {'product_id': product(l.name.text)!['id']} : {'new_product': {'name_ar': l.name.text.trim(), 'kind': l.kind}}),
          'qty': l.qty.text.trim(), 'unit_cost': kd(fils(l.cost.text)),
        }],
      }, key);
      if (pay == 'cash') a.refreshShift();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(tr('purchaseSaved'))));
        Navigator.pop(context, true);
      }
    } catch (e) {
      setState(() { busy = false; error = errText(e); });
    }
  }

  Widget _auto(TextEditingController c, List<String> options, String label, {VoidCallback? changed}) => Autocomplete<String>(
        optionsBuilder: (v) => v.text.trim().isEmpty ? options.take(8) : options.where((o) => o.contains(v.text.trim())).take(8),
        onSelected: (v) { c.text = v; changed?.call(); setState(() {}); },
        fieldViewBuilder: (ctx, tc, focus, submit) {
          if (tc.text != c.text && !focus.hasFocus) tc.text = c.text;
          return TextField(controller: tc, focusNode: focus, onChanged: (v) { c.text = v; changed?.call(); setState(() {}); },
              decoration: InputDecoration(border: const OutlineInputBorder(), labelText: label, isDense: true));
        },
      );

  @override
  Widget build(BuildContext context) {
    final names = [for (final p in products) '${a.lang == 'en' && '${p['name_en'] ?? ''}'.isNotEmpty ? p['name_en'] : p['name_ar']}'];
    return Scaffold(
      appBar: AppBar(title: Text(tr('newPurchase'))),
      body: ListView(padding: const EdgeInsets.all(20), children: [
        Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Expanded(flex: 3, child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            _auto(supplier, [for (final s in suppliers) '${s['name']}'], tr('supplier')),
            if (supplier.text.trim().isNotEmpty && !knownSupplier(supplier.text))
              Padding(padding: const EdgeInsets.only(top: 4), child: Text(tr('newSupplierNote'), style: const TextStyle(fontSize: 12, color: Colors.black54))),
          ])),
          const SizedBox(width: 12),
          Expanded(flex: 2, child: TextField(controller: supplierRef, textDirection: TextDirection.ltr,
              decoration: InputDecoration(border: const OutlineInputBorder(), isDense: true, labelText: tr('supplierRefOpt')))),
        ]),
        const SizedBox(height: 16),
        for (var i = 0; i < lines.length; i++) Card(child: Padding(
          padding: const EdgeInsets.all(10),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Expanded(flex: 4, child: _auto(lines[i].name, names, tr('product'))),
              const SizedBox(width: 8),
              SizedBox(width: 90, child: NumField(controller: lines[i].qty, onChanged: (_) => setState(() {}), textDirection: TextDirection.ltr,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: InputDecoration(border: const OutlineInputBorder(), isDense: true, labelText: tr('qty')))),
              const SizedBox(width: 8),
              SizedBox(width: 120, child: NumField(controller: lines[i].cost, onChanged: (_) => setState(() {}), textDirection: TextDirection.ltr,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: InputDecoration(border: const OutlineInputBorder(), isDense: true, labelText: tr('unitCost'), hintText: '0.000'))),
              const SizedBox(width: 8),
              SizedBox(width: 100, child: Text(kwd(kd(lines[i].total)), textDirection: TextDirection.ltr, textAlign: TextAlign.end,
                  style: const TextStyle(fontWeight: FontWeight.w700))),
              IconButton(onPressed: lines.length > 1 ? () => setState(() => lines.removeAt(i)) : null, icon: const Icon(Icons.close)),
            ]),
            if (lines[i].name.text.trim().isNotEmpty && product(lines[i].name.text) == null)
              Padding(padding: const EdgeInsets.only(top: 6), child: Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                Text(tr('newProductAs'), style: const TextStyle(fontSize: 12, color: Colors.black54)),
                ChoiceChip(label: Text(tr('kindRetail')), selected: lines[i].kind == 'retail', onSelected: (_) => setState(() => lines[i].kind = 'retail')),
                ChoiceChip(label: Text(tr('kindSupply')), selected: lines[i].kind == 'supply', onSelected: (_) => setState(() => lines[i].kind = 'supply')),
              ])),
          ]),
        )),
        Row(children: [
          OutlinedButton.icon(onPressed: () => setState(() => lines.add(_Line())), icon: const Icon(Icons.add), label: Text(tr('addLine'))),
          const Spacer(),
          Text('${tr('total')}: ${kwd(kd(total))}', style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
        ]),
        const SizedBox(height: 20),
        Text(tr('howPaid'), style: const TextStyle(fontWeight: FontWeight.w700)),
        const SizedBox(height: 6),
        SegmentedButton<String>(segments: [
          ButtonSegment(value: 'cash', label: Text(tr('payCash')), icon: const Icon(Icons.payments_outlined)),
          ButtonSegment(value: 'transfer', label: Text(tr('payTransfer')), icon: const Icon(Icons.account_balance_outlined)),
          ButtonSegment(value: 'later', label: Text(tr('payLater')), icon: const Icon(Icons.schedule)),
        ], selected: {pay}, onSelectionChanged: (x) => setState(() => pay = x.first)),
        const SizedBox(height: 6),
        Text(tr(pay == 'cash' ? 'payCashHelp' : pay == 'transfer' ? 'payTransferHelp' : 'payLaterHelp'), style: const TextStyle(fontSize: 13, color: Colors.black54)),
        if (pay == 'transfer') ...[
          const SizedBox(height: 10),
          SizedBox(width: 300, child: TextField(controller: ref, textDirection: TextDirection.ltr,
              decoration: InputDecoration(border: const OutlineInputBorder(), labelText: tr('transferRef')))),
        ],
        if (error != null) Padding(padding: const EdgeInsets.only(top: 12), child: Text(error!, style: const TextStyle(color: Colors.red))),
        const SizedBox(height: 20),
        FilledButton.icon(style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(54)), onPressed: busy ? null : save,
            icon: const Icon(Icons.check), label: Text('${tr('savePurchase')} · ${kwd(kd(total))}')),
      ]),
    );
  }
}
