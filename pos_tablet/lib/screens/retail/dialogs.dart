// The shop till's windows: the manager's card and approval, held carts, sizes and colours, serial numbers, and customers.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:kuw1_hardware/kuw1_hardware.dart';
import 'package:kuw1_ui/kuw1_ui.dart';

import '../../l10n.dart';
import '../../numpad.dart';
import '../../receipts.dart' show when;
import '../../retail/cart.dart';
import '../../retail/money.dart';
import '../../retail/till.dart';
import '../../state.dart';

String nm(J x) => !isAr && '${x['name_en'] ?? ''}'.isNotEmpty ? '${x['name_en']}' : '${x['name_ar'] ?? ''}';

void toast(BuildContext c, String t) { if (c.mounted) ScaffoldMessenger.of(c).showSnackBar(SnackBar(content: Text(t))); }

/// An amount or a number, always written left to right.
class Num extends StatelessWidget {
  const Num(this.text, {super.key, this.size, this.bold = true, this.color});
  final String text;
  final double? size;
  final bool bold;
  final Color? color;
  @override
  Widget build(BuildContext context) => Text(text, textDirection: TextDirection.ltr, style: TextStyle(fontSize: size, fontWeight: bold ? FontWeight.w800 : FontWeight.w500, color: color));
}

class Pill extends StatelessWidget {
  const Pill(this.text, {super.key, this.color, this.onTap});
  final String text;
  final Color? color;
  final VoidCallback? onTap;
  @override
  Widget build(BuildContext context) {
    final c = color ?? Tones.of(context).accent;
    return Material(
        color: c.withValues(alpha: .1), borderRadius: BorderRadius.circular(20),
        child: InkWell(borderRadius: BorderRadius.circular(20), onTap: onTap,
            child: Padding(padding: EdgeInsets.symmetric(horizontal: 10, vertical: onTap == null ? 3 : 9), child: Text(text, style: TextStyle(color: c, fontSize: 12, fontWeight: FontWeight.w700)))));
  }
}

class Err extends StatelessWidget {
  const Err(this.text, {super.key});
  final String? text;
  @override
  Widget build(BuildContext context) => text == null || text!.isEmpty ? const SizedBox.shrink()
      : Padding(padding: const EdgeInsets.symmetric(vertical: 6), child: Text(text!, style: TextStyle(color: Tones.of(context).bad, fontWeight: FontWeight.w600)));
}

// ---------- the manager's card ----------
const _needs = {'return': 'pos.return', 'void': 'pos.return', 'close': 'cash.variance.approve'};

/// free: go on; card: a manager's card first; no: not for this person. The server asks again; this only decides what is shown.
String cardRule(AppState a, String action) {
  final s = a.salonSettings ?? {};
  if (a.can(_needs[action]!)) return 'free';
  final on = s['till_card'] == true;
  if (action != 'return') return on && s['till_card_$action'] == true ? 'card' : 'free';
  return on ? 'card' : 'no';
}

/// Runs [run] with the headers that allow it: none when this person may do it alone, else the card a manager scans here.
/// Returns whether it was done.
Future<bool> withBoss(BuildContext context, AppState a, String action, Future<void> Function(Map<String, String> headers) run, {String label = ''}) async {
  final rule = cardRule(a, action);
  if (rule == 'no') {
    toast(context, errText('forbidden'));
    return false;
  }
  if (rule == 'free') {
    await run(const {});
    return true;
  }
  return await showDialog<bool>(context: context, barrierDismissible: false,
          builder: (_) => _CardDialog(title: tr('cardFor_$action'), label: label, withPin: a.salonSettings?['till_card_pin'] == true && action != 'void', run: run)) ?? false;
}

String _digits(String v) => plain(v).replaceAll(RegExp(r'\D'), '');

class _CardDialog extends StatefulWidget {
  const _CardDialog({required this.title, required this.label, required this.withPin, required this.run});
  final String title, label;
  final bool withPin;
  final Future<void> Function(Map<String, String>) run;
  @override
  State<_CardDialog> createState() => _CardDialogState();
}

