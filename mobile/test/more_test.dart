import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/testing.dart';
import 'package:kuw1_ui/kuw1_ui.dart' show FalconImage, Mark, StartOverlay;
import 'package:qassa_app/api.dart';
import 'package:qassa_app/l10n.dart';
import 'package:qassa_app/main.dart';
import 'package:qassa_app/screens/notices.dart';
import 'package:qassa_app/theme.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'app_test.dart' show catalogJson, meJson, ok;

/// The company as the server answers for a customer who has one of everything.
class Server {
  Server({this.shop = false, this.empty = false});
  final bool shop, empty;
  bool down = false;
  final sent = <String, Object?>{};
  int asked(String what) => log.where((x) => x == what).length;
  final log = <String>[];
  Json me = {...meJson, 'full_name': 'سارة علي', 'points': 40, 'packages': [{'name_ar': 'باقة القص', 'name_en': 'Cuts package', 'sessions_left': 2, 'sessions_total': 5, 'expires_on': '2027-01-20'}]};
  Json profile = {'full_name': 'سارة علي', 'email': '', 'phone': '96555550001', 'whatsapp_opt_in': true, 'marketing_opt_in': false};
  bool joined = false;
  int? rating;

  Json get stamp => {'program_id': 3, 'kind': 'stamp', 'name_ar': 'كرت القص', 'name_en': 'Cut card', 'rules': {'stamps_target': 6, 'reward': 'قصة مجانية'}};
  Json get wallet => {
        'cards': [if (joined) {...stamp, 'number': 'ab12cd34', 'status': 'active', 'stamps': 6, 'points': 0, 'tier': '', 'target': 6, 'reward_ready': true}],
        'joinable': [if (!joined) stamp],
        'gift_cards': [
          {'id': 1, 'last4': 'WXYZ', 'amount': '20.000', 'balance': '12.500', 'recipient': '', 'expires_on': '2027-03-01', 'state': 'active'},
          {'id': 2, 'last4': 'QRST', 'amount': '10.000', 'balance': null, 'recipient': 'ريم', 'expires_on': null, 'state': 'active'},
        ],
        'coupons': [{'id': 4, 'code': 'SARA10', 'kind': 'percent', 'value': '10.000', 'min_total': '5.000', 'valid_to': '2027-02-01', 'name_ar': '', 'name_en': ''}],
        'offers': [{'id': 5, 'name_ar': 'خصم نهاية الأسبوع', 'name_en': 'Weekend offer', 'valid_to': null, 'branches': [1]}],
        'store_credit': '3.250', 'owed': '7.000', 'points_min': 100,
        'points_history': [{'kind': 'earn', 'points': 40, 'at': '2026-12-01T10:00:00+03:00'}],
      };
  Json visit(int id) => {'id': id, 'number': 'INV-$id', 'date': '2026-12-20', 'branch_ar': 'حولي', 'branch_en': 'Hawalli', 'total': '15.000', 'returned': '2.000', 'owed': '7.000',
        'points_redeemed': 0, 'rating': rating, 'can_rate': rating == null, 'lines': [{'name_ar': 'قص شعر', 'name_en': 'Haircut', 'qty': '2', 'total': '15.000'}]};
  List<Json> get notices => empty ? [] : [
        {'key': 'booking:1:9', 'kind': 'booking', 'at': '2026-12-30T17:00:00+03:00'},
        {'key': 'rate:9', 'kind': 'rate', 'visit': 9, 'on': '2026-12-20'},
        {'key': 'new', 'kind': 'something_newer'},
      ];

