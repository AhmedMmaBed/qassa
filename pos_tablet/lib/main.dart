// Qassa POS for tablets: a native till (Flutter) for the salon — sell, shifts, invoices — that prints receipts and
// shift reports straight to the receipt printer over Bluetooth, the network or USB.
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'l10n.dart';
import 'screens/home.dart';
import 'screens/pin.dart';
import 'screens/login.dart';
import 'screens/printer.dart' show openPrivacy;
import 'state.dart';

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
          locale: Locale(l),
          supportedLocales: const [Locale('ar'), Locale('en')],
          localizationsDelegates: const [GlobalMaterialLocalizations.delegate, GlobalWidgetsLocalizations.delegate, GlobalCupertinoLocalizations.delegate],
          theme: ThemeData(
            colorScheme: ColorScheme.fromSeed(seedColor: green, primary: const Color(0xFF067C44)),
            fontFamily: 'Alexandria',
            useMaterial3: true,
            scaffoldBackgroundColor: const Color(0xFFF4F7F5),
            inputDecorationTheme: const InputDecorationTheme(border: OutlineInputBorder(), isDense: true),
          ),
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
  AppState? app;
  bool checking = true;
  bool signedIn = false;
  bool needPin = false, useEmail = false;

  @override
  void initState() {
    super.initState();
    _boot();
  }

  Future<void> _boot() async {
    final host = (await SharedPreferences.getInstance()).getString('salon.host');
    if (host == null || host.isEmpty) {
      setState(() { app = null; checking = false; });
      return;
    }
    final a = AppState(Api(host));
    try {
      await a.loadDevice();
    } catch (_) {
      // never leave the till stuck on the boot spinner: an unreadable device record means "not registered"
      a.api.device = null;
    }
    var ok = await a.resume().catchError((_) => false);
    // a registered tablet asks who is working each time it opens (when online; offline it keeps the last user)
    if (ok && a.api.device != null && !a.offline) {
      await a.logout();
      ok = false;
    }
    setState(() { app = a; signedIn = ok; needPin = false; useEmail = false; checking = false; });
  }

  @override
  Widget build(BuildContext context) {
    if (checking) return const Scaffold(body: Center(child: CircularProgressIndicator()));
    if (app == null) return SalonSetup(onDone: (_) { setState(() => checking = true); _boot(); });
    final a = app!;
    if (!signedIn) {
      if (a.api.device != null && !useEmail) {
        return PinLoginScreen(app: a, onChangeSalon: _changeSalon, onSignedIn: () => setState(() => signedIn = true), onEmail: () => setState(() => useEmail = true));
      }
      return LoginScreen(app: a, onChangeSalon: _changeSalon, onSignedIn: () {
        setState(() { signedIn = true; useEmail = false; needPin = a.me?['mfa_required'] != true && a.can('pos.sell'); });
      });
    }
    if (needPin) return PinSetScreen(app: a, onDone: () => setState(() => needPin = false));
    void out() async { await a.logout(); await a.loadDevice(); setState(() { signedIn = false; useEmail = false; }); }
    return Home(app: a, onLock: out, onSignedOut: out, onChangeSalon: _changeSalon);
  }

  Future<void> _changeSalon() async {
    // receipts not yet sent stay on the tablet under that salon and go out when it is chosen again
    final old = app;
    (await SharedPreferences.getInstance()).remove('salon.host');
    old?.logout(); // no waiting on the network: the switch happens at once
    setState(() { app = null; signedIn = false; });
  }
}

/// First run: which salon this tablet belongs to (its address, e.g. cut.kuw1.com).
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
                Image.asset('assets/logo.png', height: 96),
                const SizedBox(height: 12),
                const Text('Qassa POS', style: TextStyle(fontSize: 30, fontWeight: FontWeight.w800), textAlign: TextAlign.center),
                const SizedBox(height: 8),
                Text(tr('enterSalon'), textAlign: TextAlign.center),
                const SizedBox(height: 20),
                TextField(controller: c, textDirection: TextDirection.ltr, keyboardType: TextInputType.url,
                    decoration: const InputDecoration(hintText: 'cut', suffixText: '.kuw1.com', suffixStyle: TextStyle(fontSize: 18, color: Colors.black54))),
                const SizedBox(height: 16),
                FilledButton(
                  onPressed: () async {
                    var h = c.text.trim().toLowerCase().replaceAll(RegExp(r'^https?://'), '').split('/').first;
                    if (h.isEmpty) return;
                    if (!h.contains('.')) h = '$h.kuw1.com';
                    (await SharedPreferences.getInstance()).setString('salon.host', h);
                    widget.onDone(h);
                  },
                  child: Padding(padding: const EdgeInsets.all(12), child: Text(tr('continue'), style: const TextStyle(fontSize: 18))),
                ),
                TextButton(onPressed: openPrivacy, child: Text(tr('privacy'))),
              ]),
            ),
          ),
        ),
      );
}
