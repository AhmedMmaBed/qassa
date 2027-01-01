// Every screen each person is offered, opened against a real server with made-up data: nothing is refused, nothing stays loading,
// nothing breaks. QASSA_TEST_URL, QASSA_TEST_PASS and QASSA_TEST_PEOPLE (e-mails, comma separated); skipped without them.
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:kuw1_ui/kuw1_ui.dart';
import 'package:qassa_retail/core/api.dart';
import 'package:qassa_retail/core/app.dart';
import 'package:qassa_retail/core/l10n.dart';
import 'package:qassa_retail/core/vault.dart';
import 'package:qassa_retail/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

class Watched extends http.BaseClient {
  final inner = http.Client();
  final bad = <String>[], times = <(int, String)>[];
  int open = 0, calls = 0;
  @override
  Future<http.StreamedResponse> send(http.BaseRequest r) async {
    final w = Stopwatch()..start();
    open++;
    calls++;
    try {
      final a = await inner.send(r);
      times.add((w.elapsedMilliseconds, '${r.method} ${r.url.path}'));
      if (a.statusCode >= 400) bad.add('${a.statusCode} ${r.method} ${r.url.path}?${r.url.query}');
      return a;
    } finally {
      open--;
    }
  }
}

void main() {
  final env = Platform.environment, url = env['QASSA_TEST_URL'], people = (env['QASSA_TEST_PEOPLE'] ?? '').split(',').where((x) => x.isNotEmpty);
  LiveTestWidgetsFlutterBinding.ensureInitialized();

  for (final who in people) {
    testWidgets('every screen offered to $who', (t) async {
      HttpOverrides.global = null;
      t.view.physicalSize = const Size(390, 844);
      t.view.devicePixelRatio = 1;
      addTearDown(t.view.reset);
      final m = TestWidgetsFlutterBinding.instance.defaultBinaryMessenger;
      m.setMockMethodCallHandler(const MethodChannel('qassa/device'), (_) async => 'Test');
      m.setMockMethodCallHandler(const MethodChannel('dev.fluttercommunity.plus/package_info'), (_) async => {'appName': 'KUW1', 'packageName': 'x', 'version': '9.0.0', 'buildNumber': '9'});
      SharedPreferences.setMockInitialValues({});
      lang.value = 'ar';
      final net = Watched(), a = App(Api(url!, client: net, vault: MemoryVault()));
      expect(await a.login(who, env['QASSA_TEST_PASS']!), isNull);
      await a.choose(a.memberships.first);

      /// Until the network is quiet and the skeletons are gone.
      Future<void> settle(String where) async {
        for (var i = 0; i < 100; i++) {
          await t.pump(const Duration(milliseconds: 100));
          if (i > 2 && net.open == 0 && find.byType(Skeleton).evaluate().isEmpty) return;
        }
        fail('$where: still loading after ten seconds');
      }

      final seen = <String>[];
      await t.pumpWidget(MaterialApp(theme: kuw1Theme(Brightness.light), home: Directionality(textDirection: TextDirection.rtl, child: Home(app: a, signedOut: () {}, company: () {}))));
      await settle('start');
      for (final w in [...a.workspaces]) {
        await a.chooseWorkspace('${w['code']}');
        await settle('${w['code']}');
        final bar = t.widget<NavigationBar>(find.byType(NavigationBar)), n = bar.destinations.length;
        Future<void> show(int i) async {
          t.widget<NavigationBar>(find.byType(NavigationBar)).onDestinationSelected!(i);
          await settle('${w['code']} tab $i');
        }

        for (var i = 0; i < n; i++) {
          await show(i);
          final label = (bar.destinations[i] as NavigationDestination).label;
          if (label != tr('moreTab')) {
            seen.add('${w['code']}/$label');
            continue;
          }
          final rest = find.byType(ListTile).evaluate().length;
          for (var k = 0; k < rest; k++) {
            await show(i);
            final tile = t.widget<ListTile>(find.byType(ListTile).at(k));
            tile.onTap!();
            await settle('${w['code']} more $k');
            seen.add('${w['code']}/${(tile.title! as Text).data}');
          }
        }
      }
      await t.pumpWidget(const SizedBox());
      a.dispose();
      final slow = ([...net.times]..sort((x, y) => y.$1.compareTo(x.$1))).take(3);
      // ignore: avoid_print
      print('$who: ${seen.length} screens, ${net.calls} requests; slowest: ${slow.map((x) => '${x.$1} ms ${x.$2}').join(', ')}');
      expect(net.bad, isEmpty);
      expect(seen, isNotEmpty);
    }, timeout: const Timeout(Duration(minutes: 2)));
  }
  if (url == null || people.isEmpty) test('live screens', () {}, skip: 'set QASSA_TEST_URL and QASSA_TEST_PEOPLE');
}
