import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:kuw1_ui/kuw1_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'core/api.dart';
import 'core/app.dart';
import 'core/l10n.dart';
import 'package:kuw1_hardware/kuw1_hardware.dart';
import 'manage/approvals.dart';
import 'manage/insights.dart';
import 'manage/bookings.dart';
import 'manage/customers.dart';
import 'manage/day.dart';
import 'manage/invoices.dart';
import 'manage/notices.dart';
import 'manage/reports.dart';
import 'manage/team.dart';
import 'money/buying.dart';
import 'money/entry.dart' show allBranches;
import 'money/expenses.dart';
import 'money/settlements.dart';
import 'money/statements.dart';
import 'money/suppliers.dart';
import 'money/treasury.dart';
import 'settings.dart';
import 'stock/work.dart';
import 'ui/kit.dart';
import 'ui/look.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await loadLang();
  await loadLook();
  await ScanHub.it.start();
  runApp(const RetailApp());
}

class RetailApp extends StatelessWidget {
  const RetailApp({super.key, this.home});
  final Widget? home;
  @override
  Widget build(BuildContext context) => ValueListenableBuilder(
      valueListenable: lang,
      builder: (_, code, _) => ValueListenableBuilder(
          valueListenable: look,
          builder: (_, mode, _) => MaterialApp(
          title: 'KUW1', theme: kuw1Theme(Brightness.light), darkTheme: kuw1Theme(Brightness.dark), themeMode: mode, locale: Locale(code), debugShowCheckedModeBanner: false,
          builder: (_, child) => Kuw1Look(child: child!),
          supportedLocales: const [Locale('ar'), Locale('en')], localizationsDelegates: GlobalMaterialLocalizations.delegates, home: home ?? const StartOverlay(falcon: Falcon.success, child: Start()))));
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
        Step.loading => const Scaffold(body: SafeArea(child: Skeleton(hero: true))),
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
  const Entry({super.key, required this.title, required this.children, this.falcon});
  final String title;
  final Falcon? falcon;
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
                        Center(child: falcon == null ? Mark(size: 84, color: accent) : FalconImage(falcon!, height: 150)),
                        const SizedBox(height: 18),
                        Text(title, textAlign: TextAlign.center, style: const TextStyle(fontSize: 21, fontWeight: FontWeight.w800)),
                        const SizedBox(height: 18),
                        ...children,
                        const SizedBox(height: 18),
                        TextButton(onPressed: () => setLang(isAr ? 'en' : 'ar'), child: Text(isAr ? 'English' : 'العربية')),
                        const PrivacyButton(),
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
      Padding(padding: const EdgeInsets.only(top: 10), child: Center(child: Ltr(Uri.parse(widget.app.api.origin).host, style: TextStyle(color: muted)))),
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

  String _ws(String code) => known('ws_$code') ? tr('ws_$code') : code;

