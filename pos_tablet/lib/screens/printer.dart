// Printer setup on this tablet: how it is connected, which printer, paper width, and a test print.
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:kuw1_hardware/kuw1_hardware.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:print_bluetooth_thermal/print_bluetooth_thermal.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:url_launcher/url_launcher.dart';

import '../l10n.dart';
import '../printer.dart';
import '../state.dart';
import 'salon_settings.dart';
import 'sync.dart';

/// Both stores ask for the privacy policy inside the app as well as on the listing.
Future<void> openPrivacy() => launchUrl(Uri.parse('https://kuw1.com/privacy'), mode: LaunchMode.externalApplication);

/// Printer setup on this tablet: how it is connected, which printer, paper width, and a test print.
class PrinterScreen extends StatefulWidget {
  const PrinterScreen({super.key, required this.host, required this.onReset, this.app});
  final String host;
  final AppState? app;
  final VoidCallback onReset;
  @override
  State<PrinterScreen> createState() => _PrinterScreenState();
}

class _PrinterScreenState extends State<PrinterScreen> {
  PrinterSettings? s;
  List<(String name, String address)> found = [];
  bool busy = false, drawer = false;
  String engine = '', tried = '';
  final addr = TextEditingController();

  @override
  void dispose() {
    addr.dispose();
    super.dispose();
  }

  @override
  void initState() {
    super.initState();
    SharedPreferences.getInstance().then((p) { if (mounted) setState(() { drawer = p.getBool('drawer') ?? false; engine = p.getString('engine') ?? ''; }); });
    PrinterSettings.load().then((v) => setState(() { s = v; addr.text = v.address; }));
  }

