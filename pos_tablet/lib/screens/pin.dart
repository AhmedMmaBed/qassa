// Per-employee PIN. Each employee signs in with email once on the tablet and chooses a PIN (saved on their
// account on the server). Afterwards the tablet shows the branch's staff: tap your name, enter your PIN.
import 'package:flutter/material.dart';
import 'package:kuw1_ui/kuw1_ui.dart';
import '../api.dart';
import '../l10n.dart';
import '../state.dart';

class Keypad extends StatelessWidget {
  const Keypad({super.key, required this.value, required this.onChanged, this.length = 4});
  final String value;
  final int length;
  final ValueChanged<String> onChanged;
  @override
  Widget build(BuildContext context) {
    Widget key(String d) => Padding(padding: const EdgeInsets.all(7), child: SizedBox(width: 80, height: 80,
        child: FilledButton.tonal(onPressed: value.length >= length ? null : () => onChanged(value + d), style: FilledButton.styleFrom(shape: const CircleBorder()),
            child: Text(d, style: const TextStyle(fontSize: 28, fontWeight: FontWeight.w700)))));
    return Column(mainAxisSize: MainAxisSize.min, children: [
      Row(mainAxisSize: MainAxisSize.min, children: [
        for (var i = 0; i < length; i++) Container(margin: const EdgeInsets.all(8), width: 18, height: 18,
            decoration: BoxDecoration(shape: BoxShape.circle, color: i < value.length ? const Color(0xFF081510) : Colors.black12)),
      ]),
      const SizedBox(height: 8),
      Directionality(textDirection: TextDirection.ltr, child: Column(mainAxisSize: MainAxisSize.min, children: [
        for (final r in [['1', '2', '3'], ['4', '5', '6'], ['7', '8', '9']]) Row(mainAxisSize: MainAxisSize.min, children: r.map(key).toList()),
        Row(mainAxisSize: MainAxisSize.min, children: [
          const SizedBox(width: 94), key('0'),
          SizedBox(width: 94, child: IconButton(iconSize: 28, icon: const Icon(Icons.backspace_outlined),
              onPressed: () => onChanged(value.isEmpty ? '' : value.substring(0, value.length - 1)))),
        ]),
      ])),
    ]);
  }
}

/// Tap your name, then your PIN.
class PinLoginScreen extends StatefulWidget {
  const PinLoginScreen({super.key, required this.app, required this.onSignedIn, required this.onEmail, required this.onChangeSalon});
  final AppState app;
  final VoidCallback onSignedIn, onEmail, onChangeSalon;
  @override
  State<PinLoginScreen> createState() => _PinLoginState();
}

class _PinLoginState extends State<PinLoginScreen> {
  List<J>? staff;
  J? who;
  String pin = '';
  String? err;
  bool busy = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final s = await widget.app.pinStaff();
      setState(() { staff = s; err = null; });
    } catch (e) {
      setState(() { staff = []; err = errText(e); });
    }
  }

  Future<void> _enter(String v) async {
    setState(() { pin = v; err = null; });
    if (v.length < 4) return;
    setState(() => busy = true);
    try {
      await widget.app.pinLogin(who!['id'] as int, v);
      widget.onSignedIn();
    } catch (e) {
      setState(() { pin = ''; err = e is ApiError && e.code == 'pin_locked' ? tr('pinLocked') : (e is ApiError && e.status == 401 ? tr('pinWrong') : errText(e)); });
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = staff;
    return Scaffold(body: SafeArea(child: Center(child: SingleChildScrollView(padding: const EdgeInsets.all(24), child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 720),
      child: Column(mainAxisSize: MainAxisSize.min, children: [
        Row(children: [
          const Center(child: Mark(size: 48)),
          const Spacer(),
          TextButton(onPressed: () async { await setLang(lang.value == 'ar' ? 'en' : 'ar'); setState(() {}); }, child: Text(lang.value == 'ar' ? 'English' : 'عربي')),
        ]),
        const SizedBox(height: 16),
        if (s == null) const CircularProgressIndicator()
        else if (who == null) ...[
          Text(tr('pinPickStaff'), style: const TextStyle(fontSize: 24, fontWeight: FontWeight.w800)),
          const SizedBox(height: 16),
          Wrap(spacing: 12, runSpacing: 12, alignment: WrapAlignment.center, children: [
            for (final m in s) SizedBox(width: 160, height: 90, child: OutlinedButton(
              onPressed: () => setState(() { who = m; pin = ''; err = null; }),
              child: Text('${m['name']}', textAlign: TextAlign.center, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)))),
          ]),
          if (err != null) Padding(padding: const EdgeInsets.all(12), child: Text(err!, style: const TextStyle(color: Colors.red))),
          if (err != null) TextButton(onPressed: _load, child: Text(tr('retry'))),
        ] else ...[
          Text('${who!['name']}', style: const TextStyle(fontSize: 24, fontWeight: FontWeight.w800)),
          Text(tr('pinEnter')),
          const SizedBox(height: 8),
          Keypad(value: pin, onChanged: busy ? (_) {} : _enter),
          SizedBox(height: 28, child: err == null ? null : Text(err!, style: const TextStyle(color: Colors.red))),
          TextButton(onPressed: () => setState(() { who = null; pin = ''; err = null; }), child: Text(tr('pinPickStaff'))),
        ],
        const SizedBox(height: 16),
        TextButton.icon(onPressed: widget.onEmail, icon: const Icon(Icons.mail_outline), label: Text(tr('signInEmail'))),
        TextButton(onPressed: widget.onChangeSalon, child: Text('${tr('changeSalon')} · ${widget.app.api.host}')),
      ]),
    )))));
  }
}

/// After signing in with email: choose your PIN (or skip).
class PinSetScreen extends StatefulWidget {
  const PinSetScreen({super.key, required this.app, required this.onDone});
  final AppState app;
  final VoidCallback onDone;
  @override
  State<PinSetScreen> createState() => _PinSetState();
}

class _PinSetState extends State<PinSetScreen> {
  String pin = '', first = '';
  String? err;

  Future<void> _enter(String v) async {
    setState(() { pin = v; err = null; });
    if (v.length < 4) return;
    if (first.isEmpty) { setState(() { first = v; pin = ''; }); return; }
    if (first != v) { setState(() { first = ''; pin = ''; err = tr('pinMismatch'); }); return; }
    try {
      await widget.app.setPin(v);
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(tr('pinSaved'))));
      widget.onDone();
    } catch (e) {
      setState(() { first = ''; pin = ''; err = errText(e); });
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(body: SafeArea(child: Center(child: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, children: [
        const Center(child: Mark(size: 56)),
        const SizedBox(height: 12),
        Text(tr('pinSetup'), style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800)),
        Text(first.isEmpty ? tr('pinChoose') : tr('pinRepeat')),
        const SizedBox(height: 8),
        Keypad(value: pin, onChanged: _enter),
        SizedBox(height: 28, child: err == null ? null : Text(err!, style: const TextStyle(color: Colors.red))),
        TextButton(onPressed: widget.onDone, child: Text(tr('later'))),
      ])))));
}
