// Quick unlock for the tablet: a 4-digit PIN kept (hashed) on this device only.
// The full sign-in stays on the device; the PIN locks it when the app opens and from the lock button.
import 'dart:convert';
import 'package:crypto/crypto.dart';
import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';
import '../l10n.dart';

String _h(String pin) => sha256.convert(utf8.encode('qassa-pin:$pin')).toString();
Future<bool> hasPin() async => ((await SharedPreferences.getInstance()).getString('pin.hash') ?? '').isNotEmpty;
Future<void> clearPin() async => (await SharedPreferences.getInstance()).remove('pin.hash');

class PinScreen extends StatefulWidget {
  const PinScreen({super.key, required this.setting, required this.onDone, required this.onForgot});
  final bool setting; // true: choose a new PIN; false: unlock
  final VoidCallback onDone, onForgot;
  @override
  State<PinScreen> createState() => _PinScreenState();
}

class _PinScreenState extends State<PinScreen> {
  String pin = '', first = '';
  String? err;

  Future<void> _tap(String d) async {
    if (pin.length >= 4) return;
    setState(() { pin += d; err = null; });
    if (pin.length < 4) return;
    final p = await SharedPreferences.getInstance();
    if (widget.setting) {
      if (first.isEmpty) { setState(() { first = pin; pin = ''; }); return; }
      if (first != pin) { setState(() { first = ''; pin = ''; err = tr('pinMismatch'); }); return; }
      await p.setString('pin.hash', _h(pin));
      widget.onDone();
    } else {
      if (p.getString('pin.hash') == _h(pin)) { widget.onDone(); }
      else { setState(() { pin = ''; err = tr('pinWrong'); }); }
    }
  }

  @override
  Widget build(BuildContext context) {
    final title = widget.setting ? (first.isEmpty ? tr('pinChoose') : tr('pinRepeat')) : tr('pinEnter');
    Widget key(String d) => Padding(padding: const EdgeInsets.all(8), child: SizedBox(width: 84, height: 84,
        child: FilledButton.tonal(onPressed: () => _tap(d), style: FilledButton.styleFrom(shape: const CircleBorder()),
            child: Text(d, style: const TextStyle(fontSize: 30, fontWeight: FontWeight.w700)))));
    return Scaffold(body: Center(child: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, children: [
      Image.asset('assets/logo.png', height: 64),
      const SizedBox(height: 16),
      Text(title, style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800)),
      const SizedBox(height: 16),
      Row(mainAxisSize: MainAxisSize.min, children: [
        for (var i = 0; i < 4; i++) Container(margin: const EdgeInsets.all(8), width: 18, height: 18,
            decoration: BoxDecoration(shape: BoxShape.circle, color: i < pin.length ? const Color(0xFF081510) : Colors.black12)),
      ]),
      SizedBox(height: 28, child: err == null ? null : Text(err!, style: const TextStyle(color: Colors.red))),
      Directionality(textDirection: TextDirection.ltr, child: Column(children: [
        for (final r in [['1', '2', '3'], ['4', '5', '6'], ['7', '8', '9']]) Row(mainAxisSize: MainAxisSize.min, children: r.map(key).toList()),
        Row(mainAxisSize: MainAxisSize.min, children: [
          const SizedBox(width: 100), key('0'),
          SizedBox(width: 100, child: IconButton(iconSize: 30, icon: const Icon(Icons.backspace_outlined),
              onPressed: () => setState(() => pin = pin.isEmpty ? '' : pin.substring(0, pin.length - 1)))),
        ]),
      ])),
      const SizedBox(height: 12),
      if (!widget.setting) TextButton(onPressed: widget.onForgot, child: Text(tr('pinForgot'))),
    ]))));
  }
}
