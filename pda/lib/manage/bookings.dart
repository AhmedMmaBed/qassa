// Appointments of one day at the branch in use: who comes, who waits, and what happens next to each. The server decides which step
// may follow which and whether a time is free; the buttons only offer the usual ones.
import 'package:flutter/material.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/l10n.dart';
import '../ui/kit.dart';
import 'common.dart';
import 'customers.dart';

Color bookingColor(String status) => switch (status) { 'arrived' => amber, 'in_service' => accent, 'completed' || 'invoiced' => good, 'cancelled' || 'no_show' => red, _ => muted };

/// The next steps, the likeliest first. Those that end a booking ask for a reason.
const _next = {'booked': ['arrived', 'in_service', 'no_show', 'cancelled'], 'arrived': ['in_service', 'booked', 'cancelled'], 'in_service': ['completed', 'arrived'], 'completed': ['in_service']};

String staffName(J s) => nameOf(s, 'full_name');

class AppointmentsScreen extends StatefulWidget {
  const AppointmentsScreen({super.key, required this.app});
  final App app;
  @override
  State<AppointmentsScreen> createState() => _AppointmentsScreenState();
}

class _AppointmentsScreenState extends State<AppointmentsScreen> {
  DateTime day = shopToday();
  String seg = 'all';
  int turn = 0;
  Map<int, String> staff = {};
  App get a => widget.app;

  Future<List<J>> _load() async {
    final rows = asList(await a.api.get('/booking/appointments?branch_id=${a.branchId}&date=${iso(day)}'));
    if (staff.isEmpty && a.can('staff.view')) {
      try {
        staff = {for (final s in asList(await a.api.get('/staff'))) s['id'] as int: staffName(s)};
      } on ApiError catch (_) {} // the names are a help, not the list
    }
    return rows;
  }

  bool _in(J x) => switch (seg) { 'queue' => ['arrived', 'in_service'].contains(x['status']), 'done' => ['completed', 'invoiced', 'cancelled', 'no_show'].contains(x['status']), _ => true };

  Future<void> _step(J x, String to, Future<void> Function() reload) async {
    var why = '';
    if (to == 'cancelled' || to == 'no_show') {
      final r = await askText(context, '${tr('to_$to')} · ${x['customer_name']}', yes: tr('confirm'));
      if (r == null) return;
      why = r;
    }
    try {
      await a.api.post('/booking/appointments/${x['id']}/status', {'status': to, 'reason': why});
    } finally {
      await reload(); // someone else at the desk may have been first
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      backgroundColor: Colors.transparent,
      floatingActionButton: a.can('booking.manage')
          ? FloatingActionButton.extended(
              icon: const Icon(Icons.add), label: Text(tr('newAppointment')),
              onPressed: () async {
                final d = await go<DateTime>(context, BookingForm(app: a, day: day.isBefore(shopToday()) ? shopToday() : day));
                if (d != null) setState(() { day = d; turn++; });
              })
          : null,
      body: Column(children: [
        Padding(
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
            child: Align(
                alignment: AlignmentDirectional.centerStart,
                child: Wrap(spacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  DayBar(day, (d) => setState(() => day = d)),
                  for (final s in ['all', 'queue', 'done']) ChoiceChip(label: Text(tr('seg_$s')), selected: seg == s, onSelected: (_) => setState(() => seg = s)),
                ]))),
        Expanded(
            child: Loaded<List<J>>(
                key: ValueKey('$day${a.branchId}$turn'),
                load: _load,
                builder: (context, all, reload) {
                  final rows = all.where(_in).toList();
                  return RefreshIndicator(
                      onRefresh: reload,
                      child: ListView(padding: const EdgeInsets.fromLTRB(12, 4, 12, 90), physics: const AlwaysScrollableScrollPhysics(), children: [
                        if (rows.isEmpty) Empty(tr('noAppointments')),
                        for (final x in rows) _card(context, x, reload),
                      ]));
                })),
      ]));

