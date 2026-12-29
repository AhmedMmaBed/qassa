// Customers: finding one, the file with family, loyalty, what they owe and bought, and simple edits. Nothing of it is written to
// the device: without a connection there is nothing to show.
import 'package:flutter/material.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/l10n.dart';
import '../core/qty.dart';
import '../ui/kit.dart';
import 'common.dart';
import 'day.dart' show amount;
import 'invoices.dart';

String _family(J c) => asList(c['beneficiaries']).where((b) => b['relation'] != 'self').map((b) => '${b['full_name']}').join(isAr ? '، ' : ', ');

/// The list with its search. [pick]: choosing one for something else instead of opening the file.
class CustomerList extends StatefulWidget {
  const CustomerList({super.key, required this.app, this.pick});
  final App app;
  final void Function(J)? pick;
  @override
  State<CustomerList> createState() => _CustomerListState();
}

class _CustomerListState extends State<CustomerList> {
  String q = '';
  int turn = 0;

  Future<void> _new() async {
    final c = await go<J>(context, CustomerForm(app: widget.app));
    if (c == null || !mounted) return;
    if (widget.pick != null) return widget.pick!(c);
    setState(() => turn++);
    await go(context, CustomerScreen(app: widget.app, id: c['id'] as int));
  }

  @override
  Widget build(BuildContext context) => Column(children: [
        Padding(
            padding: const EdgeInsets.fromLTRB(12, 12, 12, 4),
            child: Row(children: [
              Expanded(child: SearchBox(hint: tr('findCustomer'), onChanged: (v) => setState(() => q = v))),
              if (widget.app.can('customers.manage')) Padding(padding: const EdgeInsetsDirectional.only(start: 8), child: IconButton.filled(tooltip: tr('newCustomer'), onPressed: _new, icon: const Icon(Icons.person_add_alt))),
            ])),
        Expanded(
            child: Loaded<List<J>>(
                key: ValueKey('$q/$turn'),
                load: () async => asList(await widget.app.api.get('/customers${q.isEmpty ? '' : '?q=${Uri.encodeQueryComponent(q)}'}')),
                builder: (context, rows, reload) => RefreshIndicator(
                    onRefresh: reload,
                    child: ListView.builder(
                        padding: const EdgeInsets.fromLTRB(12, 0, 12, 24), physics: const AlwaysScrollableScrollPhysics(), itemCount: rows.length + 1,
                        itemBuilder: (_, i) {
                          if (i == rows.length) return rows.isEmpty ? const Empty() : rows.length < 100 ? const SizedBox.shrink() : Padding(padding: const EdgeInsets.all(12), child: Text(tr('newest100'), style: TextStyle(color: muted)));
                          final c = rows[i];
                          return Card(
                              child: ListTile(
                                  title: Text('${c['full_name']}', style: const TextStyle(fontWeight: FontWeight.w700)),
                                  subtitle: Text(['\u2066+${c['phone']}\u2069', '${c['company_name'] ?? ''}', _family(c)].where((x) => x.isNotEmpty).join(' · ')),
                                  trailing: const Icon(Icons.chevron_right),
                                  onTap: () async {
                                    if (widget.pick != null) return widget.pick!(c);
                                    await go(context, CustomerScreen(app: widget.app, id: c['id'] as int));
                                    reload();
                                  }));
                        })))),
      ]);
}

class CustomerScreen extends StatelessWidget {
  const CustomerScreen({super.key, required this.app, required this.id});
  final App app;
  final int id;

  /// The parts someone may not see, or the company does not use, are left out; the file still opens.
  Future<J?> _part(String path) async {
    try {
      return asJ(await app.api.get(path));
    } on ApiError catch (e) {
      if (e.status == 403 || e.status == 404) return null;
      rethrow;
    }
  }

