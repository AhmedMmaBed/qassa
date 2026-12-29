// Sign in with the email or mobile number and the password; two-step code when the account asks for it.
import 'package:flutter/material.dart';
import 'package:kuw1_ui/kuw1_ui.dart';

import '../api.dart';
import '../l10n.dart';
import '../state.dart';
import '../numpad.dart';

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key, required this.app, required this.onSignedIn, required this.onChangeSalon});
  final AppState app;
  final VoidCallback onSignedIn;
  final VoidCallback onChangeSalon;
  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final id = TextEditingController(), pw = TextEditingController(), code = TextEditingController();
  J? mfa;
  String method = 'totp';
  String? error;
  bool busy = false;

  Future<void> run(Future<void> Function() f) async {
    setState(() { busy = true; error = null; });
    try {
      await f();
    } catch (e) {
      setState(() => error = e is ApiError && e.code == 'server_unreachable' ? tr('addressDown').replaceFirst('{host}', '\u2066${widget.app.api.host}\u2069') : errText(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final methods = ((mfa?['methods'] as List?) ?? []).cast<String>();
    return Scaffold(
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 440),
          child: Card(
            margin: const EdgeInsets.all(24),
            child: Padding(
              padding: const EdgeInsets.all(28),
              child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Align(alignment: AlignmentDirectional.centerEnd, child: TextButton(onPressed: () async { await setLang(lang.value == 'ar' ? 'en' : 'ar'); setState(() {}); }, child: Text(lang.value == 'ar' ? 'English' : 'عربي', style: const TextStyle(fontWeight: FontWeight.w800)))),
                const Center(child: Mark(size: 72)),
                const SizedBox(height: 8),
                Text(mfa == null ? tr('login') : tr('mfaTitle'), textAlign: TextAlign.center,
                    style: const TextStyle(fontSize: 24, fontWeight: FontWeight.w800)),
                Text(widget.app.api.host, textAlign: TextAlign.center, textDirection: TextDirection.ltr, style: const TextStyle(color: Colors.black54)),
                const SizedBox(height: 20),
                if (mfa == null) ...[
                  TextField(controller: id, textDirection: TextDirection.ltr, keyboardType: TextInputType.emailAddress,
                      decoration: InputDecoration(labelText: tr('emailOrPhone'))),
                  const SizedBox(height: 12),
                  TextField(controller: pw, obscureText: true, decoration: InputDecoration(labelText: tr('password')),
                      onSubmitted: (_) => _login()),
                  const SizedBox(height: 16),
                  FilledButton(onPressed: busy ? null : _login, child: Padding(padding: const EdgeInsets.all(12), child: Text(tr('login')))),
                ] else if (mfa!['mfa'] == 'setup') ...[
                  Text(tr('mfaSetupWeb'), textAlign: TextAlign.center),
                ] else ...[
                  Text(tr('mfaHelp'), textAlign: TextAlign.center),
                  const SizedBox(height: 12),
                  NumField(controller: code, textDirection: TextDirection.ltr, keyboardType: TextInputType.number, maxLength: 6,
                      textAlign: TextAlign.center, style: const TextStyle(fontSize: 24, letterSpacing: 8)),
                  if (methods.contains('whatsapp'))
                    TextButton(onPressed: busy ? null : () => run(() async { await widget.app.sendWhatsAppCode(); method = 'whatsapp'; }),
                        child: Text('${tr('mfaWhatsApp')} ${mfa!['phone'] ?? ''}')),
                  FilledButton(onPressed: busy ? null : () => run(() async { await widget.app.verifyMfa(code.text.trim(), method); widget.onSignedIn(); }),
                      child: Padding(padding: const EdgeInsets.all(12), child: Text(tr('verify')))),
                ],
                if (error != null) Padding(padding: const EdgeInsets.only(top: 12), child: Text(error!, style: const TextStyle(color: Colors.red), textAlign: TextAlign.center)),
                const SizedBox(height: 8),
                TextButton(onPressed: widget.onChangeSalon, child: Text(tr('changeSalon'))),
              ]),
            ),
          ),
        ),
      ),
    );
  }

  void _login() => run(() async {
        final r = await widget.app.login(id.text, pw.text);
        if (r == null) {
          widget.onSignedIn();
        } else {
          setState(() => mfa = r);
        }
      });
}
