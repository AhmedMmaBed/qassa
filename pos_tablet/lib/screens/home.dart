// The app's frame: the parts of the till (a side rail, or a bar below on a phone), the company and branch, and sign-out.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:kuw1_ui/kuw1_ui.dart';

import '../l10n.dart';
import '../update.dart';
import '../retail/till.dart';
import '../state.dart';
import 'invoices.dart';
import 'pos.dart';
import 'printer.dart';
import 'purchases.dart';
import 'retail/retail_pos.dart';
import 'shift.dart';
import 'sync.dart';

class Home extends StatefulWidget {
  const Home({super.key, required this.app, required this.onSignedOut, required this.onChangeSalon, required this.onLock});
  final AppState app;
  final VoidCallback onSignedOut;
  final VoidCallback onChangeSalon;
  final VoidCallback onLock;
  @override
  State<Home> createState() => _HomeState();
}

class _HomeState extends State<Home> with WidgetsBindingObserver {
  String cur = 'pos'; // by name: a tab that appears when a permission changes must not move the person elsewhere
  Timer? _sync;
  Till? _till; // the shop's till, kept while the app is open: its cart outlives a visit to another part
  Till get till => _till ??= Till(widget.app)..open();
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    WidgetsBinding.instance.addPostFrameCallback((_) => checkUpdate(context));
    // every 30 seconds: send receipts kept while offline (and notice when the connection is back)
    var ticks = 0;
    _sync = Timer.periodic(const Duration(seconds: 30), (_) {
      final a = widget.app;
      if (++ticks % 4 == 0 && !a.offline) a.refreshSettings(); // dashboard changes reach the till within ~2 minutes
      if (ticks % 2 == 0 && !a.offline) { a.refreshAccess(); a.refreshCatalog(); } // permissions, new staff, services and prices: within a minute
      if (a.pending > 0 || a.offline) a.syncNow().then((_) { if (!a.offline) a.refreshShift(); });
    });
  }

  void _toast(String t) => ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t)));

  @override
  void didChangeAppLifecycleState(AppLifecycleState s) {
    if (s != AppLifecycleState.resumed) return;
    widget.app.refreshAccess();
    widget.app.refreshCatalog(minAge: const Duration(seconds: 5));
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _sync?.cancel();
    _till?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final a = widget.app;
    return ListenableBuilder(
      listenable: a,
      builder: (context, _) {
        // each person sees only the parts of the till their role allows (the server checks the same)
        final tabs = [
          if (a.can('pos.sell')) 'pos',
          if (a.can('cash.session.open')) 'shift',
          if (a.can('pos.invoices.view')) 'invoices',
          if (a.can('inventory.purchase') && !a.isShop) 'purchases', // a shop buys in the KUW1 app and the dashboard
          'settings',
        ];
        final tab = tabs.contains(cur) ? tabs.indexOf(cur) : 0;
        final red = a.shift == null && !a.shiftHidden;
        final dest = <String, (Widget, IconData)>{
          'pos': (const Icon(Icons.point_of_sale_outlined), Icons.point_of_sale),
          'shift': (Badge(isLabelVisible: red, backgroundColor: Colors.red, child: const Icon(Icons.lock_clock_outlined)), Icons.lock_clock),
          'invoices': (const Icon(Icons.receipt_long_outlined), Icons.receipt_long),
          'purchases': (const Icon(Icons.local_shipping_outlined), Icons.local_shipping),
          'settings': (const Icon(Icons.settings_outlined), Icons.settings),
        };
        final narrow = MediaQuery.sizeOf(context).width < 720;
        void go(int i) {
          setState(() => cur = tabs[i]);
          if (tabs[i] == 'pos') a.refreshCatalog(minAge: const Duration(seconds: 5));
        }
        final page = <String, Widget>{
          'pos': a.isShop
              ? RetailPos(app: a, till: till, goShift: () { if (tabs.contains('shift')) setState(() => cur = 'shift'); })
              : PosScreen(app: a, goShift: () { if (tabs.contains('shift')) setState(() => cur = 'shift'); }),
          'shift': ShiftScreen(app: a),
          'invoices': InvoicesScreen(app: a, onExchange: a.isShop && a.can('pos.sell') ? (x) { if (till.locked || till.lines.isNotEmpty) return _toast(tr('emptyFirst')); till.startExchange(x); setState(() => cur = 'pos'); } : null),
          'purchases': PurchasesScreen(app: a),
          'settings': PrinterScreen(host: a.api.host, onReset: widget.onChangeSalon, app: a),
        };
        return Scaffold(
        bottomNavigationBar: !narrow || tabs.length < 2 ? null : NavigationBar(
            height: 64, selectedIndex: tab, onDestinationSelected: go,
            destinations: [for (final k in tabs) NavigationDestination(icon: dest[k]!.$1, selectedIcon: Icon(dest[k]!.$2), label: tr(k))]),
        body: SafeArea(
          child: Row(children: [
            if (!narrow) NavigationRail(
              selectedIndex: tab,
              onDestinationSelected: go,
              labelType: NavigationRailLabelType.all,
              backgroundColor: Colors.white,
              leading: Padding(padding: const EdgeInsets.symmetric(vertical: 12), child: const Mark(size: 40)),
              trailing: Expanded(child: Align(alignment: Alignment.bottomCenter, child: Padding(
                padding: const EdgeInsets.only(bottom: 12),
                child: Column(mainAxisSize: MainAxisSize.min, children: [
                  TextButton(onPressed: () async { await setLang(lang.value == 'ar' ? 'en' : 'ar'); setState(() {}); }, child: Text(lang.value == 'ar' ? 'English' : 'عربي', style: const TextStyle(fontWeight: FontWeight.w800))),
                  IconButton(tooltip: tr('switchUser'), icon: const Icon(Icons.switch_account_outlined), onPressed: widget.onLock),
                  if (selfUpdates) IconButton(tooltip: tr('checkUpdate'), icon: const Icon(Icons.system_update), onPressed: () => checkUpdate(context, quiet: false)),
                  ValueListenableBuilder(valueListenable: appVersion, builder: (_, v, __) => Text('v$v', style: const TextStyle(fontSize: 11, color: Colors.black54))),
                ]),
              ))),
              destinations: [for (final k in tabs) NavigationRailDestination(icon: dest[k]!.$1, selectedIcon: Icon(dest[k]!.$2), label: Text(tr(k)))],
            ),
            if (!narrow) const VerticalDivider(width: 1),
            Expanded(child: Column(children: [
              _TopBar(app: a, narrow: narrow, onLock: widget.onLock),
              if (a.training)
                Material(color: const Color(0xFFEDE7FF), child: Padding(padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6), child: Row(children: [
                  const Icon(Icons.school_outlined, size: 20),
                  const SizedBox(width: 8),
                  Expanded(child: Text(tr('trainingBanner'), style: const TextStyle(fontWeight: FontWeight.w700))),
                ]))),
              if (a.offline || a.pending > 0 || a.failed > 0)
                Strip(
                    [if (a.offline) tr('offlineBanner'), if (a.pending > 0) '${a.pending} ${tr('pendingN')}', if (a.failed > 0) '${tr('refused')}: ${a.failed}'].join(' · '),
                    color: a.failed > 0 ? Fill.bad : a.offline ? Fill.warn : Fill.info,
                    onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => SyncScreen(app: a)))),
              Expanded(child: a.loading && a.services.isEmpty && !a.isShop
                  ? const Center(child: CircularProgressIndicator())
                  : IndexedStack(index: tab, children: [for (final (i, k) in tabs.indexed) TickerMode(key: ValueKey(k), enabled: i == tab, child: page[k]!)])),
            ])),
          ]),
        ),
      );
      },
    );
  }
}