  Future<J> _load() async {
    final c = asJ(await app.api.get('/customers/$id'));
    final more = await Future.wait([
      _part('/customers/$id/wallet'),
      app.has('credit_limits') ? _part('/customers/$id/account') : Future.value(),
      app.has('customer_groups') ? _part('/customers/$id/history') : Future.value(),
    ]);
    List<J>? bought;
    if (more[2] == null && app.can('pos.invoices.view')) {
      // salons have no such summary: the invoices found by the number, less those of anyone whose number contains it
      bought = asList(await app.api.get('/pos/invoices?q=${Uri.encodeQueryComponent('${c['phone']}')}')).where((i) => i['customer'] == id).toList();
    }
    return {'c': c, 'wallet': more[0], 'account': more[1], 'history': more[2], 'invoices': bought};
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(tr('customers'))),
      body: Loaded<J>(
          load: _load,
          builder: (context, d, reload) {
            final c = asJ(d['c']), manage = app.can('customers.manage') && c['merged_into'] == null;
            final wallet = d['wallet'] as J?, account = d['account'] as J?, history = d['history'] as J?;
            final invoices = history != null ? asList(history['results']) : d['invoices'] == null ? null : asList(d['invoices']);
            Future<void> person([J? b]) async {
              if (await go<bool>(context, PersonForm(app: app, customer: id, person: b)) == true) reload();
            }

            return RefreshIndicator(
                onRefresh: reload,
                child: ListView(padding: const EdgeInsets.all(12), children: [
                  Card(
                      child: Padding(
                          padding: const EdgeInsets.all(14),
                          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                            Row(children: [
                              Expanded(child: Text('${c['full_name']}', style: const TextStyle(fontSize: 19, fontWeight: FontWeight.w800))),
                              if (manage) IconButton(tooltip: tr('edit'), icon: const Icon(Icons.edit_outlined), onPressed: () async { if (await go<J>(context, CustomerForm(app: app, customer: c)) != null) reload(); }),
                            ]),
                            SelectableText('\u2066+${c['phone']}\u2069', style: TextStyle(color: muted)),
                            if ('${c['company_name'] ?? ''}'.isNotEmpty) Text('${c['company_name']}'),
                            if ('${c['notes'] ?? ''}'.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 8), child: Text('${c['notes']}', style: TextStyle(color: amber))),
                            if (c['tags'] is List && (c['tags'] as List).isNotEmpty) Padding(padding: const EdgeInsets.only(top: 8), child: Wrap(spacing: 6, runSpacing: 4, children: [for (final t in c['tags'] as List) Pill('$t')])),
                          ]))),
                  if (account != null) ...[
                    Figures([
                      (tr('owes'), amount(account['owed'])),
                      if (account['left'] != null) (tr('creditLeft'), amount(account['left'])),
                      for (final i in asList(account['invoices'])) ('\u2066${i['number']}\u2069 · ${tr('dueBy', {'d': '\u2066${i['due_on']}\u2069'})}', amount(i['due'])),
                    ], title: tr('debts')),
                    Align(alignment: AlignmentDirectional.centerStart, child: TextButton(onPressed: () => go(context, StatementScreen(app: app, id: id, name: '${c['full_name']}')), child: Text(tr('statement')))),
                  ],
                  Row(children: [Expanded(child: Title2(tr('family'))), if (manage) TextButton.icon(onPressed: person, icon: const Icon(Icons.add, size: 18), label: Text(tr('addPerson')))]),
                  for (final b in asList(c['beneficiaries']))
                    Card(
                        child: ListTile(
                            dense: true, title: Text('${b['full_name']}'),
                            subtitle: Text([tr('rel_${b['relation']}'), if (b['birth_date'] != null) '\u2066${b['birth_date']}\u2069', '${b['notes'] ?? ''}'].where((x) => x.isNotEmpty).join(' · ')),
                            trailing: manage ? const Icon(Icons.edit_outlined, size: 18) : null, onTap: manage ? () => person(b) : null)),
                  if (wallet != null)
                    Figures([
                      (tr('points'), '${wallet['points']}'),
                      for (final p in asList(wallet['packages']))
                        (nameOf(p), [tr('leftOf', {'a': p['sessions_left'], 'b': p['sessions_total']}), if (p['expires_on'] != null) tr('until', {'d': p['expires_on']})].join('\n')),
                      for (final h in asList(wallet['history']).take(5)) ('${known('pt_${h['kind']}') ? tr('pt_${h['kind']}') : h['kind']} · ${when(h['created_at'])}', '${(h['points'] as num) > 0 ? '+' : ''}${h['points']}'),
                    ], title: tr('loyalty')),
                  if (history != null)
                    Figures([
                      (tr('visits'), '${history['visits']}'), (tr('spent'), amount(history['spent'])),
                      if ((milli('${history['returned']}') ?? 0) != 0) (tr('returns'), amount(history['returned'])),
                      if (history['last'] != null) (tr('lastVisit'), '${history['last']}'),
                    ], title: tr('history')),
                  if (invoices != null) ...[
                    Title2(tr('invoices')),
                    if (invoices.isEmpty) const Empty(),
                    // opening one needs a permission of its own
                    for (final i in invoices.take(20)) IgnorePointer(ignoring: !app.can('pos.invoices.view'), child: InvoiceCard(app, i)),
                  ],
                  const SizedBox(height: 24),
                ]));
          }));
}

