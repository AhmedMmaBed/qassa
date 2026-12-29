import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api.dart';
import '../l10n.dart';
import '../main.dart';
import '../theme.dart';
import '../ui.dart';
import 'book.dart';
import 'notices.dart';
import 'profile.dart';
import 'visits.dart';
import 'wallet.dart';

/// Signed-in app: home, booking, the customer's bookings and visits, their wallet, their account. A shop that takes no bookings has no booking tab.
class Shell extends StatefulWidget {
  const Shell({super.key, required this.c});
  final AppController c;
  @override
  State<Shell> createState() => _ShellState();
}

class _ShellState extends State<Shell> with WidgetsBindingObserver {
  String tab = 'home';
  final opened = {'home'};   // a tab asks the server for nothing before it is opened
  int turn = 0;              // grows when lists may have changed: they load again
  bool past = false;         // bookings tab: the visits, not the bookings
  ServiceItem? picked;       // a service tapped on the home screen opens the booking at that service
  int bookNonce = 0;

  AppController get c => widget.c;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) c.loadNotices();
  }

  void go(String to, {bool? visits}) => setState(() {
        if (to != tab && to != 'book') turn++;   // one may have just been made, or paid at the counter
        if (to != tab && to == 'home') c.loadNotices();
        if (visits != null) past = visits;
        opened.add(to);
        tab = to;
      });

  void startBooking([ServiceItem? s]) {
    picked = s;
    bookNonce++;
    go('book');
  }

  Future<void> bell() async {
    final n = await Navigator.push<Json>(context, MaterialPageRoute(builder: (_) => NoticesPage(c: c)));
    if (n == null || !mounted) return;
    switch (n['kind']) {
      case 'booking': go('bookings', visits: false);
      case 'rate':
        go('bookings', visits: true);
        final done = await rateVisit(context, c, n['visit'] as int);
        if (done && mounted) setState(() => turn++);
      default: go('wallet');
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = c.t;
    final l = Look.of(context);
    final tabs = {
      'home': (t('tab_home'), Icons.home_outlined, () => HomeTab(c: c, onBook: startBooking, onBell: bell, onWallet: () => go('wallet'), key: ValueKey('home$turn'))),
      if (c.bookable) 'book': (t('tab_book'), Icons.event_available_outlined, () => BookFlow(c: c, initial: picked, key: ValueKey('book$bookNonce'), onDone: () => go('bookings', visits: false))),
      'bookings': (t(c.bookable ? 'tab_bookings' : 'visits'), Icons.receipt_long_outlined, () => BookingsTab(c: c, again: turn, past: past || !c.bookable, onPast: (v) => setState(() => past = v))),
      'wallet': (t('wallet'), Icons.account_balance_wallet_outlined, () => WalletTab(c: c, again: turn)),
      'account': (t('tab_account'), Icons.person_outline, () => AccountTab(c: c)),
    };
    final at = tabs.containsKey(tab) ? tab : 'home';
    return Scaffold(
      body: IndexedStack(index: tabs.keys.toList().indexOf(at), children: [for (final e in tabs.entries) opened.contains(e.key) || e.key == at ? e.value.$3() : const SizedBox()]),
      bottomNavigationBar: Container(
        decoration: BoxDecoration(color: l.surface, border: Border(top: BorderSide(color: l.line))),
        child: SafeArea(top: false, child: Row(children: [
          for (final MapEntry(key: id, value: (label, icon, _)) in tabs.entries)
            Expanded(child: Semantics(selected: at == id, button: true, child: InkWell(
              onTap: () => go(id),
              child: Padding(padding: const EdgeInsets.fromLTRB(2, 8, 2, 10), child: Column(mainAxisSize: MainAxisSize.min, children: [
                Icon(icon, size: 22, color: at == id ? l.link : l.muted),
                Text(label, maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 11, color: at == id ? l.link : l.muted, fontWeight: at == id ? FontWeight.w700 : FontWeight.w400)),
              ])),
            ))),
        ])),
      ),
    );
  }
}

String intlPhone(String phone) {
  final d = phone.replaceAll(RegExp(r'\D'), '');
  return d.length == 8 ? '965$d' : d;
}

