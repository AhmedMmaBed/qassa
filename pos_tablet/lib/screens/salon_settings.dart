// Salon settings from the tablet: what the paper receipt and the WhatsApp receipt say,
// the KNET approval number and the country code. Saved on the server for every till.
import 'package:flutter/material.dart';

import '../l10n.dart';
import '../receipts.dart';
import '../state.dart';
import '../numpad.dart';

class SalonSettingsScreen extends StatefulWidget {
  final AppState app;
  const SalonSettingsScreen({super.key, required this.app});
  @override
  State<SalonSettingsScreen> createState() => _SalonSettingsScreenState();
}

class _SalonSettingsScreenState extends State<SalonSettingsScreen> {
  AppState get a => widget.app;
  final c = <String, TextEditingController>{};
  final b = <String, bool>{};
  bool busy = false, waOk = false;
  String side = 'ar';
  TextEditingController? focused;

  static const texts = ['receipt_header_ar', 'receipt_header_en', 'receipt_footer_ar', 'receipt_footer_en',
      'commercial_registration', 'phone_country_code'];
  static const flags = ['knet_reference', 'show_customer_on_receipt', 'show_payments_on_receipt', 'show_staff_on_receipt'];
  static const fields = ['salon', 'branch', 'customer', 'number', 'date', 'total', 'cr'];

  @override
  void initState() {
    super.initState();
    for (final k in [...texts, 'receipt_template_ar', 'receipt_template_en']) { c[k] = TextEditingController(); }
    load();
  }

  Future<void> load() async {
    setState(() => busy = true);
    try {
      final s = asJ(await a.api.get('/salon-settings'));
      for (final k in texts) { c[k]!.text = '${s[k] ?? ''}'; }
      for (final k in flags) { b[k] = s[k] != false; }
      try {
        final w = asJ(await a.api.get('/whatsapp/auto-settings'));
        for (final l in ['ar', 'en']) {
          final t = '${w['receipt_template_$l'] ?? ''}';
          c['receipt_template_$l']!.text = t.isEmpty ? '${w['receipt_default_$l'] ?? ''}' : t;
        }
        waOk = true;
      } catch (_) {}
    } catch (e) { _toast(errText(e)); }
    if (mounted) setState(() => busy = false);
  }

  Future<void> save() async {
    setState(() => busy = true);
    try {
      await a.api.patch('/salon-settings', {
        for (final k in texts) k: c[k]!.text,
        for (final k in flags) k: b[k] ?? true,
      });
      await a.refreshSettings();
      if (waOk) {
        await a.api.patch('/whatsapp/auto-settings',
            {for (final l in ['ar', 'en']) 'receipt_template_$l': c['receipt_template_$l']!.text});
      }
      _toast(tr('saved'));
    } catch (e) { _toast(errText(e)); }
    if (mounted) setState(() => busy = false);
  }