class _TopBar extends StatelessWidget {
  const _TopBar({required this.app, required this.narrow, required this.onLock});
  final AppState app;
  final bool narrow;
  final VoidCallback onLock;

  Future<void> _refresh(BuildContext context) async {
    final ok = await app.refreshAll();
    if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(tr(ok ? 'dataRefreshed' : 'dataRefreshFailed'))));
  }

  @override
  Widget build(BuildContext context) {
    final muted = Tones.of(context).muted, open = app.shift != null;
    final branch = app.branches.length > 1
        ? DropdownButton<int>(
            value: app.branch?['id'] as int?, underline: const SizedBox(), isDense: true, isExpanded: narrow,
            items: app.branches.map((b) => DropdownMenuItem(value: b['id'] as int, child: Text(app.name(b), overflow: TextOverflow.ellipsis))).toList(),
            onChanged: (id) => app.setBranch(app.branches.firstWhere((b) => b['id'] == id)))
        : Text(app.name(app.branch ?? {}), overflow: TextOverflow.ellipsis, style: TextStyle(color: muted));
    final drawer = app.registers.isEmpty ? null : DropdownButton<int>(
        value: app.register, hint: Text(tr('pickRegister'), overflow: TextOverflow.ellipsis), underline: const SizedBox(), isDense: true, isExpanded: narrow,
        items: [for (final r in app.registers) DropdownMenuItem(value: r['id'] as int, child: Text('${r['name']}', overflow: TextOverflow.ellipsis))],
        onChanged: (id) => app.pickRegister(id!));
    final lock = app.shiftHidden ? null : Chip(visualDensity: VisualDensity.compact, avatar: Icon(open ? Icons.lock_open : Icons.lock, color: open ? Tones.of(context).good : Tones.of(context).bad, size: 18), label: Text(tr(open ? 'shiftOpen' : 'shiftClosed').split('—').first.trim()));
    return Container(
        color: Tones.of(context).card,
        padding: const EdgeInsetsDirectional.fromSTEB(14, 6, 6, 6),
        child: narrow
            ? Row(children: [
                Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(app.salonName, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800)),
                  Row(children: [Expanded(child: branch), if (drawer != null) ...[const SizedBox(width: 8), Expanded(child: drawer)]]),
                ])),
                ?lock,
                PopupMenuButton<String>(
                    tooltip: tr('more'),
                    onSelected: (v) => switch (v) { 'lang' => setLang(lang.value == 'ar' ? 'en' : 'ar'), 'lock' => onLock(), 'update' => checkUpdate(context, quiet: false), _ => _refresh(context) },
                    itemBuilder: (_) => [
                          PopupMenuItem(enabled: false, child: Text('${app.me?['full_name'] ?? ''}')),
                          PopupMenuItem(value: 'refresh', child: Text(tr('refreshData'))),
                          PopupMenuItem(value: 'lang', child: Text(lang.value == 'ar' ? 'English' : 'عربي')),
                          if (selfUpdates) PopupMenuItem(value: 'update', child: Text(tr('checkUpdate'))),
                          PopupMenuItem(value: 'lock', child: Text(tr('switchUser'))),
                        ]),
              ])
            : Row(children: [
                Flexible(child: Text(app.salonName, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800))),
                const SizedBox(width: 16),
                Flexible(child: branch),
                if (drawer != null) ...[const SizedBox(width: 16), drawer],
                const Spacer(),
                IconButton(tooltip: tr('refreshData'), icon: const Icon(Icons.refresh), onPressed: () => _refresh(context)),
                ?lock,
                const SizedBox(width: 8),
                Flexible(child: Text('${app.me?['full_name'] ?? ''}', maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(color: muted))),
                const SizedBox(width: 8),
              ]));
  }
}