  Widget _card(BuildContext context, J x, Future<void> Function() reload) {
    final status = '${x['status']}', steps = a.can('booking.manage') ? _next[status] ?? const <String>[] : const <String>[];
    final who = '${x['beneficiary_name']}'.isNotEmpty && x['beneficiary_name'] != x['customer_name'] ? '${x['beneficiary_name']} (${x['customer_name']})' : '${x['customer_name']}';
    return Card(
        child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Wrap(spacing: 8, runSpacing: 4, alignment: WrapAlignment.spaceBetween, crossAxisAlignment: WrapCrossAlignment.center, children: [
                Ltr('${clock(x['starts_at'])} – ${clock(x['ends_at'])}', style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 16)),
                Pill(tr('bk_$status'), color: bookingColor(status)),
              ]),
              const SizedBox(height: 6),
              Text(who, style: const TextStyle(fontWeight: FontWeight.w700)),
              if ('${x['customer_phone']}'.isNotEmpty) SelectableText('\u2066+${x['customer_phone']}\u2069', style: TextStyle(color: muted, fontSize: 13)),
              for (final i in asList(x['items'])) Text([nameOf(i, 'service_name'), staff[i['staff_id']] ?? ''].where((t) => t.isNotEmpty).join(' · '), style: TextStyle(color: muted)),
              if ('${x['notes']}'.isNotEmpty) Text('${x['notes']}'),
              if ('${x['status_reason']}'.isNotEmpty) Text('${x['status_reason']}', style: TextStyle(color: muted)),
              if (status == 'completed') Text(tr('payAtTill'), style: TextStyle(color: good, fontSize: 13)),
              if (steps.isNotEmpty)
                Padding(
                    padding: const EdgeInsets.only(top: 10),
                    child: Row(children: [
                      Expanded(child: Act(label: tr(status == 'completed' ? 'reopen' : 'to_${steps.first}'), outlined: status == 'completed', run: () => _step(x, steps.first, reload))),
                      if (steps.length > 1 || status == 'booked' || status == 'arrived')
                        PopupMenuButton<String>(
                            tooltip: tr('more'),
                            onSelected: (v) async {
                              if (v == 'move') {
                                final d = await go<DateTime>(context, BookingForm(app: a, day: day, appointment: x));
                                if (d != null && mounted) setState(() { day = d; turn++; });
                                return;
                              }
                              try {
                                await _step(x, v, reload);
                              } catch (e) {
                                if (context.mounted) toast(context, errText(e), bad: true);
                              }
                            },
                            itemBuilder: (_) => [
                                  if (status == 'booked' || status == 'arrived') PopupMenuItem(value: 'move', child: Text(tr('move'))),
                                  for (final s in steps.skip(1)) PopupMenuItem(value: s, child: Text(tr(s == 'arrived' ? 'bk_arrived' : 'to_$s'), style: s == 'cancelled' || s == 'no_show' ? TextStyle(color: red) : null)),
                                ]),
                    ])),
            ])));
  }
}

/// A new booking, someone who walked in, or another time for one that is there. Gives back the day it is on.
class BookingForm extends StatefulWidget {
  const BookingForm({super.key, required this.app, required this.day, this.appointment});
  final App app;
  final DateTime day;
  final J? appointment;
  @override
  State<BookingForm> createState() => _BookingFormState();
}

class _BookingFormState extends State<BookingForm> {
  late final J? old = widget.appointment;
  late DateTime day = old == null ? widget.day : DateUtils.dateOnly(kuwait(old!['starts_at']));
  late TimeOfDay time = old == null ? const TimeOfDay(hour: 10, minute: 0) : TimeOfDay.fromDateTime(kuwait(old!['starts_at']));
  late List<(int?, int?)> rows = old == null ? [(null, null)] : [for (final i in asList(old!['items'])) (i['service_id'] as int?, i['staff_id'] as int?)];
  bool walkIn = false;
  J? customer;
  int? person;
  final name = TextEditingController(), notes = TextEditingController();
  final key = newKey();
  App get a => widget.app;

