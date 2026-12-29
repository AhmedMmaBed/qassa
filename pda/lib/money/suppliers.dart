// Suppliers: what is owed to each, invoice by invoice, paying one, and the account between two days as the server has it.
import 'package:flutter/material.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/l10n.dart';
import '../core/qty.dart';
import '../manage/common.dart';
import '../manage/day.dart' show amount;
import '../manage/reports.dart' show PeriodPick;
import '../ui/kit.dart';
import 'entry.dart';

bool seesAccounts(App a) => a.has('product_catalogue') && ['inventory.order', 'inventory.order.approve', 'report.view.cost_profit'].any(a.can);

class SuppliersOwed extends StatelessWidget {
  const SuppliersOwed({super.key, required this.app});
  final App app;
  @override
  Widget build(BuildContext context) => Scaffold(appBar: AppBar(title: Text(tr('suppliersOwed'))), body: SuppliersOwedList(app: app));
}

class SuppliersOwedList extends StatelessWidget {
  const SuppliersOwedList({super.key, required this.app});
  final App app;
  @override
  Widget build(BuildContext context) => Loaded<J>(
      load: () async => asJ(await app.api.get('/inventory/payables')),
      builder: (_, d, reload) {
        final rows = asList(d['suppliers']), t = asJ(d['totals']);
        return RefreshIndicator(
            onRefresh: reload,
            child: ListView(padding: const EdgeInsets.all(12), physics: const AlwaysScrollableScrollPhysics(), children: [
              Card(child: ListTile(title: Text(tr('total')), trailing: Ltr(amount(d['grand_total']), style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800)))),
              if (rows.isNotEmpty) Figures([for (final k in ['not_due', 'd0_30', 'd31_60', 'd61_90', 'd90_plus']) (tr('age_$k'), amount(t[k]))], title: tr('byAge')),
              if (seesAccounts(app)) Card(child: ListTile(leading: Icon(Icons.groups_outlined, color: accent), title: Text(tr('allSuppliers')), trailing: const Icon(Icons.chevron_right), onTap: () => go(context, SupplierList(app: app)))),
              if (rows.isEmpty) const Empty(),
              for (final s in rows)
                Card(
                    child: Builder(builder: (_) {
                  final late = asList(s['bills'] ?? []).where((b) => (b['overdue_days'] as int) > 0).length;
                  return ListTile(
                      title: Text('${s['supplier']}'), trailing: Ltr(amount(s['total']), style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w800)),
                      subtitle: late > 0 ? Text(tr('lateBillsN', {'n': late}), style: TextStyle(color: red)) : null,
                      onTap: () async { await go(context, SupplierBills(app: app, id: s['supplier_id'] as int, name: '${s['supplier']}')); await reload(); });
                })),
              const SizedBox(height: 24),
            ]));
      });
}

/// The open invoices of one supplier.
class SupplierBills extends StatelessWidget {
  const SupplierBills({super.key, required this.app, required this.id, required this.name});
  final App app;
  final int id;
  final String name;

  Future<void> _pay(BuildContext c, J b, Future<void> Function() reload) async {
    final sum = TextEditingController(text: '${b['balance']}'), ref = TextEditingController();
    var how = 'transfer';
    final r = await go<dynamic>(c, MoneyForm(
        app: app, title: tr('payBill'), path: '/inventory/bills/${b['bill_id']}/payments', button: tr('payBill'), help: '$name · \u2066${b['supplier_ref']}\u2069\n${tr('balance')} \u2066${amount(b['balance'])}\u2069',
        sure: () => '$name\n\u2066${amount(money(sum.text))}\u2069 · ${tr('m_$how')}',
        body: () => money(sum.text) == null || (how == 'transfer' && ref.text.trim().isEmpty) ? null : {'amount': money(sum.text), 'method': how, 'reference': ref.text.trim()},
        fields: (_, set) => [
              AmountField(sum, () => set(() {})),
              Choice<String>(tr('paidFrom'), how, [for (final m in ['transfer', 'cash']) (m, m == 'cash' ? tr('pf_cash') : tr('m_transfer'))], (v) => set(() => how = v)),
              WordField(ref, tr('reference'), () => set(() {}), max: 60, ltr: true, must: how == 'transfer'),
            ]));
    if (r != null) await reload();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(name)),
      body: Loaded<J>(
          load: () async => asList(asJ(await app.api.get('/inventory/payables'))['suppliers']).where((s) => s['supplier_id'] == id).firstOrNull ?? <String, dynamic>{'bills': [], 'total': '0.000'},
          builder: (context, s, reload) => RefreshIndicator(
              onRefresh: reload,
              child: ListView(padding: const EdgeInsets.all(12), physics: const AlwaysScrollableScrollPhysics(), children: [
                Card(child: ListTile(title: Text(tr('weOwe')), trailing: Ltr(amount(s['total']), style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800)))),
                if (seesAccounts(app)) Padding(padding: const EdgeInsets.symmetric(vertical: 6), child: Act(label: tr('statement'), icon: Icons.receipt_long_outlined, outlined: true, run: () async => go(context, SupplierAccount(app: app, id: id, name: name)))),
                if (asList(s['bills']).isEmpty) const Empty(),
                for (final b in asList(s['bills']))
                  Card(
                      child: Padding(
                          padding: const EdgeInsets.all(14),
                          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                            Row(children: [Expanded(child: Ltr('${b['supplier_ref']}', style: const TextStyle(fontWeight: FontWeight.w700))), Ltr(amount(b['balance']), style: const TextStyle(fontWeight: FontWeight.w800))]),
                            Text('\u2066${b['number']}\u2069 · \u2066${b['bill_date']}\u2069 · ${tr('billOf', {'n': '\u2066${amount(b['amount'])}\u2069'})}', style: TextStyle(color: muted, fontSize: 13)),
                            if (b['due_date'] != null) Text(tr('dueBy', {'d': '\u2066${b['due_date']}\u2069'}), style: TextStyle(color: (b['overdue_days'] as int) > 0 ? red : muted, fontSize: 13)),
                            if (app.can('inventory.purchase')) Padding(padding: const EdgeInsets.only(top: 8), child: Act(label: tr('payBill'), outlined: true, run: () => _pay(context, b, reload))),
                          ]))),
                const SizedBox(height: 24),
              ]))));
}