class StatementScreen extends StatefulWidget {
  const StatementScreen({super.key, required this.app, required this.id, required this.name});
  final App app;
  final int id;
  final String name;
  @override
  State<StatementScreen> createState() => _StatementScreenState();
}

class _StatementScreenState extends State<StatementScreen> {
  late DateTime to = shopToday(), from = addDays(to, -90);
  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text('${tr('statement')} · ${widget.name}')),
      body: Loaded<J>(
          key: ValueKey('$from$to'),
          load: () async => asJ(await widget.app.api.get('/customers/${widget.id}/statement?from=${iso(from)}&to=${iso(to)}')),
          builder: (context, d, reload) => RefreshIndicator(
              onRefresh: reload,
              child: ListView(padding: const EdgeInsets.all(12), children: [
                Align(
                    alignment: AlignmentDirectional.centerStart,
                    child: ActionChip(
                        avatar: const Icon(Icons.date_range, size: 16), label: Text('\u2066${iso(from)} – ${iso(to)}\u2069'),
                        onPressed: () async {
                          final v = await showDateRangePicker(context: context, firstDate: DateTime(2020), lastDate: shopToday(), initialDateRange: DateTimeRange(start: from, end: to));
                          if (v != null) setState(() { from = v.start; to = v.end; });
                        })),
                Card(child: ListTile(title: Text(tr('closing')), trailing: Ltr(amount(d['closing']), style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800)))),
                for (final r in asList(d['rows']).reversed)
                  Card(
                      child: ListTile(
                          dense: true,
                          title: Text('${tr('sk_${r['kind']}')} \u2066${r['number']}\u2069'),
                          subtitle: Text('\u2066${r['date']}\u2069 · ${tr('balance')} \u2066${amount(r['balance'])}\u2069'),
                          trailing: Ltr((milli('${r['credit']}') ?? 0) > 0 ? '-${amount(r['credit'])}' : amount(r['debit']), style: TextStyle(fontWeight: FontWeight.w700, color: (milli('${r['credit']}') ?? 0) > 0 ? good : null)))),
                Card(child: ListTile(title: Text(tr('opening')), trailing: Ltr(amount(d['opening'])))),
              ]))));
}

class CustomerForm extends StatefulWidget {
  const CustomerForm({super.key, required this.app, this.customer});
  final App app;
  final J? customer;
  @override
  State<CustomerForm> createState() => _CustomerFormState();
}

class _CustomerFormState extends State<CustomerForm> {
  late final J? c = widget.customer;
  late final name = TextEditingController(text: '${c?['full_name'] ?? ''}'), phone = TextEditingController(text: '${c?['phone'] ?? ''}'), notes = TextEditingController(text: '${c?['notes'] ?? ''}');
  late bool service = c?['whatsapp_opt_in'] != false, offers = c?['marketing_opt_in'] == true;
  final key = newKey();

  @override
  void dispose() {
    for (final t in [name, phone, notes]) { t.dispose(); }
    super.dispose();
  }