  void _toast(String t) { if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t))); }

  void insert(String f) {
    final t = focused;
    if (t == null) return;
    final sel = t.selection.isValid ? t.selection : TextSelection.collapsed(offset: t.text.length);
    final s = '{$f}';
    t.text = t.text.replaceRange(sel.start, sel.end, s);
    t.selection = TextSelection.collapsed(offset: sel.start + s.length);
    setState(() {});
  }

  Widget box(String key, String label, {int lines = 3}) => Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: Focus(
          onFocusChange: (f) { if (f) focused = c[key]; },
          child: TextField(controller: c[key], minLines: lines, maxLines: lines + 4, maxLength: 300,
              onChanged: (_) => setState(() {}),
              decoration: InputDecoration(border: const OutlineInputBorder(), labelText: label)),
        ),
      );

  Widget preview() {
    final v = {
      'salon': a.salonName, 'branch': a.name(a.branch ?? {}), 'customer': side == 'ar' ? 'سارة' : 'Sara',
      'number': 'INV-1024', 'date': '14/12 18:30', 'total': '12.500', 'cr': c['commercial_registration']!.text,
    };
    final top = fillReceipt(c['receipt_header_$side']!.text, v), bottom = fillReceipt(c['receipt_footer_$side']!.text, v);
    return Container(
      width: 300, padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(color: Colors.white, border: Border.all(color: Colors.black26)),
      child: DefaultTextStyle(
        style: const TextStyle(color: Colors.black, fontSize: 13, fontFamily: 'monospace'),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text(v['salon']!, textAlign: TextAlign.center, style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 16)),
          if (top.isNotEmpty) Text(top, textAlign: TextAlign.center),
          const Divider(color: Colors.black54),
          Text('INV-1024   14/12 18:30'),
          if (b['show_customer_on_receipt'] ?? true) Text('${tr('custLabel')}: ${v['customer']}'),
          const Divider(color: Colors.black54),
          Text(side == 'ar' ? 'قص شعر          8.000' : 'Haircut          8.000'),
          Text(side == 'ar' ? 'سشوار           4.500' : 'Blow-dry         4.500'),
          const Divider(color: Colors.black54),
          Text('${tr('total')}  12.500', style: const TextStyle(fontWeight: FontWeight.w800)),
          if (b['show_payments_on_receipt'] ?? true) const Text('KNET  12.500'),
          if (bottom.isNotEmpty) ...[const Divider(color: Colors.black54), Text(bottom, textAlign: TextAlign.center)],
        ]),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final head = Theme.of(context).textTheme.titleMedium!.copyWith(fontWeight: FontWeight.w800);
    return Scaffold(
      appBar: AppBar(title: Text(tr('salonSettings')), actions: [
        Padding(padding: const EdgeInsets.all(8),
            child: FilledButton.icon(onPressed: busy ? null : save, icon: const Icon(Icons.save), label: Text(tr('save')))),
      ]),
      body: busy && c['phone_country_code']!.text.isEmpty
          ? const Center(child: CircularProgressIndicator())
          : ListView(padding: const EdgeInsets.all(20), children: [
              Text(tr('paperReceipt'), style: head),
              const SizedBox(height: 8),
              SegmentedButton<String>(
                segments: const [ButtonSegment(value: 'ar', label: Text('العربية')), ButtonSegment(value: 'en', label: Text('English'))],
                selected: {side}, onSelectionChanged: (x) => setState(() => side = x.first)),
              const SizedBox(height: 8),
              Text(tr('fieldsHelp'), style: const TextStyle(fontSize: 13)),
              Wrap(spacing: 6, children: [for (final f in fields) ActionChip(label: Text('{$f}'), onPressed: () => insert(f))]),
              const SizedBox(height: 12),
              Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Expanded(child: Column(children: [
                  box('receipt_header_$side', tr('rcptTop')),
                  box('receipt_footer_$side', tr('rcptBottom')),
                  box('commercial_registration', tr('crFull'), lines: 1),
                  SwitchListTile(value: b['show_customer_on_receipt'] ?? true, title: Text(tr('showCustomer')),
                      onChanged: (x) => setState(() => b['show_customer_on_receipt'] = x)),
                  SwitchListTile(value: b['show_payments_on_receipt'] ?? true, title: Text(tr('showPayments')),
                      onChanged: (x) => setState(() => b['show_payments_on_receipt'] = x)),
                  SwitchListTile(value: b['show_staff_on_receipt'] ?? true, title: Text(tr('showStaff')),
                      onChanged: (x) => setState(() => b['show_staff_on_receipt'] = x)),
                ])),
                const SizedBox(width: 20),
                preview(),
              ]),
              const Divider(height: 40),
              Text(tr('payments'), style: head),
              SwitchListTile(value: b['knet_reference'] ?? true, title: Text(tr('knetRefSetting')),
                  onChanged: (x) => setState(() => b['knet_reference'] = x)),
              const SizedBox(height: 8),
              SizedBox(width: 220, child: NumField(controller: c['phone_country_code'], keyboardType: TextInputType.number,
                  decoration: InputDecoration(border: const OutlineInputBorder(), labelText: tr('countryCode'), prefixText: '+'))),
              const Divider(height: 40),
              _PayMethods(app: a),
              if (waOk) ...[
                const Divider(height: 40),
                Text(tr('waMessage'), style: head),
                const SizedBox(height: 8),
                Text('{salon} {branch} {customer} {number} {date} {services} {total} {paid} {points}',
                    textDirection: TextDirection.ltr, style: const TextStyle(fontSize: 13)),
                const SizedBox(height: 8),
                box('receipt_template_$side', side == 'ar' ? 'العربية' : 'English', lines: 6),
              ],
            ]),
    );
  }
}