/// Every supplier with the balance of the account, owed or not.
class SupplierList extends StatefulWidget {
  const SupplierList({super.key, required this.app});
  final App app;
  @override
  State<SupplierList> createState() => _SupplierListState();
}

class _SupplierListState extends State<SupplierList> {
  String q = '';
  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(tr('allSuppliers'))),
      body: Column(children: [
        Padding(padding: const EdgeInsets.fromLTRB(12, 12, 12, 0), child: SearchBox(hint: tr('findSupplier'), onChanged: (v) => setState(() => q = v.toLowerCase()))),
        Expanded(
            child: Loaded<List<J>>(
                load: () async => asList(asJ(await widget.app.api.get('/purchasing/accounts'))['suppliers']),
                builder: (context, all, reload) {
                  final rows = all.where((s) => '${s['name']} ${s['code']} ${s['phone']}'.toLowerCase().contains(q)).toList();
                  return RefreshIndicator(
                      onRefresh: reload,
                      child: ListView.builder(
                          padding: const EdgeInsets.all(12), physics: const AlwaysScrollableScrollPhysics(), itemCount: rows.isEmpty ? 1 : rows.length,
                          itemBuilder: (_, i) => rows.isEmpty
                              ? const Empty()
                              : Card(
                                  child: ListTile(
                                      title: Text('${rows[i]['name']}'), subtitle: (milli('${rows[i]['unbilled']}') ?? 1) == 0 ? null : Text(tr('unbilledN', {'n': '\u2066${amount(rows[i]['unbilled'])}\u2069'}), style: TextStyle(color: amber)),
                                      trailing: Ltr(amount(rows[i]['balance']), style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w800)),
                                      onTap: () => go(context, SupplierAccount(app: widget.app, id: rows[i]['id'] as int, name: '${rows[i]['name']}'))))));
                })),
      ]));
}

class SupplierAccount extends StatefulWidget {
  const SupplierAccount({super.key, required this.app, required this.id, required this.name});
  final App app;
  final int id;
  final String name;
  @override
  State<SupplierAccount> createState() => _SupplierAccountState();
}

class _SupplierAccountState extends State<SupplierAccount> {
  late DateTime to = calendarToday(), from = DateTime(to.year, to.month);
  int? entity;
  String get _path => '/purchasing/accounts/${widget.id}?from=${iso(from)}&to=${iso(to)}${entity == null ? '' : '&entity_id=$entity'}';
  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text('${tr('statement')} · ${widget.name}')),
      body: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(padding: const EdgeInsets.fromLTRB(12, 8, 12, 0), child: PeriodPick(from, to, (a, b) => setState(() { from = a; to = b; }))),
        Expanded(
            child: Loaded<J>(
                key: ValueKey(_path),
                load: () async => asJ(await widget.app.api.get(_path)),
                builder: (context, d, reload) {
                  final rows = asList(d['rows']), t = asJ(d['totals']), clear = d['clearance'] as Map?, who = asList(d['entities']);
                  return RefreshIndicator(
                      onRefresh: reload,
                      child: ListView(padding: const EdgeInsets.all(12), physics: const AlwaysScrollableScrollPhysics(), children: [
                        if (who.length > 1) Wrap(spacing: 8, children: [for (final e in who) ChoiceChip(label: Text(nameOf(e)), selected: entity == e['id'], onSelected: (v) => setState(() => entity = v ? e['id'] as int : null))]),
                        Figures([
                          (tr('opening'), amount(d['opening'])), (tr('closing'), amount(d['closing'])),
                          for (final k in ['goods', 'cost', 'return', 'payment', 'refund']) if ((milli('${t[k]}') ?? 0) != 0) (tr('su_$k'), amount(t[k])),
                        ], note: tr('supplierSign')),
                        if (clear != null) Card(child: ListTile(leading: Icon(clear['clear'] == true ? Icons.verified_outlined : Icons.info_outline, color: clear['clear'] == true ? good : amber), title: Text(tr(clear['clear'] == true ? 'cl_clear' : 'cl_${clear['why']}')))),
                        if (rows.isEmpty) const Empty(),
                        for (final r in rows)
                          Card(
                              child: ListTile(
                                  title: Text('${tr('su_${r['kind']}')}${'${r['number']}'.isEmpty ? '' : ' · \u2066${r['number']}\u2069'}', style: const TextStyle(fontWeight: FontWeight.w700)),
                                  subtitle: Text(['\u2066${r['date']}\u2069', if ('${r['reference']}'.isNotEmpty) '\u2066${r['reference']}\u2069', nameOf(r, 'branch'), if ('${r['note']}'.isNotEmpty) '${r['note']}'].join(' · ')),
                                  trailing: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.end, children: [Ltr(amount(r['amount']), style: const TextStyle(fontWeight: FontWeight.w800)), Ltr(amount(r['balance']), style: TextStyle(color: muted, fontSize: 12))]))),
                        if (asList(d['unbilled']).isNotEmpty) Figures([for (final g in asList(d['unbilled'])) ('\u2066${g['number']}\u2069 · \u2066${g['date']}\u2069', amount(g['value']))], title: tr('unbilled')),
                        const SizedBox(height: 24),
                      ]));
                })),
      ]));
}
