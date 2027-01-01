import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:package_info_plus/package_info_plus.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'core/app.dart';
import 'core/count_queue.dart';
import 'core/l10n.dart';
import 'core/label.dart';
import 'package:kuw1_hardware/kuw1_hardware.dart';
import 'stock/lookup.dart' show labelSetup;
import 'devices.dart';
import 'ui/kit.dart';
import 'ui/look.dart';

class SettingsScreen extends StatefulWidget {
  const SettingsScreen({super.key, required this.app, required this.signedOut});
  final App app;
  final VoidCallback signedOut;
  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  String engine = '', tried = '', version = '';
  final action = TextEditingController(), extra = TextEditingController(), ip = TextEditingController();
  LabelSetup label = const LabelSetup();

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final p = await SharedPreferences.getInstance(), l = await labelSetup();
    if (!mounted) return;
    setState(() {
      engine = p.getString('engine') ?? '';
      action.text = p.getString('engine.action') ?? '';
      extra.text = p.getString('engine.extra') ?? '';
      label = l;
      ip.text = l.ip;
    });
    final v = await PackageInfo.fromPlatform();
    if (mounted) setState(() => version = '${v.version} (${v.buildNumber})');
  }

  Future<void> _engine() async {
    final p = await SharedPreferences.getInstance();
    await p.setString('engine', engine);
    await p.setString('engine.action', action.text.trim());
    await p.setString('engine.extra', extra.text.trim());
    await ScanHub.it.listenToEngine();
  }

  Future<void> _label({bool? zpl, int? dpi, int? w, int? h}) async {
    final l = LabelSetup(zpl: zpl ?? label.zpl, dpi: dpi ?? label.dpi, width: w ?? label.width, height: h ?? label.height, gap: label.gap, ip: latin(ip.text).trim());
    setState(() => label = l);
    await (await SharedPreferences.getInstance()).setString('label', jsonEncode(l.toJson()));
  }

  Future<void> _logout() async {
    final a = widget.app;
    await a.outbox.flush();
    final left = a.outbox.waiting + a.outbox.failed + await CountQueue.left(a.api.host);
    if (!mounted) return;
    if (left > 0 && !await ask(context, tr('logoutLeft', {'n': left}), yes: tr('logout'), danger: true)) return;
    await a.logout();
    widget.signedOut();
  }

  static const sizes = [(40, 25), (50, 25), (50, 30), (58, 40), (100, 50)];

  @override
  Widget build(BuildContext context) {
    final a = widget.app, preset = engines.where((e) => e.id == engine).firstOrNull;
    return OnScan(
        onCode: (c) => setState(() => tried = c),
        child: ListView(padding: const EdgeInsets.all(12), children: [
          Card(child: ListTile(title: Text('${a.me?['full_name'] ?? ''}', style: const TextStyle(fontWeight: FontWeight.w800)), subtitle: Text('${a.membership?['tenant_name'] ?? ''} · ${nameOf(a.branch)}'))),
          Title2(tr('language')),
          SegmentedButton<String>(segments: const [ButtonSegment(value: 'ar', label: Text('العربية')), ButtonSegment(value: 'en', label: Text('English'))], selected: {lang.value}, onSelectionChanged: (v) => setLang(v.first)),
          if (a.stockWork) ...[
            Title2(tr('scanner')),
            DropdownButtonFormField<String>(
                key: ValueKey('e$engine'), initialValue: engine, isExpanded: true,
                items: [DropdownMenuItem(value: '', child: Text(tr('scannerNone'))), for (final e in engines) DropdownMenuItem(value: e.id, child: Text(e.name)), DropdownMenuItem(value: 'custom', child: Text(tr('scannerOther')))],
                onChanged: (v) { setState(() => engine = v ?? ''); _engine(); }),
            if (preset != null) Padding(padding: const EdgeInsets.all(8), child: Text('${tr('scannerHelp')}\n\u2066${preset.action}\u2069', style: TextStyle(color: muted))),
            if (engine == 'custom') ...[
              const SizedBox(height: 8),
              TextField(controller: action, textDirection: TextDirection.ltr, decoration: InputDecoration(labelText: tr('scannerAction')), onChanged: (_) => _engine()),
              const SizedBox(height: 8),
              TextField(controller: extra, textDirection: TextDirection.ltr, decoration: InputDecoration(labelText: tr('scannerExtra')), onChanged: (_) => _engine()),
            ],
            Card(child: ListTile(leading: const Icon(Icons.qr_code_scanner), title: Ltr(tried.isEmpty ? tr('scannerTest') : tried))),
            Title2(tr('printer')),
            TextField(controller: ip, textDirection: TextDirection.ltr, decoration: InputDecoration(labelText: tr('printerIp'), hintText: '192.168.1.50'), onChanged: (_) => _label()),
            const SizedBox(height: 8),
            Wrap(spacing: 8, children: [
              for (final z in [false, true]) ChoiceChip(label: Text(z ? 'ZPL (Zebra)' : 'TSPL (TSC, Xprinter)'), selected: label.zpl == z, onSelected: (_) => _label(zpl: z)),
              for (final d in [203, 300]) ChoiceChip(label: Text('$d dpi'), selected: label.dpi == d, onSelected: (_) => _label(dpi: d)),
            ]),
            Padding(padding: const EdgeInsets.only(top: 8), child: Text(tr('labelSize'), style: TextStyle(color: muted))),
            Wrap(spacing: 8, children: [for (final (w, h) in sizes) ChoiceChip(label: Ltr('$w×$h'), selected: label.width == w && label.height == h, onSelected: (_) => _label(w: w, h: h))]),
            Title2(tr('products')),
            Card(
                child: ListTile(
                    title: Text(tr('productsN', {'n': a.catalog.products.length, 'd': when(a.catalog.at?.toIso8601String())})),
                    trailing: Act(label: tr('refresh'), outlined: true, run: () async {
                      final ok = await a.refreshCatalog();
                      if (context.mounted) toast(context, ok ? tr('saved') : tr('offlineBanner'), bad: !ok);
                    }))),
          ],
          Title2(tr('look')),
          ValueListenableBuilder(valueListenable: look, builder: (_, mode, _) => Wrap(spacing: 8, children: [for (final m in ThemeMode.values) ChoiceChip(label: Text(tr('look_${m.name}')), selected: m == mode, onSelected: (_) => setLook(m))])),
          const SizedBox(height: 12),
          Card(child: ListTile(leading: Icon(Icons.devices, color: accent), title: Text(tr('devices')), trailing: const Icon(Icons.chevron_right), onTap: () => go(context, DevicesScreen(app: a)))),
          const SizedBox(height: 24),
          Act(label: tr('logout'), icon: Icons.logout, outlined: true, danger: true, run: _logout),
          const Center(child: PrivacyButton()),
          Padding(padding: const EdgeInsets.all(12), child: Text('${tr('version')} \u2066$version\u2069', textAlign: TextAlign.center, style: TextStyle(color: muted))),
        ]));
  }
}