/// The salon's own payment methods (Tabby, Deema…): added here, they show as buttons at every till right away.
class _PayMethods extends StatefulWidget {
  const _PayMethods({required this.app});
  final AppState app;
  @override
  State<_PayMethods> createState() => _PayMethodsState();
}

class _PayMethodsState extends State<_PayMethods> {
  AppState get a => widget.app;

  Future<void> edit([J? m]) async {
    final ar = TextEditingController(text: '${m?['name_ar'] ?? ''}'), en = TextEditingController(text: '${m?['name_en'] ?? ''}');
    var needsRef = m?['needs_reference'] == true, active = m?['is_active'] != false;
    await showDialog<void>(context: context, builder: (d) => StatefulBuilder(builder: (d, set) => AlertDialog(
      title: Text(m == null ? tr('addMethod') : '${m['name_ar']}'),
      content: SizedBox(width: 420, child: Column(mainAxisSize: MainAxisSize.min, children: [
        TextField(controller: ar, autofocus: true, decoration: InputDecoration(border: const OutlineInputBorder(), labelText: tr('nameAr'), hintText: 'تابي')),
        const SizedBox(height: 10),
        TextField(controller: en, textDirection: TextDirection.ltr, decoration: InputDecoration(border: const OutlineInputBorder(), labelText: tr('nameEn'), hintText: 'Tabby')),
        SwitchListTile(value: needsRef, title: Text(tr('methodNeedsRef')), onChanged: (x) => set(() => needsRef = x)),
        if (m != null) SwitchListTile(value: active, title: Text(tr('active')), onChanged: (x) => set(() => active = x)),
      ])),
      actions: [
        TextButton(onPressed: () => Navigator.pop(d), child: Text(tr('cancel'))),
        FilledButton(onPressed: () async {
          if (ar.text.trim().isEmpty) return;
          try {
            final body = {'name_ar': ar.text.trim(), 'name_en': en.text.trim(), 'needs_reference': needsRef, 'is_active': active};
            if (m == null) {
              await a.api.post('/pos/payment-methods', body);
            } else {
              await a.api.patch('/pos/payment-methods/${m['id']}', body);
            }
            await a.refreshSettings();
            if (d.mounted) Navigator.pop(d);
            if (mounted) setState(() {});
          } catch (e) {
            if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(errText(e))));
          }
        }, child: Text(tr('save'))),
      ],
    )));
  }

  @override
  Widget build(BuildContext context) {
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Row(children: [
        Text(tr('payMethods'), style: Theme.of(context).textTheme.titleMedium!.copyWith(fontWeight: FontWeight.w800)),
        const Spacer(),
        OutlinedButton.icon(onPressed: () => edit(), icon: const Icon(Icons.add), label: Text(tr('addMethod'))),
      ]),
      Text(tr('payMethodsHelp'), style: const TextStyle(fontSize: 13)),
      const SizedBox(height: 6),
      Wrap(spacing: 8, runSpacing: 8, children: [
        Chip(label: Text('${method('cash')} · ${method('knet')}')),
        for (final m in a.payMethods) InputChip(
          label: Text('${m['name_ar']}${m['is_active'] == true ? '' : ' (—)'}'),
          avatar: Icon(m['is_active'] == true ? Icons.check_circle : Icons.pause_circle, size: 18),
          onPressed: () => edit(m)),
      ]),
    ]);
  }
}
