import 'package:flutter/material.dart';

import '../config.dart';
import '../main.dart';
import '../theme.dart';
import '../ui.dart';

/// "my-kids", "my-kids.kuw1.com/…" or "https://…/?salon=my-kids" → "my-kids"; null when it names no salon of ours.
String? salonSlugFrom(String input) {
  final s = input.trim().toLowerCase();
  if (RegExp(r'^[a-z0-9][a-z0-9-]*$').hasMatch(s)) return s;
  final uri = Uri.tryParse(s.contains('://') ? s : 'https://$s');
  if (uri == null) return null;
  final named = uri.queryParameters['salon'];
  if (named != null && named.isNotEmpty) return named;
  return uri.host.endsWith('.${Config.salonBaseDomain}') ? uri.host.split('.').first : null;
}

/// The platform's store app serves every salon (D-014): the customer enters theirs once. Salons are not listed.
class SalonScreen extends StatefulWidget {
  const SalonScreen({super.key, required this.c});
  final AppController c;
  @override
  State<SalonScreen> createState() => _SalonScreenState();
}

class _SalonScreenState extends State<SalonScreen> {
  late final code = TextEditingController(text: widget.c.api.salonSlug ?? '');
  late bool missing = widget.c.api.salonSlug != null; // the salon tried (or saved) was not found

  Future<void> go() async {
    final slug = salonSlugFrom(code.text);
    if (slug != null) await widget.c.pickSalon(slug);
    if (mounted) setState(() => missing = true); // still on this screen: it was not found
  }

  @override
  void dispose() {
    code.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.c;
    final t = c.t;
    return Scaffold(
      body: SafeArea(child: Center(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 420), child: ListView(
        shrinkWrap: true, padding: const EdgeInsets.all(24), children: [
          const Center(child: CompanyMark(biz: 'kids', size: 72)),
          const SizedBox(height: 12),
          Text(t('salon_title'), textAlign: TextAlign.center, style: const TextStyle(fontSize: 26, fontWeight: FontWeight.w700)),
          Text(t('salon_body'), textAlign: TextAlign.center, style: TextStyle(fontSize: 13, color: Look.of(context).muted)),
          const SizedBox(height: 22),
          TextField(key: const Key('salon'), controller: code, textDirection: TextDirection.ltr, autocorrect: false,
              keyboardType: TextInputType.url, onSubmitted: (_) => go(), decoration: InputDecoration(labelText: t('salon_code'))),
          if (missing) Notice(t('salon_missing'), bad: true),
          const SizedBox(height: 16),
          FilledButton(key: const Key('salon_go'), onPressed: go, child: Text(t('salon_go'))),
          Center(child: TextButton(onPressed: c.toggleLang, child: Text('🌐 ${t('language')}'))),
          PrivacyLink(label: t('privacy')),
        ])))),
    );
  }
}