class _CardDialogState extends State<_CardDialog> {
  final card = TextEditingController(), pin = TextEditingController();
  bool busy = false;
  String? error;

  @override
  void dispose() {
    card.dispose();
    pin.dispose();
    super.dispose();
  }

  Future<void> go() async {
    if (busy || card.text.isEmpty || (widget.withPin && pin.text.length < 4)) return;
    setState(() { busy = true; error = null; });
    try {
      await widget.run({'X-Manager-Card': _digits(card.text), if (widget.withPin) 'X-Manager-Pin': pin.text});
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (!mounted) return;
      final again = '$e' == 'card_pin_wrong' || '$e' == 'card_pin_needed';
      if ('$e' == 'no_answer') return Navigator.pop(context, true); // the till shows what to do about it
      setState(() { busy = false; error = errText(e); pin.clear(); if (!again) card.clear(); });
    }
  }

  @override
  Widget build(BuildContext context) => OnScan(
      onCode: (c) { card.text = _digits(c); setState(() {}); go(); },
      child: AlertDialog(
        title: Text(tr('cardTitle')),
        content: SizedBox(width: 380, child: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text(widget.title),
          if (widget.label.isNotEmpty) Text(widget.label, style: const TextStyle(fontWeight: FontWeight.w700)),
          const SizedBox(height: 12),
          TextField(controller: card, autofocus: true, obscureText: true, keyboardType: TextInputType.number, textDirection: TextDirection.ltr, enableSuggestions: false, autocorrect: false,
              decoration: InputDecoration(labelText: tr('cardScan')), onChanged: (_) => setState(() {}), onSubmitted: (_) => go()),
          if (widget.withPin) Padding(padding: const EdgeInsets.only(top: 10), child: PinField(controller: pin, onChanged: () => setState(() {}))),
          Err(error),
        ]))),
        actions: [
          TextButton(onPressed: busy ? null : () => Navigator.pop(context, false), child: Text(tr('cancel'))),
          FilledButton(onPressed: busy || card.text.isEmpty || (widget.withPin && pin.text.length < 4) ? null : go, child: Text(tr('approve'))),
        ],
      ));
}

class PinField extends StatelessWidget {
  const PinField({super.key, required this.controller, required this.onChanged});
  final TextEditingController controller;
  final VoidCallback onChanged;
  @override
  Widget build(BuildContext context) => TextField(controller: controller, obscureText: true, maxLength: 6, keyboardType: TextInputType.number, textDirection: TextDirection.ltr, enableSuggestions: false, autocorrect: false,
      inputFormatters: [FilteringTextInputFormatter.digitsOnly], decoration: InputDecoration(labelText: tr('pin'), counterText: ''), onChanged: (_) => onChanged());
}

/// A manager allows this cart at this total, with their PIN or their card; the cashier stays signed in.
Future<Approval?> askApproval(BuildContext context, AppState a, J cart, String total) =>
    showDialog<Approval>(context: context, builder: (_) => _ApprovalDialog(app: a, cart: cart, total: total));

class _ApprovalDialog extends StatefulWidget {
  const _ApprovalDialog({required this.app, required this.cart, required this.total});
  final AppState app;
  final J cart;
  final String total;
  @override
  State<_ApprovalDialog> createState() => _ApprovalDialogState();
}

class _ApprovalDialogState extends State<_ApprovalDialog> {
  final card = TextEditingController(), pin = TextEditingController();
  List<J>? who;
  int? id;
  bool busy = false;
  String? error;
  bool get byCard => widget.app.salonSettings?['till_card'] == true;
  bool get cardPin => widget.app.salonSettings?['till_card_pin'] == true;

  @override
  void initState() {
    super.initState();
    widget.app.api.get('/pos/approvals').then((r) { if (mounted) setState(() { who = asList(r); id = who!.firstOrNull?['id'] as int?; }); },
        onError: (_) { if (mounted) setState(() => who = []); });
  }

  @override
  void dispose() {
    card.dispose();
    pin.dispose();
    super.dispose();
  }