  @override
  void dispose() {
    name.dispose();
    notes.dispose();
    super.dispose();
  }

  Future<J> _choices() async {
    final got = await Future.wait([a.api.get('/catalog/services'), a.api.get('/staff')]);
    return {
      'services': asList(got[0]).where((s) => s['is_active'] == true && s['business_type'] == a.branch!['business_type']).toList(),
      'staff': asList(got[1]).where((p) => p['is_active'] == true && (p['branch_ids'] as List).contains(a.branchId)).toList(),
    };
  }

  bool get _ready => rows.isNotEmpty && rows.every((r) => r.$1 != null && r.$2 != null) && (old != null || customer != null || name.text.trim().isNotEmpty);

  Future<void> _save() async {
    final items = [for (final (s, p) in rows) {'service_id': s, 'staff_id': p}];
    final at = walkIn ? DateTime.now().toUtc().toIso8601String() : kuwaitTime(day, time);
    if (old != null) {
      await a.api.patch('/booking/appointments/${old!['id']}', {'starts_at': at, 'items': items});
    } else {
      await a.api.post('/booking/appointments', {
        'branch_id': a.branchId, 'starts_at': at, 'source': walkIn ? 'walk_in' : 'reception', 'items': items, 'notes': notes.text.trim(),
        'customer_id': customer?['id'], 'beneficiary_id': person, 'walk_in_name': customer == null ? name.text.trim() : '',
      }, key);
    }
    if (!mounted) return;
    toast(context, tr('saved'));
    Navigator.pop(context, walkIn ? shopToday() : day);
  }