class BranchCard extends StatelessWidget {
  const BranchCard({super.key, required this.c, required this.branch, this.onTap, this.selected = false, this.actions = true});
  final AppController c;
  final Branch branch;
  final VoidCallback? onTap;
  final bool selected, actions;
  @override
  Widget build(BuildContext context) {
    final t = c.t;
    return SCard(
      onTap: onTap, selected: selected,
      leading: const Dot(Icons.storefront_outlined),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Wrap(spacing: 6, runSpacing: 2, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Text(branch.name(c.lang), style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 14)),
          if (branch.recommended) Pill(t('nearest'), on: true),
        ]),
        Text([if (branch.address.isNotEmpty) branch.address, '\u2066${branch.hours}\u2069',
          if (branch.distanceKm != null) t('km', {'d': branch.distanceKm!.toStringAsFixed(1)})].join(' · '), style: Look.of(context).cap),
        if (actions && branch.phone.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 6), child: Wrap(spacing: 6, children: [
          OutlinedButton.icon(onPressed: () => launchUrl(Uri.parse('tel:+${intlPhone(branch.phone)}')), icon: const Icon(Icons.call_outlined, size: 16), label: Text(t('call'))),
          OutlinedButton.icon(onPressed: () => launchUrl(Uri.parse('https://wa.me/${intlPhone(branch.phone)}'), mode: LaunchMode.externalApplication),
              icon: const Icon(Icons.chat_outlined, size: 16), label: Text(t('whatsapp'))),
        ])),
      ]),
    );
  }
}

class HomeTab extends StatefulWidget {
  const HomeTab({super.key, required this.c, required this.onBook, required this.onBell, required this.onWallet});
  final AppController c;
  final void Function([ServiceItem? s]) onBook;
  final VoidCallback onBell, onWallet;
  @override
  State<HomeTab> createState() => _HomeTabState();
}

class _HomeTabState extends State<HomeTab> {
  Json? next;

  @override
  void initState() {
    super.initState();
    if (!widget.c.bookable) return;
    widget.c.api.bookings().then((all) {
      final up = all.where((b) => b['status'] == 'booked').toList()..sort((a, b) => (a['starts_at'] as String).compareTo(b['starts_at'] as String));
      if (mounted && up.isNotEmpty) setState(() => next = up.first);
    }).catchError((_) {});
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.c;
    final t = c.t;
    final cat = c.catalog!;
    final l = Look.of(context);
    final types = cat.branches.map((x) => x.businessType).toSet();
    final cats = cat.categories.where((x) => types.contains(x['business_type']) && cat.services.any((s) => s.category == x['id'])).toList();
    return Column(children: [
      PhHead(biz: c.biz, name: cat.salonName, title: cat.salonName, subtitle: t('biz_${c.biz}'),
          trailing: IconButton(key: const Key('bell'), onPressed: widget.onBell, tooltip: t('notices'), color: l.onHead,
              icon: Badge(isLabelVisible: c.unseen > 0, label: Text('${c.unseen}'), child: const Icon(Icons.notifications_none_rounded))),
          child: Padding(padding: const EdgeInsets.only(top: 14), child: Text(t('hello', {'name': c.me!.firstName}),
              style: TextStyle(fontSize: 22, fontWeight: FontWeight.w700, color: l.onHead)))),
      Expanded(child: ListView(padding: const EdgeInsets.all(14), children: [
        if (c.me!.points != null) PointsCard(c: c, onTap: widget.onWallet),
        if (next != null) Container(
          padding: const EdgeInsets.all(14), margin: const EdgeInsets.only(bottom: 12),
          decoration: BoxDecoration(color: Look.of(context).surface, borderRadius: BorderRadius.circular(18), border: Border.all(color: Look.of(context).line)),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(t('next_booking'), style: Look.of(context).cap),
            const SizedBox(height: 2),
            Text('${next!['beneficiary_name']} — ${((next!['services'] as List).first as Json)[c.lang == 'en' ? 'name_en' : 'name_ar']}',
                style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 16)),
            Text(whenLabel(c, next!['starts_at'] as String), style: TextStyle(color: l.ink)),
          ]),
        ),
        if (c.bookable) SizedBox(height: 56, child: FilledButton(key: const Key('book_now'), onPressed: () => widget.onBook(),
            style: FilledButton.styleFrom(backgroundColor: l.accent, foregroundColor: l.onAccent,
                shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18))),
            child: Text('${t('book_now')} ✂️', style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)))),
        if (c.bookable && cat.offers.isNotEmpty) ...[
          const SizedBox(height: 20),
          Row(children: [Expanded(child: Text(t('offers'), style: title18)), Text(t('swipe'), style: Look.of(context).cap)]),
          const SizedBox(height: 8),
          SingleChildScrollView(scrollDirection: Axis.horizontal, child: IntrinsicHeight(child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            for (final o in cat.offers) _OfferCard(c: c, o: o, onTap: () {
              final s = cat.services.where((x) => x.id == o['service']).firstOrNull;
              widget.onBook(s);
            }),
          ]))),
        ],
        if (cats.isNotEmpty) ...[
          const SizedBox(height: 20),
          Text(t('categories'), style: title18),
          const SizedBox(height: 8),
          GridView.extent(maxCrossAxisExtent: 150, shrinkWrap: true, physics: const NeverScrollableScrollPhysics(),   // 3 on a phone, more on a tablet
              mainAxisSpacing: 8, crossAxisSpacing: 8, childAspectRatio: .9, children: [
            for (final x in cats) Material(color: Look.of(context).surface, shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16),
                side: BorderSide(color: Look.of(context).line)), child: InkWell(borderRadius: BorderRadius.circular(16),
                onTap: () => widget.onBook(cat.services.where((s) => s.category == x['id']).firstOrNull),
                child: Padding(padding: const EdgeInsets.all(8), child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
                  SvcImage(url: c.api.url(cat.services.where((s) => s.category == x['id'] && s.image.isNotEmpty).firstOrNull?.image ?? ''), biz: c.biz, size: 56),
                  const SizedBox(height: 6),
                  Text((c.lang == 'en' && (x['name_en'] as String).isNotEmpty ? x['name_en'] : x['name_ar']) as String,
                      textAlign: TextAlign.center, maxLines: 2, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13)),
                ])))),
          ]),
        ],
        if (c.bookable) ...[const SizedBox(height: 20), Text(t('services'), style: title18), const SizedBox(height: 8)],
        for (final s in cat.services.take(6)) ServiceCard(c: c, s: s, onBook: () => widget.onBook(s)),
        const SizedBox(height: 18),
        Text(t('branches'), style: title18),
        const SizedBox(height: 8),
        if (c.locationDenied) Notice(t('location_off')),
        for (final b in cat.branches) BranchCard(c: c, branch: b),
      ])),
    ]);
  }
}

