// Expenses of the company: what was spent, from where, and what is still to be paid. The accounts come from the chart, which is kept on the web.
import 'package:flutter/material.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/l10n.dart';
import '../manage/common.dart';
import '../manage/day.dart' show amount;
import '../ui/kit.dart';
import 'entry.dart';

class ExpensesScreen extends StatefulWidget {
  const ExpensesScreen({super.key, required this.app});
  final App app;
  @override
  State<ExpensesScreen> createState() => _ExpensesScreenState();
}

class _ExpensesScreenState extends State<ExpensesScreen> {
  bool open = false;
  App get a => widget.app;
  String get _q => '?legal_entity_id=${entityOf(a)}';

  Future<void> _pay(J x, Future<void> Function() reload) async {
    final ref = TextEditingController();
    var on = calendarToday();
    if (await go<dynamic>(context, MoneyForm(
            app: a, title: tr('payExpense'), path: '/accounting/expenses/${x['id']}/pay', help: '${x['description']} · \u2066${amount(x['amount'])}\u2069\n${tr('paidByBank')}',
            body: () => ref.text.trim().isEmpty ? null : {'paid_on': iso(on), 'reference': ref.text.trim()},
            fields: (_, set) => [DayField(tr('paidOnDay'), on, (d) => set(() => on = d)), WordField(ref, tr('reference'), () => set(() {}), ltr: true)])) != null) {
      await reload();
    }
  }

  @override
  Widget build(BuildContext context) => Loaded<List<J>>(
      key: ValueKey(_q),
      load: () async => asList(await a.api.get('/accounting/expenses$_q')),
      builder: (context, all, reload) {
        final rows = open ? all.where((x) => x['paid_from'] == 'accrued' && x['paid_on'] == null && x['cancelled'] != true).toList() : all;
        return RefreshIndicator(
            onRefresh: reload,
            child: ListView.builder(
                padding: const EdgeInsets.all(12), physics: const AlwaysScrollableScrollPhysics(), itemCount: rows.length + 2,
                itemBuilder: (_, i) {
                  if (i == 0) {
                    return Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                      if (a.can('accounting.journal.post')) Act(label: tr('newExpense'), icon: Icons.add, run: () async { if (await go<dynamic>(context, ExpenseForm(app: a)) != null) await reload(); }),
                      FilterChip(label: Text(tr('toPay')), selected: open, onSelected: (v) => setState(() => open = v)),
                    ]);
                  }
                  if (i > rows.length) return rows.isEmpty ? const Empty() : all.length < 300 ? const SizedBox(height: 24) : Padding(padding: const EdgeInsets.all(12), child: Text(tr('newest300'), style: TextStyle(color: muted)));
                  return _card(rows[i - 1], reload);
                }));
      });

  Widget _card(J x, Future<void> Function() reload) {
    final gone = x['cancelled'] == true, owed = x['paid_from'] == 'accrued' && x['paid_on'] == null && !gone;
    final branch = a.branches.where((b) => b['id'] == x['branch']).firstOrNull;
    return Card(
        clipBehavior: Clip.antiAlias,
        child: ExpansionTile(
            shape: const Border(), title: Text('${x['description']}', style: const TextStyle(fontWeight: FontWeight.w700)),
            subtitle: Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [Ltr('${x['expense_date']}'), if (gone) Pill(tr('cancelled'), color: red) else if (owed) Pill(tr('toPay'), color: amber)]),
            trailing: Ltr(amount(x['amount']), style: TextStyle(fontSize: 15, fontWeight: FontWeight.w800, decoration: gone ? TextDecoration.lineThrough : null)),
            childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12), expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text('\u2066${x['account_code']}\u2069 · ${nameOf(x, 'account_name')}'),
              Text('${tr('pf_${x['paid_from']}')}${branch == null ? '' : ' · ${nameOf(branch)}'}${'${x['reference']}'.isEmpty ? '' : ' · \u2066${x['reference']}\u2069'}'),
              if (x['paid_from'] == 'accrued' && x['paid_on'] != null) Text(tr('paidOnN', {'d': '\u2066${x['paid_on']}\u2069'})),
              if (owed && a.can('accounting.journal.post')) Padding(padding: const EdgeInsets.only(top: 8), child: Act(label: tr('payExpense'), outlined: true, run: () => _pay(x, reload))),
              if (!gone && a.can('accounting.journal.reverse'))
                Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Act(label: tr('takeBack'), outlined: true, danger: true, run: () async {
                      if (await takeBack(context, a, '/accounting/expenses/${x['id']}/cancel', '${x['description']} · \u2066${amount(x['amount'])}\u2069')) await reload();
                    })),
            ]));
  }
}

class ExpenseForm extends StatefulWidget {
  const ExpenseForm({super.key, required this.app});
  final App app;
  @override
  State<ExpenseForm> createState() => _ExpenseFormState();
}

class _ExpenseFormState extends State<ExpenseForm> {
  final what = TextEditingController(), sum = TextEditingController(), ref = TextEditingController();
  DateTime on = calendarToday();
  int? account;
  String from = 'bank';
  late bool own = !allBranches(widget.app);
  App get a => widget.app;
  bool get _needsBranch => from == 'cash' || from == 'petty' || !allBranches(a);

  @override
  void dispose() {
    for (final t in [what, sum, ref]) { t.dispose(); }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Loaded<List<J>>(
      load: () async => [for (final x in asList(await a.api.get('/accounting/accounts?legal_entity_id=${entityOf(a)}'))) if (x['type'] == 'expense' && x['is_postable'] == true && x['is_control'] != true && x['is_active'] != false) x],
      builder: (context, accounts, _) => MoneyForm(
          app: a, title: tr('newExpense'), path: '/accounting/expenses?legal_entity_id=${entityOf(a)}',
          sure: () => tr('expenseSure', {'n': '\u2066${amount(money(sum.text))}\u2069', 'f': tr('pf_$from')}),
          body: () => money(sum.text) == null || account == null || what.text.trim().isEmpty
              ? null
              : {
                  'expense_date': iso(on), 'account_id': account, 'description': what.text.trim(), 'amount': money(sum.text), 'paid_from': from, 'reference': ref.text.trim(),
                  'branch_id': own || _needsBranch ? a.branchId : null
                },
          fields: (_, set) => [
                AmountField(sum, () => set(() {})),
                WordField(what, tr('whatFor'), () => set(() {}), max: 200),
                Choice<int>(tr('account'), account, [for (final x in accounts) (x['id'] as int, '${x['code']} · ${nameOf(x)}')], (v) => set(() => account = v)),
                Choice<String>(tr('paidFrom'), from, [for (final k in ['bank', 'cash', 'petty', 'accrued']) (k, tr('pf_$k'))], (v) => set(() => from = v)),
                DayField(tr('date'), on, (d) => set(() => on = d)),
                WordField(ref, tr('reference'), () => set(() {}), ltr: true, must: false),
                if (_needsBranch) Text(tr('ofBranch', {'b': nameOf(a.branch)}), style: TextStyle(color: muted)) else SwitchListTile(contentPadding: EdgeInsets.zero, title: Text(tr('ofBranch', {'b': nameOf(a.branch)})), value: own, onChanged: (v) => set(() => own = v)),
              ]));
}
