// The app's frame: a side rail (till, shift, invoices, settings), the salon and branch, and sign-out.
import 'dart:async';

import 'package:flutter/material.dart';

import '../l10n.dart';
import '../update.dart';
import '../state.dart';
import 'invoices.dart';
import 'pos.dart';
import 'printer.dart';
import 'purchases.dart';
import 'shift.dart';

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
          if (a.can('inventory.purchase')) 'purchases',
          'settings',
        ];
        final tab = tabs.contains(cur) ? tabs.indexOf(cur) : 0;
        final dest = {
          'pos': NavigationRailDestination(icon: const Icon(Icons.point_of_sale_outlined), selectedIcon: const Icon(Icons.point_of_sale), label: Text(tr('pos'))),
          'shift': NavigationRailDestination(
              icon: Badge(isLabelVisible: a.shift == null, backgroundColor: Colors.red, child: const Icon(Icons.lock_clock_outlined)),
              selectedIcon: const Icon(Icons.lock_clock), label: Text(tr('shift'))),
          'invoices': NavigationRailDestination(icon: const Icon(Icons.receipt_long_outlined), selectedIcon: const Icon(Icons.receipt_long), label: Text(tr('invoices'))),
          'purchases': NavigationRailDestination(icon: const Icon(Icons.local_shipping_outlined), selectedIcon: const Icon(Icons.local_shipping), label: Text(tr('purchases'))),
          'settings': NavigationRailDestination(icon: const Icon(Icons.settings_outlined), selectedIcon: const Icon(Icons.settings), label: Text(tr('settings'))),
        };
        final page = <String, Widget>{
          'pos': PosScreen(app: a, goShift: () { if (tabs.contains('shift')) setState(() => cur = 'shift'); }),
          'shift': ShiftScreen(app: a),
          'invoices': InvoicesScreen(app: a),
          'purchases': PurchasesScreen(app: a),
          'settings': PrinterScreen(host: a.api.host, onReset: widget.onChangeSalon, app: a),
        };
        return Scaffold(
        body: SafeArea(
          child: Row(children: [
            NavigationRail(
              selectedIndex: tab,
              onDestinationSelected: (i) {
                setState(() => cur = tabs[i]);
                if (tabs[i] == 'pos') a.refreshCatalog(minAge: const Duration(seconds: 5));
              },
              labelType: NavigationRailLabelType.all,
              backgroundColor: Colors.white,
              leading: Padding(padding: const EdgeInsets.symmetric(vertical: 12), child: Image.asset('assets/logo.png', height: 44)),
              trailing: Expanded(child: Align(alignment: Alignment.bottomCenter, child: Padding(
                padding: const EdgeInsets.only(bottom: 12),
                child: Column(mainAxisSize: MainAxisSize.min, children: [
                  TextButton(onPressed: () async { await setLang(lang.value == 'ar' ? 'en' : 'ar'); setState(() {}); }, child: Text(lang.value == 'ar' ? 'English' : 'عربي', style: const TextStyle(fontWeight: FontWeight.w800))),
                  IconButton(tooltip: tr('switchUser'), icon: const Icon(Icons.switch_account_outlined), onPressed: widget.onLock),
                  if (selfUpdates) IconButton(tooltip: tr('checkUpdate'), icon: const Icon(Icons.system_update), onPressed: () => checkUpdate(context, quiet: false)),
                  ValueListenableBuilder(valueListenable: appVersion, builder: (_, v, __) => Text('v$v', style: const TextStyle(fontSize: 11, color: Colors.black54))),
                ]),
              ))),
              destinations: [for (final k in tabs) dest[k]!],
            ),
            const VerticalDivider(width: 1),
            Expanded(child: Column(children: [
              _TopBar(app: a),
              if (a.training)
                Material(color: const Color(0xFFEDE7FF), child: Padding(padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6), child: Row(children: [
                  const Icon(Icons.school_outlined, size: 20),
                  const SizedBox(width: 8),
                  Expanded(child: Text(tr('trainingBanner'), style: const TextStyle(fontWeight: FontWeight.w700))),
                ]))),
              if (a.offline || a.pending > 0)
                Material(
                  color: a.offline ? const Color(0xFFFFF4D6) : const Color(0xFFEAFBF2),
                  child: Padding(padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6), child: Row(children: [
                    Icon(a.offline ? Icons.cloud_off : Icons.cloud_upload_outlined, size: 20),
                    const SizedBox(width: 8),
                    Expanded(child: Text(a.offline ? tr('offlineBanner') : '${a.pending} ${tr('pendingN')}')),
                    if (a.offline && a.pending > 0) Text('${a.pending} ${tr('pendingN')}  ', style: const TextStyle(fontWeight: FontWeight.w700)),
                    if (a.pending > 0) TextButton(onPressed: a.syncNow, child: Text(tr('sendNow'))),
                  ])),
                ),
              Expanded(child: a.loading && a.services.isEmpty
                  ? const Center(child: CircularProgressIndicator())
                  : IndexedStack(index: tab, children: [for (final k in tabs) KeyedSubtree(key: ValueKey(k), child: page[k]!)])),
            ])),
          ]),
        ),
      );
      },
    );
  }
}

class _TopBar extends StatelessWidget {
  const _TopBar({required this.app});
  final AppState app;
  @override
  Widget build(BuildContext context) => Container(
        color: Colors.white,
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
        child: Row(children: [
          Text(app.salonName, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
          const SizedBox(width: 16),
          if (app.branches.length > 1)
            DropdownButton<int>(
              value: app.branch?['id'] as int?,
              underline: const SizedBox(),
              items: app.branches.map((b) => DropdownMenuItem(value: b['id'] as int, child: Text(app.name(b)))).toList(),
              onChanged: (id) => app.setBranch(app.branches.firstWhere((b) => b['id'] == id)),
            )
          else
            Text(app.name(app.branch ?? {}), style: const TextStyle(color: Colors.black54)),
          const Spacer(),
          TextButton.icon(label: Text(tr('refreshData')), icon: const Icon(Icons.refresh), onPressed: () async {
            final ok = await app.refreshAll();
            if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(tr(ok ? 'dataRefreshed' : 'dataRefreshFailed'))));
          }),
          if (app.shift == null)
            Chip(avatar: const Icon(Icons.lock, color: Colors.red, size: 18), label: Text(tr('shiftClosed').split('—').first.trim()))
          else
            Chip(avatar: const Icon(Icons.lock_open, color: Color(0xFF067C44), size: 18), label: Text(tr('shiftOpen'))),
          const SizedBox(width: 8),
          Text('${app.me?['full_name'] ?? ''}', style: const TextStyle(color: Colors.black54)),
        ]),
      );
}