  /// The list of what waits on this device may be in another workspace.
  void _toHistory() {
    final a = widget.app;
    if (!a.items.contains('stock_history')) {
      final w = a.workspaces.where((w) => (w['items'] as List).contains('stock_history')).firstOrNull;
      if (w == null) return;
      a.chooseWorkspace('${w['code']}');
    }
    setState(() => tab = 'history');
  }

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
                          if (a.workspaces.length > 1) ...[
                            Title2(tr('workspace')),
                            Wrap(spacing: 8, children: [for (final w in a.workspaces) ChoiceChip(label: Text(_ws('${w['code']}')), selected: w['code'] == a.workspace, onSelected: (_) { setState(() => tab = ''); a.chooseWorkspace('${w['code']}'); })]),
                          ],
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
        if (a.outdated) return Entry(title: 'KUW1', falcon: Falcon.warning, children: [Text(tr('oldVersion'), textAlign: TextAlign.center)]);
        // the server's list, in its order; an item this version does not know is left out
        final tabs = <(String, IconData, Widget)>[
          if (a.branch != null)
            for (final item in a.items)
              ...switch (item) {
                'day' => [('manage', Icons.insights, DayScreen(app: a, approvals: () => setState(() => tab = 'approvals')))],
                'approvals' => [('approvals', Icons.rule, ApprovalsScreen(app: a))],
                'shifts' => [('shiftsTab', Icons.point_of_sale, ShiftsScreen(app: a))],
                'insights' => [('insights', Icons.lightbulb_outline, InsightsScreen(app: a))],
                'reports' => [('reports', Icons.bar_chart, ReportsScreen(app: a))],
                'invoices' => [('invoices', Icons.receipt_long_outlined, InvoicesScreen(app: a))],
                'appointments' => [('appointments', Icons.event_outlined, AppointmentsScreen(app: a))],
                'customers' => [('customers', Icons.people_outline, CustomerList(app: a))],
                'team' => [('team', Icons.badge_outlined, TeamScreen(app: a))],
                'ratings' => [('ratings', Icons.star_outline, RatingsScreen(app: a))],
                'my_work' => [('my_work', Icons.today, MyWorkScreen(app: a))],
                'suppliers_owed' => [('suppliers_owed', Icons.local_shipping_outlined, SuppliersOwedList(app: a))],
                'treasury' => [('treasury', Icons.savings_outlined, TreasuryScreen(app: a))],
                'expenses' => [('expenses', Icons.payments_outlined, ExpensesScreen(app: a))],
                'buying' => [('buying', Icons.shopping_bag_outlined, BuyingScreen(app: a))],
                'settlements' when allBranches(a) => [('settlements', Icons.account_balance_outlined, SettlementsScreen(app: a))],
                'statements' => [('statements', Icons.menu_book_outlined, StatementsScreen(app: a))],
                'stock_work' => [('work', Icons.inventory_2_outlined, WorkScreen(app: a))],
                'stock_history' => [('history', Icons.history, HistoryScreen(app: a))],
                _ => <(String, IconData, Widget)>[],
              },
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
        // five fit at the bottom; with more, the fifth opens the rest
        final bar = tabs.length > 5 ? 4 : tabs.length, rest = tabs.length > 5;
        final i = tabs.indexWhere((t) => t.$1 == tab).clamp(0, tabs.length - 1);
        final listing = rest && tab == 'more';
        final stock = tabs[i].$1 == 'work' || tabs[i].$1 == 'history' || !tabs.any((t) => t.$1 == 'manage' || t.$1 == 'approvals');
        return PopScope(
            canPop: !listing && i < bar, // back from a screen of "More" to the list, and from the list to the first tab
            onPopInvokedWithResult: (done, _) {
              if (!done) setState(() => tab = listing ? '' : 'more');
            },
            child: Scaffold(
            appBar: AppBar(
                toolbarHeight: a.workspaces.length > 1 ? 66 : null,
                title: InkWell(
                    onTap: _where,
                    child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
                      Row(mainAxisSize: MainAxisSize.min, children: [
                        Flexible(child: Text(!stock ? '${a.membership?['tenant_name'] ?? ''}' : a.stockWork && a.warehouses.isNotEmpty ? '${nameOf(a.branch)} · ${a.placeName}' : nameOf(a.branch), overflow: TextOverflow.ellipsis)),
                        const Icon(Icons.arrow_drop_down),
                      ]),
                      if (a.workspaces.length > 1) Text(_ws(a.workspace), style: const TextStyle(fontSize: 12, color: Brand.sky, fontWeight: FontWeight.w600)),
                    ])),
                actions: [
                  if (a.alertsOn) IconButton(tooltip: tr('notices'), onPressed: () => go(context, NoticesScreen(app: a)), icon: Badge(isLabelVisible: a.unread > 0, label: Text(a.unread > 99 ? '99+' : '${a.unread}'), child: const Icon(Icons.notifications_none))),
                ]),
            body: Column(children: [
              if (a.training) Strip(tr('training'), color: Fill.warn),
              if (a.offline) Strip(tr('offlineBanner'), color: Fill.bad),
              if (a.stockWork && a.outbox.failed > 0) Strip(tr('failedN', {'n': a.outbox.failed}), color: Fill.bad, onTap: _toHistory),
              if (a.stockWork && a.outbox.waiting > 0) Strip(tr('waitingN', {'n': a.outbox.waiting}), color: Fill.warn, onTap: _toHistory),
              if (rest && !listing && i >= bar)
                ListTile(dense: true, leading: BackButton(onPressed: () => setState(() => tab = 'more')), title: Text(tr(tabs[i].$1), style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 16)), onTap: () => setState(() => tab = 'more')),
              Expanded(
                  child: listing
                      ? ListView(padding: const EdgeInsets.all(12), children: [for (final (key, icon, _) in tabs.skip(bar)) Card(child: ListTile(leading: Icon(icon, color: accent), title: Text(tr(key)), trailing: const Icon(Icons.chevron_right), onTap: () => setState(() => tab = key)))])
                      : KeyedSubtree(key: ValueKey('${tabs[i].$1}${a.api.tenantId}'), child: tabs[i].$3)),
            ]),
            bottomNavigationBar: NavigationBar(
                selectedIndex: listing || i >= bar ? bar : i, onDestinationSelected: (n) => setState(() => tab = n == bar ? 'more' : tabs[n].$1),
                destinations: [
                  for (final (key, icon, _) in tabs.take(bar)) NavigationDestination(icon: key == 'history' ? Badge(isLabelVisible: a.outbox.failed + a.outbox.waiting > 0, label: Text('${a.outbox.failed + a.outbox.waiting}'), child: Icon(icon)) : Icon(icon), label: tr(key)),
                  if (rest) NavigationDestination(icon: const Icon(Icons.menu), label: tr('moreTab')),
                ])));
      });
}