  void _picked(J c) {
    final family = asList(c['beneficiaries']);
    setState(() {
      customer = c;
      person = (family.where((b) => b['relation'] != 'self').firstOrNull ?? family.firstOrNull)?['id'] as int?;
    });
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(old == null ? tr('newAppointment') : '${tr('move')} · ${old!['customer_name']}')),
      body: Loaded<J>(
          load: _choices,
          builder: (context, d, _) {
            final services = asList(d['services']), staff = asList(d['staff']);
            return ListView(padding: const EdgeInsets.all(16), children: [
              if (old == null) ...[
                Wrap(spacing: 8, children: [for (final w in [false, true]) ChoiceChip(label: Text(tr(w ? 'walkIn' : 'withTime')), selected: walkIn == w, onSelected: (_) => setState(() => walkIn = w))]),
                const SizedBox(height: 12),
                if (customer != null)
                  Card(child: ListTile(title: Text('${customer!['full_name']}'), subtitle: Ltr('+${customer!['phone']}'), trailing: TextButton(onPressed: () => setState(() { customer = null; person = null; }), child: Text(tr('change')))))
                else ...[
                  if (a.can('customers.view'))
                    OutlinedButton.icon(
                        icon: const Icon(Icons.person_search), label: Text(tr('pickCustomer')),
                        onPressed: () async {
                          final c = await go<J>(context, Scaffold(appBar: AppBar(title: Text(tr('pickCustomer'))), body: Builder(builder: (c) => CustomerList(app: a, pick: (x) => Navigator.pop(c, x)))));
                          if (c != null && mounted) _picked(c);
                        }),
                  const SizedBox(height: 8),
                  TextField(controller: name, maxLength: 120, decoration: InputDecoration(labelText: tr('orName')), onChanged: (_) => setState(() {})),
                ],
                if (customer != null && asList(customer!['beneficiaries']).isNotEmpty)
                  DropdownButtonFormField<int>(
                      key: ValueKey(customer!['id']), initialValue: person, isExpanded: true, decoration: InputDecoration(labelText: tr('forWhom')),
                      items: [for (final b in asList(customer!['beneficiaries'])) DropdownMenuItem(value: b['id'] as int, child: Text('${b['full_name']} · ${tr('rel_${b['relation']}')}', overflow: TextOverflow.ellipsis))],
                      onChanged: (v) => setState(() => person = v)),
              ],
              if (!walkIn)
                Row(children: [
                  Expanded(
                      child: ListTile(
                          contentPadding: EdgeInsets.zero, title: Text(tr('date')), subtitle: Ltr(iso(day)), trailing: const Icon(Icons.calendar_today, size: 18),
                          onTap: () async {
                            final v = await showDatePicker(context: context, initialDate: day, firstDate: day.isBefore(shopToday()) ? day : shopToday(), lastDate: addDays(shopToday(), 365));
                            if (v != null) setState(() => day = DateUtils.dateOnly(v));
                          })),
                  const SizedBox(width: 12),
                  Expanded(
                      child: ListTile(
                          contentPadding: EdgeInsets.zero, title: Text(tr('time')), subtitle: Ltr('${'${time.hour}'.padLeft(2, '0')}:${'${time.minute}'.padLeft(2, '0')}'), trailing: const Icon(Icons.schedule, size: 18),
                          onTap: () async {
                            final v = await showTimePicker(context: context, initialTime: time);
                            if (v != null) setState(() => time = v);
                          })),
                ]),
              if (services.isEmpty) Empty(tr('noServices')),
              for (final (n, r) in rows.indexed) _row(n, r, services, staff),
              if (services.isNotEmpty) Align(alignment: AlignmentDirectional.centerStart, child: TextButton.icon(onPressed: () => setState(() => rows = [...rows, (null, null)]), icon: const Icon(Icons.add), label: Text(tr('addService')))),
              if (old == null) TextField(controller: notes, minLines: 1, maxLines: 4, decoration: InputDecoration(labelText: '${tr('notes')} (${tr('optional')})')),
              const SizedBox(height: 16),
              Act(label: tr('saveIt'), enabled: _ready, run: _save),
            ]);
          }));

  Widget _row(int n, (int?, int?) r, List<J> services, List<J> staff) {
    final able = staff.where((p) => (p['service_ids'] as List).contains(r.$1)).toList();
    void set((int?, int?) v) => setState(() => rows = [for (final (i, x) in rows.indexed) i == n ? v : x]);
    // a service or a person that is no longer offered shows as not chosen
    final service = services.any((s) => s['id'] == r.$1) ? r.$1 : null, who = able.any((p) => p['id'] == r.$2) ? r.$2 : null;
    return Card(
        child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Row(children: [
                Expanded(
                    child: DropdownButtonFormField<int>(
                        key: ValueKey('s$n/${rows.length}/$service'), initialValue: service, isExpanded: true, decoration: InputDecoration(labelText: tr('service')),
                        items: [for (final s in services) DropdownMenuItem(value: s['id'] as int, child: Text('${nameOf(s)} · ${tr('minutesN', {'n': s['duration_minutes']})}', overflow: TextOverflow.ellipsis))],
                        onChanged: (v) {
                          final can = staff.where((p) => (p['service_ids'] as List).contains(v)).toList();
                          set((v, can.length == 1 ? can.first['id'] as int : null));
                        })),
                if (rows.length > 1) IconButton(tooltip: tr('remove'), onPressed: () => setState(() => rows = [for (final (i, x) in rows.indexed) if (i != n) x]), icon: const Icon(Icons.close)),
              ]),
              const SizedBox(height: 8),
              if (service != null && able.isEmpty)
                Text(tr('noStaffFor'), style: TextStyle(color: red))
              else
                DropdownButtonFormField<int>(
                    key: ValueKey('p$n/$service/$who'), initialValue: who, isExpanded: true, decoration: InputDecoration(labelText: tr('withStaff')),
                    items: [for (final p in able) DropdownMenuItem(value: p['id'] as int, child: Text(staffName(p), overflow: TextOverflow.ellipsis))],
                    onChanged: service == null ? null : (v) => set((service, v))),
            ])));
  }
}
