import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'core/api.dart';
import 'core/app.dart';
import 'core/l10n.dart';
import 'core/scan.dart';
import 'manage/approvals.dart';
import 'manage/day.dart';
import 'settings.dart';
import 'stock/work.dart';
import 'ui/kit.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await loadLang();
  await ScanHub.it.start();
  runApp(const RetailApp());
}

class RetailApp extends StatelessWidget {
  const RetailApp({super.key, this.home});
  final Widget? home;
  @override
  Widget build(BuildContext context) => ValueListenableBuilder(
      valueListenable: lang,
      builder: (_, code, _) => MaterialApp(
          title: 'Qassa Retail', theme: theme(), locale: Locale(code), debugShowCheckedModeBanner: false,
          supportedLocales: const [Locale('ar'), Locale('en')], localizationsDelegates: GlobalMaterialLocalizations.delegates, home: home ?? const Start()));
}

enum Step { loading, address, login, company, home }

/// Which company's server, who you are, which company: then the work.
class Start extends StatefulWidget {
  const Start({super.key, this.make});
  final App Function(String host)? make;
  @override
  State<Start> createState() => _StartState();
}

class _StartState extends State<Start> {
  Step step = Step.loading;
  App? app;

  @override
  void initState() {
    super.initState();
    _open();
  }

  @override
  void dispose() {
    app?.dispose();
    super.dispose();
  }

  Future<void> _open() async {
    final host = (await SharedPreferences.getInstance()).getString('host');
    if (host == null) return _to(Step.address);
    await _use(host);
  }

  void _to(Step s) {
    if (mounted) setState(() => step = s);
  }

  Future<void> _use(String host) async {
    app?.dispose();
    app = widget.make?.call(host) ?? App(Api(host));
    app!.onSignedOut = () => _to(Step.login);
    if (!await app!.resume()) return _to(Step.login);
    await _after();
  }

  /// Signed in: straight into the last company, or the only one; otherwise ask.
  Future<void> _after() async {
    final a = app!, all = a.memberships;
    final last = all.where((m) => m['tenant_id'] == a.api.tenantId).firstOrNull ?? (all.length == 1 ? all.first : null);
    if (last == null) return _to(Step.company);
    try {
      await a.choose(last);
      _to(Step.home);
    } on ApiError catch (e) {
      if (mounted) toast(context, errText(e), bad: true);
      _to(e.signedOut ? Step.login : Step.company);
    }
  }

  @override
  Widget build(BuildContext context) => switch (step) {
        Step.loading => const Scaffold(body: Center(child: CircularProgressIndicator())),
        Step.address => AddressScreen(done: (h) async {
            await (await SharedPreferences.getInstance()).setString('host', h);
            _to(Step.loading);
            await _use(h);
          }),
        Step.login => LoginScreen(app: app!, done: () { _to(Step.loading); _after(); }, address: () => _to(Step.address)),
        Step.company => CompanyScreen(app: app!, pick: (m) async {
            await app!.choose(m);
            _to(Step.home);
          }, out: () async {
            await app!.logout();
            _to(Step.login);
          }),
        Step.home => Home(app: app!, signedOut: () => _to(Step.login), company: () => _to(Step.company)),
      };
}

class Entry extends StatelessWidget {
  const Entry({super.key, required this.title, required this.children});
  final String title;
  final List<Widget> children;
  @override
  Widget build(BuildContext context) => Scaffold(
      body: SafeArea(
          child: Center(
              child: SingleChildScrollView(
                  padding: const EdgeInsets.all(24),
                  child: ConstrainedBox(
                      constraints: const BoxConstraints(maxWidth: 420),
                      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                        Image.asset('assets/logo.png', height: 72),
                        const SizedBox(height: 18),
                        Text(title, textAlign: TextAlign.center, style: const TextStyle(fontSize: 21, fontWeight: FontWeight.w800)),
                        const SizedBox(height: 18),
                        ...children,
                        const SizedBox(height: 18),
                        TextButton(onPressed: () => setLang(isAr ? 'en' : 'ar'), child: Text(isAr ? 'English' : 'العربية')),
                      ]))))));
}

/// "https://Store.example.com/dashboard" → store.example.com; null when it is no address. http only for a test server.
String? cleanHost(String v) {
  final s = latin(v).trim().toLowerCase();
  if (s.startsWith('http://localhost') || s.startsWith('http://127.0.0.1') || s.startsWith('http://10.0.2.2')) return Uri.tryParse(s)?.origin;
  final h = s.replaceFirst(RegExp(r'^https?://'), '').split('/').first;
  return RegExp(r'^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}(:\d+)?$').hasMatch(h) ? h : null;
}

class AddressScreen extends StatefulWidget {
  const AddressScreen({super.key, required this.done});
  final Future<void> Function(String host) done;
  @override
  State<AddressScreen> createState() => _AddressScreenState();
}