  bool get ready => card.text.isNotEmpty ? (!cardPin || pin.text.length >= 4) : id != null && pin.text.length >= 4;

  Future<void> go() async {
    if (busy || !ready) return;
    setState(() { busy = true; error = null; });
    final c = _digits(card.text);
    try {
      final r = asJ(await widget.app.api.post('/pos/approvals', {if (c.isEmpty) ...{'membership_id': id, 'pin': pin.text}, 'cart': widget.cart, 'kind': 'sale'}, null,
          c.isEmpty ? null : {'X-Manager-Card': c, if (cardPin) 'X-Manager-Pin': pin.text}));
      if (mounted) Navigator.pop<Approval>(context, (token: '${r['approval']}', by: '${r['by']}', total: '${r['total']}'));
    } catch (e) {
      if (mounted) setState(() { busy = false; error = errText(e); pin.clear(); if ('$e' != 'card_pin_wrong') card.clear(); });
    }
  }

  @override
  Widget build(BuildContext context) => OnScan(
      onCode: (c) { if (byCard) { card.text = _digits(c); setState(() {}); go(); } },
      child: AlertDialog(
        title: Text(tr('approvalTitle')),
        content: SizedBox(width: 380, child: who == null ? const SizedBox(height: 90, child: Center(child: CircularProgressIndicator())) : SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(children: [Expanded(child: Text(tr('total'))), Num(show(widget.total), size: 20)]),
          const SizedBox(height: 10),
          if (byCard) ...[
            TextField(controller: card, obscureText: true, keyboardType: TextInputType.number, textDirection: TextDirection.ltr, enableSuggestions: false, autocorrect: false,
                decoration: InputDecoration(labelText: tr('cardScan')), onChanged: (_) => setState(() {}), onSubmitted: (_) => go()),
            const SizedBox(height: 10),
          ],
          if (who!.isEmpty && !byCard) Text(tr('approvalNobody')),
          if (who!.isNotEmpty) ...[
            Text(tr('approvalHelp')),
            const SizedBox(height: 10),
            if (card.text.isEmpty) DropdownButtonFormField<int>(initialValue: id, isExpanded: true, decoration: InputDecoration(labelText: tr('manager')),
                items: [for (final m in who!) DropdownMenuItem(value: m['id'] as int, child: Text('${m['name']}'))], onChanged: (v) => setState(() => id = v)),
          ],
          if (who!.isNotEmpty || (byCard && cardPin)) Padding(padding: const EdgeInsets.only(top: 10), child: PinField(controller: pin, onChanged: () => setState(() {}))),
          Err(error),
        ]))),
        actions: [TextButton(onPressed: () => Navigator.pop(context), child: Text(tr('cancel'))), FilledButton(onPressed: ready && !busy ? go : null, child: Text(tr('approve')))],
      ));
}

// ---------- held carts ----------
Future<void> showHeld(BuildContext context, Till t) => showDialog<void>(context: context, builder: (_) => _HeldDialog(till: t));

class _HeldDialog extends StatefulWidget {
  const _HeldDialog({required this.till});
  final Till till;
  @override
  State<_HeldDialog> createState() => _HeldDialogState();
}