/// Reference `.scard` for a service: photo, name, duration, price and a book button.
class ServiceCard extends StatelessWidget {
  const ServiceCard({super.key, required this.c, required this.s, required this.onBook});
  final AppController c;
  final ServiceItem s;
  final VoidCallback onBook;
  @override
  Widget build(BuildContext context) => SCard(
        onTap: onBook,
        leading: SvcImage(url: c.api.url(s.image), biz: c.biz),
        child: Row(children: [
          Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(s.name(c.lang), style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 14)),
            Text('⏱ ${s.minutes} ${c.t('min')}', style: Look.of(context).cap),
            Text(s.openPrice || s.price.isEmpty ? c.t('price_at_salon') : kwd(s.price, c.lang), style: TextStyle(fontWeight: FontWeight.w700, color: Look.of(context).link)),
          ])),
          FilledButton(onPressed: onBook, style: FilledButton.styleFrom(minimumSize: const Size(0, 40), padding: const EdgeInsets.symmetric(horizontal: 14), textStyle: Theme.of(context).textTheme.titleSmall),
              child: Text(c.t('book'))),
        ]),
      );
}

class _OfferCard extends StatelessWidget {
  const _OfferCard({required this.c, required this.o, required this.onTap});
  final AppController c;
  final Json o;
  final VoidCallback onTap;
  @override
  Widget build(BuildContext context) {
    final l = Look.of(context);
    final regular = o['regular'] as String;
    return Container(width: 190, margin: const EdgeInsetsDirectional.only(end: 10), child: Material(
      color: Look.of(context).surface, shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18), side: BorderSide(color: Look.of(context).line)),
      child: InkWell(borderRadius: BorderRadius.circular(18), onTap: onTap, child: Padding(padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          SvcImage(url: c.api.url((o['image'] as String?) ?? ''), biz: c.biz, size: 56, radius: 14),
          const SizedBox(height: 8),
          Text((c.lang == 'en' && (o['name_en'] as String).isNotEmpty ? o['name_en'] : o['name_ar']) as String,
              maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15)),
          Text(c.t('sessions_n', {'n': '${o['sessions']}'}), style: Look.of(context).cap),
          const Spacer(),
          const SizedBox(height: 10),
          Wrap(spacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
            Text(kwd(o['price'] as String, c.lang), style: TextStyle(fontWeight: FontWeight.w800, color: l.link, fontSize: 15)),
            if (regular != o['price']) Text(kwd(regular, c.lang), style: TextStyle(color: Look.of(context).muted, fontSize: 12, decoration: TextDecoration.lineThrough)),
          ]),
        ]))),
    ));
  }
}