  void toast(String t) => ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t)));

  Future<void> search() async {
    setState(() { busy = true; found = []; });
    try {
      if (s!.link == Link.bluetooth) {
        if (Platform.isAndroid) await [Permission.bluetoothConnect, Permission.bluetoothScan].request();
        if (!await PrintBluetoothThermal.bluetoothEnabled) { toast(tr('btOff')); return; }
        found = await bluetoothPrinters();
        if (found.isEmpty) toast(Platform.isAndroid ? tr('pairFirst') : tr('noBt'));
      } else if (s!.link == Link.usb) {
        final l = await usbPrinters();
        found = l.map((d) => ('${d['name']}', '${d['vendorId']}:${d['productId']}')).toList();
        if (found.isEmpty) toast(tr('noUsb'));
      }
    } catch (e) {
      toast('$e');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> save() async {
    s!.address = addr.text.trim();
    await s!.save();
    toast(tr('saved'));
  }

  Future<void> test() async {
    await save();
    setState(() => busy = true);
    try {
      await printRows(s!, testRows());
      toast(tr('printed'));
    } catch (e) {
      toast('${tr('printFailed')}: $e');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final v = s;
    return Scaffold(
      appBar: AppBar(title: Text(tr('printer'))),
      body: v == null
          ? const Center(child: CircularProgressIndicator())
          : ListView(padding: const EdgeInsets.all(20), children: [
              if (widget.app != null && widget.app!.api.device == null) Card(color: const Color(0xFFFFF4E5), child: ListTile(
                leading: const Icon(Icons.tablet_android_outlined),
                title: Text(tr('tabletNotRegistered')),
                subtitle: Text(tr('tabletNotRegisteredHelp')),
              )),
              if (widget.app != null) Card(child: ListTile(
                leading: const Icon(Icons.storefront_outlined),
                title: Text(tr('salonSettings')),
                subtitle: Text(widget.app!.can('org.manage') ? '${tr('paperReceipt')} · ${tr('waMessage')} · KNET' : tr('ownerOnly')),
                trailing: const Icon(Icons.chevron_right),
                enabled: widget.app!.can('org.manage'),
                onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => SalonSettingsScreen(app: widget.app!))),
              )),
              if (widget.app != null) Card(child: ListTile(
                leading: const Icon(Icons.sync), title: Text(tr('sync')), trailing: const Icon(Icons.chevron_right),
                subtitle: Text('${widget.app!.pending} ${tr('pendingN')}'),
                onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => SyncScreen(app: widget.app!))),
              )),
              if (widget.app?.isShop ?? false) ...[
                const SizedBox(height: 16),
                Text(tr('scanner'), style: const TextStyle(fontWeight: FontWeight.w700)),
                const SizedBox(height: 8),
                if (Platform.isAndroid) DropdownButtonFormField<String>(
                    key: ValueKey(engine), initialValue: engines.any((e) => e.id == engine) ? engine : '', isExpanded: true,
                    items: [DropdownMenuItem(value: '', child: Text(tr('scannerNone'))), for (final e in engines) DropdownMenuItem(value: e.id, child: Text(e.name))],
                    onChanged: (v) async { await (await SharedPreferences.getInstance()).setString('engine', v ?? ''); await ScanHub.it.listenToEngine(); if (mounted) setState(() => engine = v ?? ''); }),
                OnScan(onCode: (c) => setState(() => tried = c), child: Card(child: ListTile(leading: const Icon(Icons.qr_code_scanner), title: Text(tried.isEmpty ? tr('scannerTest') : tried)))),
              ],
              const SizedBox(height: 16),
              Text(tr('link'), style: const TextStyle(fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              SegmentedButton<Link>(
                segments: [
                  ButtonSegment(value: Link.bluetooth, label: Text(tr('bluetooth')), icon: const Icon(Icons.bluetooth)),
                  ButtonSegment(value: Link.network, label: Text(tr('network')), icon: const Icon(Icons.wifi)),
                  if (Platform.isAndroid) const ButtonSegment(value: Link.usb, label: Text('USB'), icon: Icon(Icons.usb)),
                ],
                selected: {v.link == Link.none ? Link.bluetooth : v.link},
                onSelectionChanged: (x) => setState(() { v.link = x.first; found = []; }),
              ),
              const SizedBox(height: 16),
              if (v.link == Link.network) ...[
                TextField(controller: addr, textDirection: TextDirection.ltr, keyboardType: TextInputType.url,
                    decoration: InputDecoration(border: const OutlineInputBorder(), labelText: tr('ip'), hintText: '192.168.1.100')),
                const SizedBox(height: 6),
                Text(tr('ipHelp'), style: const TextStyle(fontSize: 13)),
              ] else ...[
                OutlinedButton.icon(onPressed: busy ? null : search, icon: const Icon(Icons.search), label: Text(tr('searchPrinters'))),
                ...found.map((d) => RadioListTile<String>(
                      value: d.$2, groupValue: addr.text, title: Text(d.$1), subtitle: Text(d.$2, textDirection: TextDirection.ltr),
                      onChanged: (a) => setState(() { addr.text = a!; v.name = d.$1; }))),
                if (addr.text.isNotEmpty && found.isEmpty) ListTile(title: Text(v.name.isEmpty ? addr.text : v.name), subtitle: Text(tr('savedPrinter'))),
              ],
              const SizedBox(height: 16),
              Text(tr('paper'), style: const TextStyle(fontWeight: FontWeight.w700)),
              SegmentedButton<int>(
                segments: [ButtonSegment(value: 80, label: Text(tr('mm80'))), ButtonSegment(value: 58, label: Text(tr('mm58')))],
                selected: {v.paperMm}, onSelectionChanged: (x) => setState(() => v.paperMm = x.first)),
              SwitchListTile(value: v.cut, onChanged: (x) => setState(() => v.cut = x), title: Text(tr('cut'))),
              if (widget.app?.isShop ?? false) SwitchListTile(value: drawer, title: Text(tr('drawer')), subtitle: Text(tr('drawerHelp')),
                  onChanged: (x) async { setState(() => drawer = x); await (await SharedPreferences.getInstance()).setBool('drawer', x); }),
              const SizedBox(height: 12),
              FilledButton.icon(onPressed: busy ? null : test, icon: const Icon(Icons.print), label: Text(tr('saveTest'))),
              const SizedBox(height: 8),
              OutlinedButton(onPressed: busy ? null : save, child: Text(tr('save'))),
              const Divider(height: 40),
              Text(tr('language'), style: const TextStyle(fontWeight: FontWeight.w700)),
              SegmentedButton<String>(
                segments: const [ButtonSegment(value: 'ar', label: Text('العربية')), ButtonSegment(value: 'en', label: Text('English'))],
                selected: {lang.value}, onSelectionChanged: (x) async { await setLang(x.first); setState(() {}); }),
              const SizedBox(height: 12),
              Text('${tr('salon')}: ${widget.host}'),
              TextButton(
                onPressed: () async {
                  final ok = await showDialog<bool>(context: context, builder: (c) => AlertDialog(
                    title: Text(tr('changeSalon')),
                    content: Text('${tr('salon')}: ${widget.host}'),
                    actions: [
                      TextButton(onPressed: () => Navigator.pop(c, false), child: Text(tr('cancel'))),
                      FilledButton(onPressed: () => Navigator.pop(c, true), child: Text(tr('changeSalon'))),
                    ],
                  ));
                  if (ok == true) widget.onReset();
                },
                child: Text(tr('changeSalon')),
              ),
              TextButton(onPressed: openPrivacy, child: Text(tr('privacy'))),
            ]),
    );
  }
}