  Api api() => Api(baseUrl: 'http://x', client: MockClient((req) async {
        final what = '${req.method} ${req.url.path.replaceFirst('/api/v1/app', '')}';
        log.add(what);
        if (down) return ok({'error': {'code': 'boom'}}, 500);
        final body = req.body.isEmpty ? <String, dynamic>{} : jsonDecode(req.body) as Json;
        if (req.method == 'POST') sent[what] = body;
        switch (what) {
          case 'GET /catalog': return ok(shop ? {...catalogJson, 'salon': {'name': 'بقالة الخير', 'business_type': 'retail'}, 'services': [], 'categories': []} : {...catalogJson, 'offers': [{'id': 1, 'name_ar': 'باقة خمس قصات', 'name_en': 'Five cuts package', 'service': 7, 'sessions': 5, 'price': '18.000', 'regular': '22.500', 'image': ''}]});
          case 'GET /me': return ok(empty ? {...me, 'points': null, 'packages': []} : me);
          case 'GET /bookings': return ok([]);
          case 'GET /notices': return ok({'items': notices});
          case 'GET /wallet': return ok(empty ? {...wallet, 'joinable': [], 'gift_cards': [], 'coupons': [], 'offers': [], 'store_credit': null, 'owed': '0.000', 'points_history': []} : wallet);
          case 'POST /programs/3/join': joined = true; return ok({'cards': []});
          case 'GET /visits': return ok(req.url.query.isEmpty ? {'items': [visit(9)], 'next': 9} : {'items': [visit(4)], 'next': null});
          case 'POST /visits/9/rate': rating = body['rating'] as int; return ok({'rating': rating, 'review_url': ''});
          case 'GET /me/profile': return ok(profile);
          case 'POST /me/profile':
            if (body['full_name'] == '') return ok({'error': {'code': 'validation_error'}}, 400);
            profile = {...profile, ...body}; me = {...me, 'full_name': profile['full_name']}; return ok(profile);
        }
        return ok({'error': {'code': 'unknown'}}, 404);
      }));
}

Future<AppController> open(WidgetTester tester, Server server, {bool kuw1 = false, String lang = 'ar', Map<String, Object> prefs = const {}}) async {
  final slug = kuw1 ? 'my-kids' : null;
  FlutterSecureStorage.setMockInitialValues({'token:${slug ?? Uri.base.host}': 'T1'});
  SharedPreferences.setMockInitialValues({'lang': lang, ...prefs});
  final c = AppController(api: server.api()..salonSlug = slug, prefs: await SharedPreferences.getInstance(), locate: false, canPickSalon: kuw1);
  await tester.pumpWidget(QassaApp(controller: c));
  await tester.pumpAndSettle();
  return c;
}

Future<void> tab(WidgetTester tester, IconData icon) async {
  await tester.tap(find.byIcon(icon).last);
  await tester.pumpAndSettle();
}

const walletTab = Icons.account_balance_wallet_outlined, visitsTab = Icons.receipt_long_outlined, accountTab = Icons.person_outline;
String ar(String k, [Map<String, String> a = const {}]) => tr('ar', k, a);
Finder page() => find.byType(Scrollable).hitTestable().first;