/// Salon wall-clock time from the server's ISO string (e.g. 2026-10-27T09:00:00+03:00), never the device's
/// time zone: a customer abroad must still see the salon's time.
String whenLabel(AppController c, String iso) {
  final date = DateTime.parse(iso.substring(0, 10));
  final hm = iso.substring(11, 16);
  final n = DateTime.now();
  final t0 = DateTime(n.year, n.month, n.day);
  final day = date == t0 ? c.t('today') : date == t0.add(const Duration(days: 1)) ? c.t('tomorrow') : '${date.day}/${date.month}';
  return '$day · \u2066$hm\u2069';
}

class BookingsTab extends StatelessWidget {
  const BookingsTab({super.key, required this.c, required this.again, required this.past, required this.onPast});
  final AppController c;
  final int again;
  final bool past;
  final ValueChanged<bool> onPast;
  @override
  Widget build(BuildContext context) => Column(children: [
        PhHead(biz: c.biz, name: c.catalog!.salonName, title: c.t(c.bookable ? 'my_bookings' : 'visits')),
        if (c.bookable) Padding(padding: const EdgeInsets.fromLTRB(14, 12, 14, 0), child: SizedBox(width: double.infinity, child: Wrap(spacing: 8, runSpacing: 8, children: [
          DChip(label: c.t('bookings'), on: !past, onTap: () => onPast(false)), DChip(key: const Key('past'), label: c.t('visits'), on: past, onTap: () => onPast(true)),
        ]))),
        Expanded(child: past ? VisitsList(c: c, again: again) : BookingsList(c: c, again: again)),
      ]);
}

class BookingsList extends StatefulWidget {
  const BookingsList({super.key, required this.c, required this.again});
  final AppController c;
  final int again;
  @override
  State<BookingsList> createState() => _BookingsListState();
}

class _BookingsListState extends State<BookingsList> {
  String? error;
  int? busy;

  Future<void> run(int id, Future<void> Function() fn) async {
    if (busy != null) return;
    setState(() { busy = id; error = null; });
    try {
      await fn();
    } on ApiError catch (e) {
      if (mounted) setState(() => error = errKey(e.code));
    } finally {
      if (mounted) setState(() => busy = null);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.c;
    final t = c.t;
    final l = Look.of(context);
    return Loads<List<Json>>(lang: c.lang, again: widget.again, load: c.api.bookings, builder: (context, items, reload) => [
      if (error != null) Notice(t(error!), bad: true),
      if (items.isEmpty) Empty(t('no_bookings')),
      for (final b in items) SCard(
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Expanded(child: Text('${b['beneficiary_name']} — ${(b['services'] as List).map((s) => nameIn(c.lang, s as Json)).join('، ')}',
                style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 14))),
            Pill(t('st_${b['status']}'), on: b['status'] == 'booked'),
          ]),
          Text('${whenLabel(c, b['starts_at'] as String)} · ${c.catalog!.branches.where((x) => x.id == b['branch_id']).map((x) => x.name(c.lang)).join()}', style: l.cap),
          if (b['deposit'] != null) Padding(padding: const EdgeInsets.only(top: 4), child: Text(
              t('deposit_line', {'amount': (b['deposit'] as Json)['amount'] as String, 'state': t('dep_${(b['deposit'] as Json)['status']}')}), style: l.cap)),
          if ((b['pay_url'] ?? '') != '') Align(alignment: AlignmentDirectional.centerEnd, child: FilledButton.icon(
            style: FilledButton.styleFrom(minimumSize: const Size(0, 44)),
            onPressed: busy != null ? null : () => run(b['id'] as int, () async {
              final r = await c.api.payDeposit(b['id'] as int);
              await launchUrl(Uri.parse(r['pay_url'] as String), mode: LaunchMode.externalApplication);
            }),
            icon: const Icon(Icons.credit_card, size: 16), label: Text(t('pay_deposit')))),
          if (b['can_cancel'] == true) Align(alignment: AlignmentDirectional.centerEnd, child: TextButton(
            onPressed: busy != null ? null : () async {
              if (!await sure(context, c, t('cancel_sure'), t('cancel'))) return;
              await run(b['id'] as int, () => c.api.cancel(b['id'] as int));
              reload();
              c.loadNotices();
            },
            child: Text(t('cancel'), style: TextStyle(color: l.bad)))),
        ]),
      ),
    ]);
  }
}