class _HeldDialogState extends State<_HeldDialog> {
  List<J>? rows;
  String? error;
  Till get t => widget.till;

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    try {
      final r = asList(await t.api.get('/pos/held?branch_id=${t.branch}'));
      if (mounted) setState(() => rows = r);
    } catch (e) {
      if (mounted) setState(() { rows ??= []; error = errText(e); });
    }
  }

  String name(J h) {
    final c = asJ(h['cart']);
    return '${h['label']}'.isNotEmpty ? '${h['label']}' : '${(c['customer'] as Map?)?['full_name'] ?? '${(c['lines'] as List).length} ${tr('items')}'}';
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(tr('held')),
        content: SizedBox(width: 460, child: rows == null ? const SizedBox(height: 120, child: Center(child: CircularProgressIndicator())) : Column(mainAxisSize: MainAxisSize.min, children: [
          Err(error),
          if (rows!.isEmpty && error == null) Padding(padding: const EdgeInsets.all(16), child: Text(tr('noHeld'))),
          Flexible(child: ListView(shrinkWrap: true, children: [
            for (final h in rows!)
              ListTile(
                contentPadding: EdgeInsets.zero,
                title: Text(name(h), style: const TextStyle(fontWeight: FontWeight.w700)),
                subtitle: Text('${show(h['total'])} · ${when(h['created_at'] as String?)} · ${h['created_by_name']}'),
                onTap: () => resume(h),
                trailing: Row(mainAxisSize: MainAxisSize.min, children: [
                  TextButton(onPressed: () => resume(h), child: Text(tr('resume'))),
                  IconButton(tooltip: tr('remove'), icon: const Icon(Icons.delete_outline), onPressed: () => drop(h)),
                ]),
              ),
          ])),
        ])),
        actions: [TextButton(onPressed: () => Navigator.pop(context), child: Text(tr('done')))],
      );

  Future<void> resume(J h) async {
    try {
      await t.resume(h);
      if (mounted) Navigator.pop(context);
    } catch (e) {
      if (mounted) setState(() => error = errText(e));
      load();
    }
  }

  Future<void> drop(J h) async {
    try {
      await withBoss(context, t.a, 'void', (headers) => t.api.post('/pos/held/${h['id']}/cancel', null, null, headers), label: name(h));
    } catch (e) {
      if (mounted) setState(() => error = errText(e));
    }
    load();
  }
}

// ---------- sizes and colours ----------
Future<J?> pickVariant(BuildContext context, Till t, J model) => showDialog<J>(context: context, builder: (_) => _VariantDialog(till: t, model: model));

class _VariantDialog extends StatefulWidget {
  const _VariantDialog({required this.till, required this.model});
  final Till till;
  final J model;
  @override
  State<_VariantDialog> createState() => _VariantDialogState();
}

class _VariantDialogState extends State<_VariantDialog> {
  List<J>? rows;
  String? error;
  final want = <String, String>{};

  @override
  void initState() {
    super.initState();
    widget.till.api.get('/retail/products?till=true&parent=${widget.model['id']}&branch_id=${widget.till.branch}&page_size=200').then(
        (r) { if (mounted) setState(() => rows = asList(asJ(r)['results'])); }, onError: (e) { if (mounted) setState(() { rows = []; error = errText(e); }); });
  }

  static Map at(J v) => (v['attributes'] as Map?) ?? {};
  bool fits(J v, [String? but]) => want.entries.every((e) => e.key == but || '${at(v)[e.key]}' == e.value);
  static bool there(J v) => v['stocked'] != true || safe(v['stock']) > zero;

  @override
  Widget build(BuildContext context) {
    final all = rows ?? [], axes = <String>{for (final v in all) ...at(v).keys.map((k) => '$k')}.toList();
    final hits = all.where(fits).toList(), one = hits.length == 1 && axes.every(want.containsKey) ? hits.single : null;
    return AlertDialog(
      title: Text(nm(widget.model)),
      content: SizedBox(width: 420, child: rows == null ? const SizedBox(height: 120, child: Center(child: CircularProgressIndicator())) : SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Err(error),
        if (all.isEmpty && error == null) Text(tr('noMatch')),
        for (final x in axes) ...[
          Padding(padding: const EdgeInsets.only(top: 8, bottom: 4), child: Text(x == 'size' ? (isAr ? 'المقاس' : 'Size') : x == 'color' ? (isAr ? 'اللون' : 'Colour') : x)),
          Wrap(spacing: 8, runSpacing: 8, children: [
            for (final v in {for (final r in all) '${at(r)[x] ?? ''}'}..remove(''))
              Opacity(opacity: all.any((r) => '${at(r)[x]}' == v && fits(r, x) && there(r)) ? 1 : .45,
                  child: ChoiceChip(label: Text(v), selected: want[x] == v, onSelected: (on) => setState(() => on ? want[x] = v : want.remove(x)))),
          ]),
        ],
        if (axes.isEmpty) for (final v in all) ListTile(title: Text(nm(v)), trailing: Num(show(v['sale_price']), size: 15), onTap: () => Navigator.pop(context, v)),
        if (one != null) Padding(padding: const EdgeInsets.only(top: 14), child: Row(children: [
          Expanded(child: Text('${tr('inStock')} ${trimQty('${one['stock'] ?? '—'}')}')),
          Num(one['sale_price'] == null ? tr('openPrice') : show(one['sale_price']), size: 18),
        ])),
      ]))),
      actions: [TextButton(onPressed: () => Navigator.pop(context), child: Text(tr('cancel'))), if (axes.isNotEmpty) FilledButton(onPressed: one == null ? null : () => Navigator.pop(context, one), child: Text(tr('addToCart')))],
    );
  }
}