void main() {
  testWidgets("a company's own app keeps its name, colours, mark and font, and shows nothing of KUW1's", (tester) async {
    tester.platformDispatcher.platformBrightnessTestValue = Brightness.dark;
    addTearDown(tester.platformDispatcher.clearAllTestValues);
    await open(tester, Server(empty: true));
    final l = Look.of(tester.element(find.byKey(const Key('book_now'))));
    expect((l.kuw1, l.head, l.accent), (false, Brand.kids.base, Brand.kids.base));      // and light, though the phone is dark
    expect(l.bg, const Color(0xFFF6F8F6));
    expect(Theme.of(tester.element(find.byKey(const Key('book_now')))).textTheme.bodyMedium!.fontFamily, 'Alexandria');
    expect(find.byType(LogoMark), findsWidgets);
    await tab(tester, walletTab);
    expect(find.text(ar('wallet_empty')), findsOneWidget);
    for (final kuw1 in [Mark, FalconImage, StartOverlay]) {
      expect(find.byType(kuw1), findsNothing);
    }
    expect(find.textContaining('KUW1'), findsNothing);
  });

  testWidgets("KUW1's own app is blue on white, follows the phone's dark mode, and the choice is kept", (tester) async {
    final c = await open(tester, Server(), kuw1: true);
    BuildContext at() => tester.element(find.byKey(const Key('bell')));
    expect((Look.of(at()).accent, Look.of(at()).head), (const Color(0xFF1364E8), Colors.white));
    expect(find.byType(LogoMark), findsNothing);
    tester.platformDispatcher.platformBrightnessTestValue = Brightness.dark;
    addTearDown(tester.platformDispatcher.clearAllTestValues);
    await tester.pumpAndSettle();
    expect(Look.of(at()).bg, const Color(0xFF071426));
    await tab(tester, accountTab);
    await tester.ensureVisible(find.byKey(const Key('mode_light')));
    await tester.tap(find.byKey(const Key('mode_light')));
    await tester.pumpAndSettle();
    expect((c.prefs.getString('mode'), Theme.of(tester.element(find.byKey(const Key('mode_light')))).brightness), ('light', Brightness.light));
  });

  test('words can be read on every ground', () {
    double lum(Color c) => c.computeLuminance();
    double ratio(Color a, Color b) => (lum(a) > lum(b) ? (lum(a) + .05) / (lum(b) + .05) : (lum(b) + .05) / (lum(a) + .05));
    for (final m in Brightness.values) {
      for (final l in [Look.kuw1(m), for (final b in ['kids', 'men', 'women', 'retail']) Look.company(b, m)]) {
        for (final (what, a, b) in [('ink', l.ink, l.bg), ('muted', l.muted, l.surface), ('muted on bg', l.muted, l.bg), ('head', l.onHead, l.head), ('head2', l.onHeadSoft, l.head), ('accent', l.onAccent, l.accent),
            ('primary', l.onPrimary, l.primary), ('link', l.link, l.surface), ('link on tint', l.link, l.soft), ('bad', l.bad, l.badBg), ('bad on card', l.bad, l.surface), ('warn', l.warn, l.warnBg)]) {
          expect(ratio(a, b), greaterThanOrEqualTo(4.5), reason: '$what, $m, kuw1 ${l.kuw1}, ${l.accent}');
        }
      }
    }
  });

  testWidgets('wallet: everything held here, joining a card, and never a gift card code', (tester) async {
    final server = Server();
    await open(tester, server);
    expect(server.asked('GET /wallet'), 0);        // nothing is asked before the tab is opened
    await tab(tester, walletTab);
    expect(find.text(ar('owed', {'amount': '7.000 د.ك'})), findsOneWidget);
    expect(find.text(ar('points_min', {'n': '100'})), findsOneWidget);      // 40 points cannot be spent yet
    expect(find.text('3.250 د.ك'), findsOneWidget);
    await tester.scrollUntilVisible(find.byKey(const Key('join_3')), 200, scrollable: page());
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('join_3')));
    await tester.pumpAndSettle();
    expect(server.asked('POST /programs/3/join'), 1);
    await tester.scrollUntilVisible(find.text(ar('reward_ready')), 200, scrollable: page());
    expect(find.text(ar('promise_stamp', {'n': '6', 'reward': 'قصة مجانية'})), findsOneWidget);
    expect(find.textContaining('ab12cd34'), findsOneWidget);
    await tester.scrollUntilVisible(find.textContaining('WXYZ'), 200, scrollable: page());
    expect(find.text('12.500 د.ك'), findsOneWidget);
    await tester.scrollUntilVisible(find.text(ar('gift_to', {'name': 'ريم'})), 200, scrollable: page());
    await tester.scrollUntilVisible(find.textContaining('SARA10'), 200, scrollable: page());
    expect(find.textContaining('10%'), findsOneWidget);
    await tester.scrollUntilVisible(find.text('خصم نهاية الأسبوع'), 200, scrollable: page());
  });

  testWidgets('visits: what was bought and is owed, older ones, and one rating', (tester) async {
    final server = Server();
    await open(tester, server);
    await tab(tester, visitsTab);
    await tester.tap(find.byKey(const Key('past')));
    await tester.pumpAndSettle();
    expect(find.text(ar('left_to_pay', {'amount': '7.000 د.ك'})), findsOneWidget);
    await tester.tap(find.text('قص شعر'));
    await tester.pumpAndSettle();
    expect((find.text('قص شعر × 2').evaluate().length, find.text('2.000 د.ك').evaluate().length, find.textContaining('INV-9').evaluate().length), (1, 1, 1));
    await tester.tap(find.byKey(const Key('older')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('rate_4')), findsOneWidget);
    expect(find.byKey(const Key('older')), findsNothing);
    await tester.ensureVisible(find.byKey(const Key('rate_9')));
    await tester.tap(find.byKey(const Key('rate_9')));
    await tester.pumpAndSettle();
    expect(tester.widget<FilledButton>(find.byKey(const Key('rate_send'))).onPressed, isNull);     // no stars yet
    await tester.tap(find.byKey(const Key('star4')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('rate_send')));
    await tester.pumpAndSettle();
    expect(server.sent['POST /visits/9/rate'], {'rating': 4, 'comment': ''});
    expect(find.text(ar('thanks')), findsOneWidget);
    await tester.tap(find.byKey(const Key('rate_done')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('rate_9')), findsNothing);
  });

  testWidgets('notices: counted until seen, remembered, and opened where they belong', (tester) async {
    final server = Server();
    final c = await open(tester, server);
    expect(c.unseen, 3);
    await tester.tap(find.byKey(const Key('bell')));
    await tester.pumpAndSettle();
    expect(c.unseen, 0);
    expect(find.descendant(of: find.byType(NoticesPage), matching: find.byType(InkWell)), findsNWidgets(2 + 1));   // two known kinds and the back button; the newer one is left out
    await tester.tap(find.text(ar('n_rate')));
    await tester.pumpAndSettle();
    expect(find.text(ar('rate_title')), findsOneWidget);
    expect(c.prefs.getStringList('notices.seen'), contains('rate:9'));
  });

  testWidgets('own details: saved, refused with a reason, and offers only when asked for', (tester) async {
    final server = Server();
    final c = await open(tester, server);
    await tab(tester, accountTab);
    await tester.tap(find.byKey(const Key('profile')));
    await tester.pumpAndSettle();
    expect(tester.widget<SwitchListTile>(find.byKey(const Key('marketing_opt_in'))).value, isFalse);
    await tester.tap(find.byKey(const Key('marketing_opt_in')));
    await tester.pumpAndSettle();
    expect(server.sent['POST /me/profile'], {'marketing_opt_in': true});
    await tester.enterText(find.byKey(const Key('p_name')), '');
    await tester.tap(find.byKey(const Key('p_save')));
    await tester.pumpAndSettle();
    expect(find.text(ar('err_details')), findsOneWidget);
    await tester.enterText(find.byKey(const Key('p_name')), 'سارة محمد');
    await tester.tap(find.byKey(const Key('p_save')));
    await tester.pumpAndSettle();
    expect(c.me!.fullName, 'سارة محمد');
  });

  testWidgets('a shop without bookings has none of them, and speaks of a shop', (tester) async {
    final server = Server(shop: true);
    await open(tester, server);
    expect(find.byKey(const Key('book_now')), findsNothing);
    expect(find.text(ar('tab_book')), findsNothing);
    expect(server.asked('GET /bookings'), 0);
    await tab(tester, visitsTab);
    expect(find.byKey(const Key('past')), findsNothing);
    expect(find.text(ar('left_to_pay', {'amount': '7.000 د.ك'})), findsOneWidget);
    await tab(tester, accountTab);
    await tester.ensureVisible(find.byKey(const Key('delete_account')));
    await tester.tap(find.byKey(const Key('delete_account')));
    await tester.pumpAndSettle();
    expect(find.text(ar('delete_body_shop')), findsOneWidget);
  });

  testWidgets('a failure says so and can be tried again', (tester) async {
    final server = Server();
    await open(tester, server);
    server.down = true;
    await tab(tester, walletTab);
    expect(find.text(ar('err_unknown')), findsOneWidget);
    server.down = false;
    await tester.tap(find.text(ar('retry')));
    await tester.pumpAndSettle();
    expect(find.text(ar('err_unknown')), findsNothing);
    expect(find.text('3.250 د.ك'), findsOneWidget);
  });

  testWidgets('changing the language tells the company which one to write in', (tester) async {
    final server = Server();
    final c = await open(tester, server);
    c.toggleLang();
    await tester.pumpAndSettle();
    expect(server.sent['POST /me/profile'], {'preferred_language': 'en'});
  });

  for (final lang in ['ar', 'en']) {
    for (final kuw1 in [true, false]) {
      testWidgets('small phone, large text, dark: nothing is cut off ($lang, ${kuw1 ? 'KUW1' : 'company'})', (tester) async {
        tester.view
          ..physicalSize = const Size(320, 640)
          ..devicePixelRatio = 1;
        tester.platformDispatcher.textScaleFactorTestValue = 1.6;
        addTearDown(tester.view.reset);
        addTearDown(tester.platformDispatcher.clearAllTestValues);
        await open(tester, Server()..joined = true, kuw1: kuw1, lang: lang, prefs: {'mode': 'dark'});
        expect(Directionality.of(tester.element(find.byKey(const Key('bell')))), lang == 'ar' ? TextDirection.rtl : TextDirection.ltr);
        Future<void> down() async {
          for (var i = 0; i < 8; i++) {
            await tester.drag(page(), const Offset(0, -400));
            await tester.pump(const Duration(milliseconds: 400));
          }
          final e = tester.takeException();
          expect(e, isNull, reason: e is FlutterError ? e.toStringDeep() : '');
        }
        await down();
        for (final t in [walletTab, visitsTab, accountTab]) {
          await tab(tester, t);
          await down();
        }
        await tab(tester, visitsTab);
        await tester.tap(find.byKey(const Key('past')));
        await tester.pumpAndSettle();
        await down();
      });
    }
  }
}
