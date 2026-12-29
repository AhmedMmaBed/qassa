import 'package:flutter/material.dart';

import '../api.dart';
import '../l10n.dart';
import '../main.dart';
import '../theme.dart';
import '../ui.dart';

/// The customer's own details and which messages they want. The phone is how they sign in, so it is not changed here.
class ProfilePage extends StatefulWidget {
  const ProfilePage({super.key, required this.c});
  final AppController c;
  @override
  State<ProfilePage> createState() => _ProfilePageState();
}

class _ProfilePageState extends State<ProfilePage> {
  final name = TextEditingController(), email = TextEditingController();
  bool busy = false;
  String? error;

  AppController get c => widget.c;

  Future<Json> load() async {
    final p = await c.api.profile();
    if (mounted) {
      name.text = p['full_name'] as String;
      email.text = p['email'] as String;
    }
    return p;
  }

  @override
  void dispose() {
    name.dispose();
    email.dispose();
    super.dispose();
  }

  Future<bool> save(Json body) async {
    setState(() { busy = true; error = null; });
    try {
      await c.api.saveProfile(body);
      await c.refreshMe();
      c.loadNotices();
      return true;
    } on ApiError catch (e) {
      if (mounted) setState(() => error = e.status == 400 ? 'err_details' : errKey(e.code));
      return false;
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = c.t;
    final l = Look.of(context);
    return Scaffold(
      appBar: AppBar(title: Text(t('profile'))),
      body: Loads<Json>(lang: c.lang, load: load, builder: (context, p, _) => [
        TextField(key: const Key('p_name'), controller: name, maxLength: 120, decoration: InputDecoration(labelText: t('your_name'), counterText: '')),
        const SizedBox(height: 12),
        TextField(key: const Key('p_email'), controller: email, keyboardType: TextInputType.emailAddress, textDirection: TextDirection.ltr, autocorrect: false, decoration: InputDecoration(labelText: t('email'))),
        const SizedBox(height: 6),
        Text(t('phone_fixed', {'phone': '\u2066+${p['phone']}\u2069'}), style: l.cap),
        const SizedBox(height: 14),
        FilledButton(key: const Key('p_save'), onPressed: busy ? null : () async {
          final messenger = ScaffoldMessenger.of(context);
          if (await save({'full_name': name.text.trim(), 'email': email.text.trim()})) messenger.showSnackBar(SnackBar(content: Text(t('saved'))));
        }, child: Text(t('save'))),
        if (error != null) Notice(t(error!), bad: true),
        Head(t('messages')),
        for (final f in ['whatsapp_opt_in', 'marketing_opt_in'])
          Material(type: MaterialType.transparency, child: SwitchListTile(key: Key(f), contentPadding: EdgeInsets.zero, value: p[f] as bool,
              title: Text(t(f), style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w600)), subtitle: Text(t('${f}_hint'), style: l.cap),
              onChanged: busy ? null : (v) async { if (await save({f: v}) && mounted) setState(() => p[f] = v); })),
      ]),
    );
  }
}