  Future<void> _save() async {
    final body = {'full_name': name.text.trim(), 'phone': latin(phone.text).trim(), 'notes': notes.text.trim(), 'whatsapp_opt_in': service, 'marketing_opt_in': offers};
    final r = asJ(c == null ? await widget.app.api.post('/customers', body, key) : await widget.app.api.patch('/customers/${c!['id']}', body));
    if (!mounted) return;
    toast(context, tr('saved'));
    Navigator.pop(context, r);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(tr(c == null ? 'newCustomer' : 'edit'))),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        TextField(controller: name, autofocus: c == null, maxLength: 120, textInputAction: TextInputAction.next, decoration: InputDecoration(labelText: tr('fullName')), onChanged: (_) => setState(() {})),
        TextField(controller: phone, keyboardType: TextInputType.phone, textDirection: TextDirection.ltr, decoration: InputDecoration(labelText: tr('mobile')), onChanged: (_) => setState(() {})),
        const SizedBox(height: 12),
        TextField(controller: notes, minLines: 2, maxLines: 5, decoration: InputDecoration(labelText: '${tr('notes')} (${tr('optional')})')),
        SwitchListTile(contentPadding: EdgeInsets.zero, title: Text(tr('waService')), value: service, onChanged: (v) => setState(() => service = v)),
        SwitchListTile(contentPadding: EdgeInsets.zero, title: Text(tr('waOffers')), value: offers, onChanged: (v) => setState(() => offers = v)),
        const SizedBox(height: 12),
        Act(label: tr('saveIt'), enabled: name.text.trim().isNotEmpty && phone.text.trim().isNotEmpty, run: _save),
      ]));
}

/// Someone of the family: a child, or another person the bookings are for.
class PersonForm extends StatefulWidget {
  const PersonForm({super.key, required this.app, required this.customer, this.person});
  final App app;
  final int customer;
  final J? person;
  @override
  State<PersonForm> createState() => _PersonFormState();
}

class _PersonFormState extends State<PersonForm> {
  late final J? b = widget.person;
  late final name = TextEditingController(text: '${b?['full_name'] ?? ''}'), notes = TextEditingController(text: '${b?['notes'] ?? ''}');
  late String relation = '${b?['relation'] ?? 'child'}';
  late DateTime? born = DateTime.tryParse('${b?['birth_date'] ?? ''}');
  final key = newKey();

  @override
  void dispose() {
    name.dispose();
    notes.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    final body = {'full_name': name.text.trim(), 'relation': relation, 'notes': notes.text.trim(), 'birth_date': born == null ? null : iso(born!)};
    final a = widget.app.api;
    b == null ? await a.post('/customers/${widget.customer}/beneficiaries', body, key) : await a.patch('/beneficiaries/${b!['id']}', body);
    if (!mounted) return;
    toast(context, tr('saved'));
    Navigator.pop(context, true);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(tr(b == null ? 'addPerson' : 'edit'))),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        TextField(controller: name, autofocus: b == null, maxLength: 120, decoration: InputDecoration(labelText: tr('fullName')), onChanged: (_) => setState(() {})),
        Wrap(spacing: 8, children: [for (final r in ['child', 'other', if (relation == 'self') 'self']) ChoiceChip(label: Text(tr('rel_$r')), selected: relation == r, onSelected: (_) => setState(() => relation = r))]),
        ListTile(
            contentPadding: EdgeInsets.zero, title: Text(tr('birthDate')), subtitle: Text(born == null ? tr('optional') : '\u2066${iso(born!)}\u2069'), trailing: const Icon(Icons.calendar_today),
            onTap: () async {
              final v = await showDatePicker(context: context, initialDate: born ?? DateTime(shopToday().year - 5), firstDate: DateTime(1900), lastDate: shopToday());
              if (v != null) setState(() => born = v);
            }),
        TextField(controller: notes, minLines: 2, maxLines: 5, decoration: InputDecoration(labelText: '${tr('notes')} (${tr('optional')})')),
        const SizedBox(height: 16),
        Act(label: tr('saveIt'), enabled: name.text.trim().isNotEmpty, run: _save),
      ]));
}
