import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:qassa_app/api.dart';
import 'package:qassa_app/l10n.dart';
import 'package:qassa_app/main.dart';
import 'package:qassa_app/screens/salon.dart';
import 'package:shared_preferences/shared_preferences.dart';

final catalogJson = {
  'salon': {'name': 'My Kids', 'business_type': 'kids'},
  'branches': [
    {'id': 2, 'name_ar': 'الجهراء', 'name_en': 'Jahra', 'business_type': 'kids', 'address': '', 'phone': '', 'opens_at': '10:00', 'closes_at': '22:00', 'distance_km': 1.2, 'recommended': true},
    {'id': 1, 'name_ar': 'حولي', 'name_en': 'Hawalli', 'business_type': 'kids', 'address': '', 'phone': '55551234', 'opens_at': '10:00', 'closes_at': '22:00', 'distance_km': 30.5},
  ],
  'categories': [{'id': 1, 'name_ar': 'قصات', 'name_en': 'Cuts', 'business_type': 'kids'}],
  'services': [{'id': 7, 'category': 1, 'business_type': 'kids', 'name_ar': 'قص شعر', 'name_en': 'Haircut', 'duration_minutes': 30, 'price': '4.500'},
    {'id': 8, 'category': 1, 'business_type': 'kids', 'name_ar': 'ضفائر', 'name_en': 'Braids', 'duration_minutes': 40, 'price': '', 'open_price': true}],
};
final meJson = {'id': 1, 'full_name': 'أم سارة', 'phone': '96555550001', 'preferred_language': 'ar', 'beneficiaries': [
  {'id': 11, 'full_name': 'سارة', 'relation': 'child', 'birth_date': null, 'gender': ''}]};

http.Response ok(Object body, [int status = 200]) => http.Response.bytes(utf8.encode(jsonEncode(body)), status);

/// A fake backend that records what the app sends.
class Fake {
  final calls = <String>[];
  bool salonExists = true;
  bool deleteFails = false;
  String? salonSent;
  Api api() => Api(baseUrl: 'http://x', client: MockClient((req) async {
        final p = req.url.path.replaceFirst('/api/v1/app', '');
        calls.add('${req.method} $p');
        salonSent = req.headers['X-Salon'];
        if (!salonExists) return ok({'error': {'code': 'salon_not_found'}}, 404);
        final authed = req.headers['Authorization'] == 'Customer T1';
        switch ('${req.method} $p') {
          case 'GET /catalog': return ok(catalogJson);
          case 'POST /otp/request': return ok({'sent': true, 'channel': 'console', 'expires_in': 300, 'debug_code': '123456'});
          case 'POST /otp/verify':
            final code = (jsonDecode(req.body) as Map)['code'];
            return code == '123456' ? ok({'new': true, 'registration_token': 'R'}) : ok({'error': {'code': 'otp_invalid'}}, 422);
          case 'POST /register': return ok({'token': 'T1', 'me': meJson}, 201);
          case 'GET /me': return authed ? ok(meJson) : ok({}, 401);
          case 'GET /bookings': return ok([]);
          case 'POST /me/delete': return deleteFails ? ok({'error': {'code': 'boom'}}, 500) : http.Response('', 204);
        }
        return ok({'error': {'code': 'unknown'}}, 500);
      }));
}

Future<AppController> start(WidgetTester tester, Fake fake, {bool pick = false, Map<String, String> secrets = const {}}) async {
  FlutterSecureStorage.setMockInitialValues({...secrets});
  SharedPreferences.setMockInitialValues({});
  final c = AppController(api: fake.api(), prefs: await SharedPreferences.getInstance(), locate: false, canPickSalon: pick);
  await tester.pumpWidget(QassaApp(controller: c));
  await tester.pumpAndSettle();
  return c;
}