class _AddressScreenState extends State<AddressScreen> {
  final t = TextEditingController();
  @override
  Widget build(BuildContext context) => Entry(title: tr('address'), children: [
        TextField(controller: t, textDirection: TextDirection.ltr, keyboardType: TextInputType.url, autocorrect: false, decoration: InputDecoration(hintText: tr('addressHint')), onChanged: (_) => setState(() {})),
        const SizedBox(height: 12),
        Act(label: tr('continue'), enabled: cleanHost(t.text) != null, run: () => widget.done(cleanHost(t.text)!)),
      ]);
}

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key, required this.app, required this.done, required this.address});
  final App app;
  final VoidCallback done, address;
  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final id = TextEditingController(), pw = TextEditingController(), code = TextEditingController();
  J? mfa;
  String method = 'totp';

  Future<void> _login() async {
    final step = await widget.app.login(id.text, pw.text);
    if (step == null) return widget.done();
    if (mounted) setState(() => mfa = step);
  }

  @override
  Widget build(BuildContext context) {
    if (mfa != null) {
      final methods = (mfa!['methods'] as List?) ?? [];
      return Entry(title: tr('mfaTitle'), children: [
        if (mfa!['mfa'] == 'setup' && !methods.contains('whatsapp'))
          Text(tr('mfaSetupWeb'), textAlign: TextAlign.center)
        else ...[
          Text(tr('mfaHelp'), textAlign: TextAlign.center),
          const SizedBox(height: 12),
          TextField(controller: code, autofocus: true, textAlign: TextAlign.center, keyboardType: TextInputType.number, style: const TextStyle(fontSize: 24, letterSpacing: 6)),
          const SizedBox(height: 12),
          Act(label: tr('verify'), run: () async {
            await widget.app.verifyMfa(latin(code.text).trim(), method);
            widget.done();
          }),
          if (methods.contains('whatsapp')) Padding(padding: const EdgeInsets.only(top: 8), child: Act(label: tr('mfaWhatsApp'), outlined: true, run: () async {
            await widget.app.sendWhatsAppCode();
            method = 'whatsapp';
          })),
        ],
        TextButton(onPressed: () => setState(() => mfa = null), child: Text(tr('cancel'))),
      ]);
    }
    return Entry(title: tr('login'), children: [
      AutofillGroup(
          child: Column(children: [
        TextField(controller: id, textDirection: TextDirection.ltr, autocorrect: false, autofillHints: const [AutofillHints.username], decoration: InputDecoration(labelText: tr('emailOrPhone'))),
        const SizedBox(height: 12),
        TextField(controller: pw, textDirection: TextDirection.ltr, obscureText: true, autofillHints: const [AutofillHints.password], decoration: InputDecoration(labelText: tr('password'))),
      ])),
      const SizedBox(height: 14),
      Act(label: tr('login'), run: _login),
      Padding(padding: const EdgeInsets.only(top: 10), child: Ltr(Uri.parse(widget.app.api.origin).host, style: const TextStyle(color: muted))),
      TextButton(onPressed: widget.address, child: Text(tr('changeAddress'))),
    ]);
  }
}

class CompanyScreen extends StatelessWidget {
  const CompanyScreen({super.key, required this.app, required this.pick, required this.out});
  final App app;
  final Future<void> Function(J) pick;
  final Future<void> Function() out;
  @override
  Widget build(BuildContext context) => Entry(title: tr('chooseCompany'), children: [
        for (final m in app.memberships) Padding(padding: const EdgeInsets.only(bottom: 8), child: Act(label: '${m['tenant_name']}', outlined: true, run: () => pick(m))),
        TextButton(onPressed: out, child: Text(tr('logout'))),
      ]);
}

class Home extends StatefulWidget {
  const Home({super.key, required this.app, required this.signedOut, required this.company});
  final App app;
  final VoidCallback signedOut, company;
  @override
  State<Home> createState() => _HomeState();
}

class _HomeState extends State<Home> {
  String tab = '';

