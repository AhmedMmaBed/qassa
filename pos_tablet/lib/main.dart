// Qassa POS for tablets: the salon's till (the same web till, with its offline mode) in a full-screen app that prints
// receipts straight to the salon's receipt printer — Bluetooth, network or USB — with no print dialog.
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:print_bluetooth_thermal/print_bluetooth_thermal.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:webview_flutter/webview_flutter.dart';

import 'l10n.dart';
import 'printer.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await loadLang();
  SystemChrome.setEnabledSystemUIMode(SystemUiMode.immersiveSticky);
  runApp(const PosApp());
}

const green = Color(0xFF0CD273);
const ink = Color(0xFF081510);

class PosApp extends StatelessWidget {
  const PosApp({super.key});
  @override
  Widget build(BuildContext context) => ValueListenableBuilder<String>(
        valueListenable: lang,
        builder: (_, l, __) => MaterialApp(
          title: 'Qassa POS',
          debugShowCheckedModeBanner: false,
          theme: ThemeData(colorSchemeSeed: green, fontFamily: 'Alexandria', useMaterial3: true),
          builder: (c, w) => Directionality(textDirection: l == 'ar' ? TextDirection.rtl : TextDirection.ltr, child: w!),
          home: const Start(),
        ),
      );
}

class Start extends StatefulWidget {
  const Start({super.key});
  @override
  State<Start> createState() => _StartState();
}

class _StartState extends State<Start> {
  String? host;
  bool loaded = false;
  @override
  void initState() {
    super.initState();
    SharedPreferences.getInstance().then((p) => setState(() { host = p.getString('salon.host'); loaded = true; }));
  }

  @override
  Widget build(BuildContext context) {
    if (!loaded) return const Scaffold(body: Center(child: CircularProgressIndicator()));
    if (host == null || host!.isEmpty) return SalonSetup(onDone: (h) => setState(() => host = h));
    return Till(host: host!, onReset: () => setState(() => host = null));
  }
}

/// First run: which salon this tablet belongs to (its address, e.g. my-kids.kuw1.com).
class SalonSetup extends StatefulWidget {
  const SalonSetup({super.key, required this.onDone});
  final void Function(String) onDone;
  @override
  State<SalonSetup> createState() => _SalonSetupState();
}

class _SalonSetupState extends State<SalonSetup> {
  final c = TextEditingController();
  @override
  Widget build(BuildContext context) => Scaffold(
        body: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 460),
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                const Text('قصّة POS', style: TextStyle(fontSize: 34, fontWeight: FontWeight.w800), textAlign: TextAlign.center),
                const SizedBox(height: 8),
                Text(tr('enterSalon'), textAlign: TextAlign.center),
                const SizedBox(height: 20),
                TextField(controller: c, textDirection: TextDirection.ltr, keyboardType: TextInputType.url,
                    decoration: const InputDecoration(border: OutlineInputBorder(), hintText: 'my-salon.kuw1.com')),
                const SizedBox(height: 16),
                FilledButton(
                  onPressed: () async {
                    var h = c.text.trim().toLowerCase().replaceAll(RegExp(r'^https?://'), '').split('/').first;
                    if (h.isEmpty) return;
                    if (!h.contains('.')) h = '$h.kuw1.com';
                    (await SharedPreferences.getInstance()).setString('salon.host', h);
                    widget.onDone(h);
                  },
                  child: Padding(padding: const EdgeInsets.all(12), child: Text(tr('login'), style: const TextStyle(fontSize: 18))),
                ),
              ]),
            ),
          ),
        ),
      );
}

/// The web till, full screen. The page calls window.QassaPrinter.postMessage(rowsJson) instead of the browser's print
/// dialog; the app prints and answers through window.__qassaPrinted(ok, message).
class Till extends StatefulWidget {
  const Till({super.key, required this.host, required this.onReset});
  final String host;
  final VoidCallback onReset;
  @override
  State<Till> createState() => _TillState();
}

class _TillState extends State<Till> {
  late final WebViewController web;
  @override
  void initState() {
    super.initState();
    web = WebViewController()
      ..setJavaScriptMode(JavaScriptMode.unrestricted)
      ..setBackgroundColor(Colors.white)
      ..addJavaScriptChannel('QassaPrinter', onMessageReceived: (m) => _print(m.message))
      ..setNavigationDelegate(NavigationDelegate(
        onNavigationRequest: (r) {
          final u = Uri.tryParse(r.url);
          // stay on the salon's own site; anything else (WhatsApp links, payment pages) is not opened inside the till
          return u != null && u.host == widget.host ? NavigationDecision.navigate : NavigationDecision.prevent;
        },
      ))
      ..loadRequest(Uri.parse('https://${widget.host}/dashboard/pos'));
  }

  Future<void> _print(String json) async {
    String? err;
    try {
      final s = await PrinterSettings.load();
      if (s.link == Link.none) {
        err = 'no_printer';
      } else {
        await printRows(s, parseRows(json));
      }
    } catch (e) {
      err = e.toString();
    }
    final msg = (err ?? '').replaceAll("'", ' ').replaceAll('\n', ' ');
    await web.runJavaScript("window.__qassaPrinted && window.__qassaPrinted(${err == null}, '$msg')");
    if (err != null && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(
        content: Text(err == 'no_printer' ? tr('noPrinter') : '${tr('printFailed')}: $err'),
        action: SnackBarAction(label: tr('settings'), onPressed: _settings),
      ));
    }
  }

  void _settings() => Navigator.of(context).push(MaterialPageRoute(builder: (_) => PrinterScreen(host: widget.host, onReset: widget.onReset)));

  @override
  Widget build(BuildContext context) => Scaffold(
        body: SafeArea(
          child: Stack(children: [
            WebViewWidget(controller: web),
            Positioned(
              left: 6, bottom: 6,
              child: Opacity(opacity: .55, child: FloatingActionButton.small(heroTag: 'set', backgroundColor: ink,
                  onPressed: _settings, child: const Icon(Icons.print, color: Colors.white))),
            ),
          ]),
        ),
      );
}

/// Printer setup on this tablet: how it is connected, which printer, paper width, and a test print.
class PrinterScreen extends StatefulWidget {
  const PrinterScreen({super.key, required this.host, required this.onReset});
  final String host;
  final VoidCallback onReset;
  @override
  State<PrinterScreen> createState() => _PrinterScreenState();
}

class _PrinterScreenState extends State<PrinterScreen> {
  PrinterSettings? s;
  List<(String name, String address)> found = [];
  bool busy = false;
  final addr = TextEditingController();

  @override
  void initState() {
    super.initState();
    PrinterSettings.load().then((v) => setState(() { s = v; addr.text = v.address; }));
  }

  void toast(String t) => ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t)));

  Future<void> search() async {
    setState(() { busy = true; found = []; });
    try {
      if (s!.link == Link.bluetooth) {
        if (Platform.isAndroid) await [Permission.bluetoothConnect, Permission.bluetoothScan].request();
        if (!await PrintBluetoothThermal.bluetoothEnabled) { toast(tr('btOff')); return; }
        final l = await PrintBluetoothThermal.pairedBluetooths;
        found = l.map((d) => (d.name, d.macAdress)).toList();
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
                OutlinedButton.icon(onPressed: busy ? null : search, icon: const Icon(Icons.search), label: Text(tr('search'))),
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
                  (await SharedPreferences.getInstance()).remove('salon.host');
                  if (!context.mounted) return;
                  Navigator.of(context).pop();
                  widget.onReset();
                },
                child: Text(tr('changeSalon')),
              ),
            ]),
    );
  }
}