void main() {
  test('Arabic and English have the same keys', () {
    expect(strings['ar']!.keys.toSet(), strings['en']!.keys.toSet());
  });

  testWidgets('web: without a salon there is no picker — only a message to open the salon link', (tester) async {
    await start(tester, Fake()..salonExists = false);
    expect(find.text(tr('ar', 'no_salon_title')), findsOneWidget);
    expect(find.byType(TextField), findsNothing);
  });

  testWidgets('first screen is login; wrong code is refused; new customer registers and lands on home', (tester) async {
    final fake = Fake();
    await start(tester, fake);
    expect(find.text(tr('ar', 'first_time')), findsOneWidget);
    expect(Directionality.of(tester.element(find.byKey(const Key('phone')))), TextDirection.rtl);
    await tester.enterText(find.byKey(const Key('phone')), '55550001');
    await tester.tap(find.byKey(const Key('send')));
    await tester.pumpAndSettle();
    expect(find.textContaining('123456'), findsOneWidget); // test-environment code banner
    await tester.enterText(find.byKey(const Key('code')), '000000');
    await tester.tap(find.byKey(const Key('verify')));
    await tester.pumpAndSettle();
    expect(find.text(tr('ar', 'err_otp_invalid')), findsOneWidget);
    await tester.enterText(find.byKey(const Key('code')), '123456');
    await tester.tap(find.byKey(const Key('verify')));
    await tester.pumpAndSettle();
    expect(find.text(tr('ar', 'register_title')), findsOneWidget);
    await tester.enterText(find.byKey(const Key('name')), 'أم سارة');
    await tester.tap(find.text(tr('ar', 'add_child')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('child0')), 'سارة');
    await tester.tap(find.byKey(const Key('register')));
    await tester.pumpAndSettle();
    expect(find.text(tr('ar', 'hello', {'name': 'أم'})), findsOneWidget);
    // nearest branch first, marked as recommended (branches sit below the services on the home screen)
    await tester.scrollUntilVisible(find.text('حولي'), 300, scrollable: find.byType(Scrollable).first);
    expect(find.text(tr('ar', 'nearest')), findsOneWidget);
    expect(tester.getTopLeft(find.text('الجهراء')).dy, lessThan(tester.getTopLeft(find.text('حولي')).dy));
  });

  testWidgets('booking flow starts with services and suggests the nearest branch', (tester) async {
    final fake = Fake();
    FlutterSecureStorage.setMockInitialValues({'token:${Uri.base.host}': 'T1'});
    SharedPreferences.setMockInitialValues({});
    final c = AppController(api: fake.api(), prefs: await SharedPreferences.getInstance(), locate: false, canPickSalon: false);
    await tester.pumpWidget(QassaApp(controller: c));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('book_now')));
    await tester.pumpAndSettle();
    expect(find.text(tr('ar', 'step_service')), findsWidgets);
    expect(find.text(tr('ar', 'price_at_salon')), findsOneWidget);   // the open-price service shows no figure
    expect(find.text('ضفائر'), findsOneWidget);
    await tester.tap(find.text('قص شعر'));
    await tester.pumpAndSettle();
    expect(find.text(tr('ar', 'step_branch')), findsWidgets);
    expect(find.text(tr('ar', 'other_branches')), findsOneWidget);
  });

  testWidgets('opening the bookings tab loads the bookings again', (tester) async {
    final fake = Fake();
    await start(tester, fake, secrets: {'token:${Uri.base.host}': 'T1'});
    int loads() => fake.calls.where((c) => c == 'GET /bookings').length;
    final before = loads();
    await tester.tap(find.byIcon(Icons.receipt_long_outlined));
    await tester.pumpAndSettle();
    expect(loads(), greaterThan(before));
  });

  test('salon code or link', () {
    expect(salonSlugFrom(' My-Kids '), 'my-kids');
    expect(salonSlugFrom('my-kids.kuw1.com'), 'my-kids');
    expect(salonSlugFrom('https://my-kids.kuw1.com/dashboard'), 'my-kids');
    expect(salonSlugFrom('https://kuw1.com/?salon=my-kids'), 'my-kids');
    expect(salonSlugFrom('https://evil.example/my-kids'), isNull);
    expect(salonSlugFrom('https://evilkuw1.com'), isNull);
    expect(salonSlugFrom(''), isNull);
  });

  testWidgets('store app: enter the salon once, it is remembered and can be changed', (tester) async {
    final fake = Fake();
    final c = await start(tester, fake, pick: true);
    expect(fake.calls, isEmpty); // nothing is asked of the server before a salon is chosen
    await tester.enterText(find.byKey(const Key('salon')), 'not a salon');
    await tester.tap(find.byKey(const Key('salon_go')));
    await tester.pumpAndSettle();
    expect(find.text(tr('ar', 'salon_missing')), findsOneWidget);
    await tester.enterText(find.byKey(const Key('salon')), 'my-kids.kuw1.com');
    await tester.tap(find.byKey(const Key('salon_go')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('phone')), findsOneWidget);
    expect(fake.salonSent, 'my-kids');
    expect(c.prefs.getString(salonKey), 'my-kids');
    await tester.tap(find.text(tr('ar', 'change_salon')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('salon')), findsOneWidget);
    expect(c.prefs.getString(salonKey), isNull);
  });

  testWidgets('store app: an unknown salon is said so and not remembered', (tester) async {
    final c = await start(tester, Fake()..salonExists = false, pick: true);
    await tester.enterText(find.byKey(const Key('salon')), 'nope');
    await tester.tap(find.byKey(const Key('salon_go')));
    await tester.pumpAndSettle();
    expect(find.text(tr('ar', 'salon_missing')), findsOneWidget);
    expect(c.prefs.getString(salonKey), isNull);
  });

  Future<void> openDelete(WidgetTester tester) async {
    await tester.tap(find.byIcon(Icons.person_outline));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const Key('delete_account')));
    await tester.tap(find.byKey(const Key('delete_account')));
    await tester.pumpAndSettle();
  }

  testWidgets('delete account: only after confirming, then signed out and the login forgotten', (tester) async {
    final fake = Fake();
    final key = 'token:${Uri.base.host}';
    final c = await start(tester, fake, secrets: {key: 'T1'});
    await openDelete(tester);
    await tester.tap(find.text(tr('ar', 'keep_account')));
    await tester.pumpAndSettle();
    expect(fake.calls, isNot(contains('POST /me/delete')));
    await openDelete(tester);
    await tester.tap(find.byKey(const Key('delete_confirm')));
    await tester.pumpAndSettle();
    expect(fake.calls, contains('POST /me/delete'));
    expect(find.byKey(const Key('phone')), findsOneWidget);
    expect(await c.secrets.read(key), isNull);
  });

  testWidgets('delete account: a server failure keeps the customer signed in and says so', (tester) async {
    final c = await start(tester, Fake()..deleteFails = true, secrets: {'token:${Uri.base.host}': 'T1'});
    await openDelete(tester);
    await tester.tap(find.byKey(const Key('delete_confirm')));
    await tester.pumpAndSettle();
    expect(find.text(tr('ar', 'err_unknown')), findsOneWidget);
    expect(c.me, isNotNull);
  });
}