  Future<void> _where() async {
    final a = widget.app;
    await showModalBottomSheet<void>(
        context: context, isScrollControlled: true,
        builder: (_) => SafeArea(
            child: ListenableBuilder(
                listenable: a,
                builder: (c, _) => ConstrainedBox(
                    constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(c).height * .8),
                    child: RadioGroup<int>(
                        groupValue: a.warehouse ?? 0,
                        onChanged: (v) => a.choosePlace(v == 0 ? null : v),
                        child: ListView(shrinkWrap: true, padding: const EdgeInsets.all(16), children: [
                          if (a.memberships.length > 1) ListTile(leading: const Icon(Icons.apartment), title: Text('${a.membership?['tenant_name'] ?? ''}'), trailing: const Icon(Icons.chevron_right), onTap: () { Navigator.pop(c); widget.company(); }),
                          Title2(tr('branch')),
                          Wrap(spacing: 8, children: [
                            for (final b in a.branches)
                              ChoiceChip(label: Text(nameOf(b)), selected: b['id'] == a.branchId, onSelected: (_) async {
                                try {
                                  await a.chooseBranch(b);
                                } catch (e) {
                                  if (c.mounted) toast(c, errText(e), bad: true);
                                }
                              }),
                          ]),
                          if (a.warehouses.isNotEmpty) ...[
                            Title2(tr('place')),
                            if (a.floorAllowed) RadioListTile(value: 0, title: Text(tr('floor'))),
                            for (final w in a.warehouses) RadioListTile(value: w['id'] as int, title: Text('${w['name']}')),
                          ],
                          const SizedBox(height: 8),
                          FilledButton(onPressed: () => Navigator.pop(c), child: Text(tr('close'))),
                        ]))))));
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
      listenable: widget.app,
      builder: (context, _) {
        final a = widget.app;
        if (a.membership == null) return const Scaffold(); // on the way out
        final tabs = <(String, IconData, Widget)>[
          if (a.branch != null && a.stockWork) ('work', Icons.inventory_2_outlined, WorkScreen(app: a)),
          if (a.branch != null && a.management) ('manage', Icons.insights, DayScreen(app: a, approvals: () => setState(() => tab = 'approvals'))),
          if (a.branch != null && a.approver) ('approvals', Icons.rule, ApprovalsScreen(app: a)),
          if (a.branch != null && a.stockWork) ('history', Icons.history, HistoryScreen(app: a)),
          ('settings', Icons.settings_outlined, SettingsScreen(app: a, signedOut: widget.signedOut)),
        ];
        if (tabs.length == 1) {
          return Entry(title: '${a.membership?['tenant_name'] ?? ''}', children: [
            Text(tr(a.branches.isEmpty ? 'noBranch' : 'noAccess'), textAlign: TextAlign.center),
            const SizedBox(height: 16),
            Act(label: tr('retry'), run: () async { await a.tick(); if (a.branch != null) await a.chooseBranch(a.branch!); }),
            if (a.memberships.length > 1) TextButton(onPressed: widget.company, child: Text(tr('chooseCompany'))),
            TextButton(onPressed: () async { await a.logout(); widget.signedOut(); }, child: Text(tr('logout'))),
          ]);
        }
        final i = tabs.indexWhere((t) => t.$1 == tab).clamp(0, tabs.length - 1);
        return Scaffold(
            appBar: AppBar(
                title: InkWell(
                    onTap: tabs[i].$1 == 'manage' || tabs[i].$1 == 'approvals' ? null : _where,
                    child: Row(mainAxisSize: MainAxisSize.min, children: [
                      Flexible(child: Text(tabs[i].$1 == 'manage' || tabs[i].$1 == 'approvals' ? '${a.membership?['tenant_name'] ?? ''}' : a.stockWork && a.warehouses.isNotEmpty ? '${nameOf(a.branch)} · ${a.placeName}' : nameOf(a.branch), overflow: TextOverflow.ellipsis)),
                      if (tabs[i].$1 != 'manage' && tabs[i].$1 != 'approvals') const Icon(Icons.arrow_drop_down),
                    ]))),
            body: Column(children: [
              if (a.training) _Bar(tr('training'), amber),
              if (a.offline) _Bar(tr('offlineBanner'), red),
              if (a.stockWork && a.outbox.failed > 0) _Bar(tr('failedN', {'n': a.outbox.failed}), red, () => setState(() => tab = 'history')),
              if (a.stockWork && a.outbox.waiting > 0) _Bar(tr('waitingN', {'n': a.outbox.waiting}), amber, () => setState(() => tab = 'history')),
              Expanded(child: KeyedSubtree(key: ValueKey('${tabs[i].$1}${a.api.tenantId}'), child: tabs[i].$3)),
            ]),
            bottomNavigationBar: NavigationBar(
                selectedIndex: i, onDestinationSelected: (n) => setState(() => tab = tabs[n].$1),
                destinations: [
                  for (final (key, icon, _) in tabs) NavigationDestination(icon: key == 'history' ? Badge(isLabelVisible: a.outbox.failed + a.outbox.waiting > 0, label: Text('${a.outbox.failed + a.outbox.waiting}'), child: Icon(icon)) : Icon(icon), label: tr(key)),
                ]));
      });
}

class _Bar extends StatelessWidget {
  const _Bar(this.text, this.color, [this.onTap]);
  final String text;
  final Color color;
  final VoidCallback? onTap;
  @override
  Widget build(BuildContext context) => Material(color: color, child: InkWell(onTap: onTap, child: Padding(padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7), child: Row(children: [Expanded(child: Text(text, style: const TextStyle(color: Colors.white, fontSize: 13, fontWeight: FontWeight.w600))), if (onTap != null) const Icon(Icons.chevron_right, color: Colors.white, size: 18)]))));
}