/// A question before something that cannot be taken back. False when it is closed without an answer.
Future<bool> sure(BuildContext context, AppController c, String text, String yes) async =>
    await showDialog<bool>(context: context, builder: (x) => AlertDialog(content: Text(text), actions: [
      TextButton(onPressed: () => Navigator.pop(x, false), child: Text(c.t('back'))),
      TextButton(key: const Key('sure'), onPressed: () => Navigator.pop(x, true), child: Text(yes, style: TextStyle(color: Look.of(x).bad))),
    ])) ?? false;

class AccountTab extends StatelessWidget {
  const AccountTab({super.key, required this.c});
  final AppController c;
  @override
  Widget build(BuildContext context) {
    final t = c.t;
    final me = c.me!;
    final l = Look.of(context);
    return Column(children: [
      PhHead(biz: c.biz, name: c.catalog!.salonName, title: t('account'), trailing: TextButton(onPressed: c.toggleLang, child: Text(t('language'), style: TextStyle(color: l.onHead)))),
      Expanded(child: ListView(padding: const EdgeInsets.all(14), children: [
        SCard(key: const Key('profile'), leading: const Dot(Icons.badge_outlined),
            onTap: () => Navigator.push<void>(context, MaterialPageRoute(builder: (_) => ProfilePage(c: c))),
            child: Row(children: [
              Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(me.fullName, style: const TextStyle(fontWeight: FontWeight.w700)),
                Text('\u2066+${me.phone}\u2069', style: l.cap),
                Text(t('profile_hint'), style: l.cap),
              ])),
              Icon(Icons.chevron_right, color: l.muted),
            ])),
        if (c.bookable) ...[
          Head(t('beneficiaries')),
          for (final b in me.beneficiaries) SCard(
            leading: CircleAvatar(radius: 17, backgroundColor: l.soft, child: Text((b['full_name'] as String).characters.first, style: TextStyle(color: l.link, fontWeight: FontWeight.w700))),
            child: Text(b['relation'] == 'self' ? '${b['full_name']} (${t('me')})' : b['full_name'] as String, style: small)),
          Align(alignment: AlignmentDirectional.centerStart, child: OutlinedButton.icon(
            onPressed: () async {
              final messenger = ScaffoldMessenger.of(context);
              final name = await askName(context, t('add_child'), t('child_name'));
              if (name == null || name.trim().isEmpty) return;
              try {
                await c.api.addChild({'full_name': name.trim()});
                await c.refreshMe();
              } on ApiError catch (e) {
                messenger.showSnackBar(SnackBar(content: Text(t(errKey(e.code)))));
              }
            },
            icon: const Icon(Icons.add, size: 18), label: Text(t('add_child')))),
        ],
        Head(t('mode')),
        Wrap(spacing: 8, runSpacing: 8, children: [for (final m in ThemeMode.values) DChip(key: Key('mode_${m.name}'), label: t('mode_${m.name}'), on: c.mode == m, onTap: () => c.setMode(m))]),
        const SizedBox(height: 24),
        OutlinedButton(onPressed: c.signOut, child: Text(t('logout'))),
        if (c.canPickSalon) ...[const SizedBox(height: 8), OutlinedButton(onPressed: c.leaveSalon, child: Text(t('change_salon')))],
        const SizedBox(height: 16),
        TextButton(key: const Key('delete_account'), onPressed: () => _delete(context),
            child: Text(t('delete_account'), style: TextStyle(color: l.bad))),
        PrivacyLink(label: t('privacy')),
      ])),
    ]);
  }

  Future<void> _delete(BuildContext context) async {
    final t = c.t;
    final messenger = ScaffoldMessenger.of(context);
    final ok = await showDialog<bool>(context: context, builder: (ctx) => AlertDialog(
      title: Text(t('delete_account')),
      content: Text(t('delete_body')),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(t('keep_account'))),
        TextButton(key: const Key('delete_confirm'), onPressed: () => Navigator.pop(ctx, true),
            child: Text(t('delete_confirm'), style: const TextStyle(color: Color(0xFFB93A46)))),
      ],
    ));
    if (ok != true) return;
    try {
      await c.deleteAccount();
      messenger.showSnackBar(SnackBar(content: Text(t('deleted'))));
    } on ApiError catch (e) {
      messenger.showSnackBar(SnackBar(content: Text(t(errKey(e.code)))));
    }
  }
}

Future<String?> askName(BuildContext context, String title, String label) {
  final ctl = TextEditingController();
  return showDialog<String>(context: context, builder: (ctx) => AlertDialog(
    title: Text(title), content: TextField(controller: ctl, autofocus: true, decoration: InputDecoration(labelText: label)),
    actions: [TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('✕')), FilledButton(onPressed: () => Navigator.pop(ctx, ctl.text), child: const Text('✓'))],
  ));
}