// ---------- serial numbers ----------
/// Which pieces: scanned, or picked from what is on the shelf by whoever may see the stock. [need]: how many, when that is fixed.
Future<List<String>?> pickPieces(BuildContext context, Till t, J product, List<String> now, {int? need}) =>
    showDialog<List<String>>(context: context, builder: (_) => _PiecesDialog(till: t, product: product, now: now, need: need));

class _PiecesDialog extends StatefulWidget {
  const _PiecesDialog({required this.till, required this.product, required this.now, this.need});
  final Till till;
  final J product;
  final List<String> now;
  final int? need;
  @override
  State<_PiecesDialog> createState() => _PiecesDialogState();
}

class _PiecesDialogState extends State<_PiecesDialog> {
  late final v = [...widget.now];
  final box = TextEditingController();
  List<String> known = [];

  @override
  void initState() {
    super.initState();
    final t = widget.till;
    if (t.a.can('inventory.view') && widget.product['track_serial'] == true) {
      t.api.get('/stock/serials?branch_id=${t.branch}&warehouse_id=0&product_id=${widget.product['id']}&status=in_stock&page_size=200').then(
          (r) { if (mounted) setState(() => known = [for (final s in asList(asJ(r)['results'])) '${s['serial']}']); }, onError: (_) {});
    }
  }

  @override
  void dispose() {
    box.dispose();
    super.dispose();
  }

  void add(String raw) => setState(() {
        for (final s in raw.toUpperCase().split(RegExp(r'[\s,;]+'))) { if (s.isNotEmpty && !v.contains(s)) v.add(s); }
        box.clear();
      });

  @override
  Widget build(BuildContext context) => OnScan(
      onCode: add,
      child: AlertDialog(
        title: Text('${tr('serials')}: ${nm(widget.product)}'),
        content: SizedBox(width: 440, child: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          TextField(controller: box, autofocus: true, textDirection: TextDirection.ltr, decoration: InputDecoration(labelText: tr('scanSerial'), suffixText: widget.need == null ? '${v.length}' : '${v.length} / ${widget.need}'), onSubmitted: add),
          const SizedBox(height: 10),
          Wrap(spacing: 6, runSpacing: 6, children: [for (final s in v) InputChip(label: Text(s, textDirection: TextDirection.ltr), selected: true, showCheckmark: false, onDeleted: () => setState(() => v.remove(s)))]),
          if (known.any((s) => !v.contains(s))) const Divider(),
          Wrap(spacing: 6, runSpacing: 6, children: [for (final s in known.where((s) => !v.contains(s)).take(60)) ActionChip(label: Text(s, textDirection: TextDirection.ltr), onPressed: () => add(s))]),
        ]))),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: Text(tr('cancel'))),
          FilledButton(onPressed: v.isEmpty || (widget.need != null && v.length != widget.need) ? null : () => Navigator.pop(context, v), child: Text(tr('done'))),
        ],
      ));
}

// ---------- customers ----------
/// Finds a customer by name or number, or adds one. Without internet, among those saved here.
Future<J?> pickCustomer(BuildContext context, Till t) => showDialog<J>(context: context, builder: (_) => _CustomerDialog(till: t));

class _CustomerDialog extends StatefulWidget {
  const _CustomerDialog({required this.till});
  final Till till;
  @override
  State<_CustomerDialog> createState() => _CustomerDialogState();
}

class _CustomerDialogState extends State<_CustomerDialog> {
  final q = TextEditingController(), name = TextEditingController(), phone = TextEditingController();
  List<J> found = [];
  bool adding = false, busy = false;
  String? error;
  Timer? wait;
  Till get t => widget.till;

  @override
  void dispose() {
    wait?.cancel();
    for (final c in [q, name, phone]) { c.dispose(); }
    super.dispose();
  }

  void search(String raw) {
    wait?.cancel();
    final v = raw.trim();
    if (v.length < 2) return setState(() => found = []);
    if (t.offline) {
      return setState(() => found = (t.shop?.customers ?? []).where((c) => '${c['full_name']} ${c['phone']}'.toLowerCase().contains(v.toLowerCase())).take(20).toList());
    }
    wait = Timer(const Duration(milliseconds: 300), () async {
      try {
        final r = asList(await t.api.get('/customers?q=${Uri.encodeQueryComponent(v)}'));
        if (mounted && q.text.trim() == v) setState(() { found = r.take(20).toList(); error = null; });
      } catch (e) {
        if (mounted) setState(() => error = errText(e));
      }
    });
  }

  Future<void> create() async {
    setState(() { busy = true; error = null; });
    try {
      final c = asJ(await t.api.post('/customers', {'full_name': name.text.trim(), 'phone': phone.text.trim(), 'add_self': false}));
      if (mounted) Navigator.pop(context, c);
    } catch (e) {
      if (mounted) setState(() { busy = false; error = errText(e); });
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(tr(adding ? 'newCustomer' : 'customer')),
        content: SizedBox(width: 420, child: adding
            ? Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                TextField(controller: name, autofocus: true, decoration: InputDecoration(labelText: tr('fullName')), onChanged: (_) => setState(() {})),
                const SizedBox(height: 10),
                NumField(controller: phone, keyboardType: TextInputType.phone, decoration: InputDecoration(labelText: tr('phone'), hintText: '5xxxxxxx'), onChanged: (_) => setState(() {})),
                Err(error),
              ])
            : Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                TextField(controller: q, autofocus: true, onChanged: search, decoration: InputDecoration(prefixIcon: const Icon(Icons.search), hintText: tr('customerSearch'))),
                Err(error),
                Flexible(child: ListView(shrinkWrap: true, children: [
                  for (final c in found) ListTile(contentPadding: EdgeInsets.zero, title: Text('${c['full_name']}'), subtitle: Text('+${c['phone']}', textDirection: TextDirection.ltr, textAlign: isAr ? TextAlign.right : TextAlign.left), onTap: () => Navigator.pop(context, c)),
                ])),
              ])),
        actions: [
          if (!adding && !t.offline && t.a.can('customers.manage'))
            TextButton(onPressed: () => setState(() { adding = true; error = null; final d = q.text.replaceAll(RegExp(r'\D'), ''); d.length >= 8 ? phone.text = d : name.text = q.text.trim(); }), child: Text(tr('newCustomer'))),
          TextButton(onPressed: () => adding ? setState(() => adding = false) : Navigator.pop(context), child: Text(tr('cancel'))),
          if (adding) FilledButton(onPressed: busy || name.text.trim().isEmpty || phone.text.isEmpty ? null : create, child: Text(tr('add'))),
        ],
      );
}

/// Types a number on the pad. Null when it was left.
Future<String?> typeNumber(BuildContext context, String title, String now, {bool decimal = true}) async {
  final c = TextEditingController(text: now), ok = await showNumPad(context, c, title: title, decimal: decimal), v = c.text;
  c.dispose();
  return ok ? v : null;
}

/// What the line sells it in: "Carton", or the product's own unit.
String unitOf(CartLine l) => l.unit != null ? nm(l.unit!) : !isAr && '${l.product['unit_name_en'] ?? ''}'.isNotEmpty ? '${l.product['unit_name_en']}' : '${l.product['unit_name'] ?? ''}';
