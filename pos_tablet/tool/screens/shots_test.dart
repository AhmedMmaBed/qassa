// Store screenshots and a layout check of the till, drawn from the real screens against a test server with demo data:
//   QASSA_TEST_URL=http://localhost:8000 QASSA_TEST_USER=… QASSA_TEST_PASS=… SHOTS_OUT=/tmp/shots \
//     flutter test tool/screens/shots_test.dart
// Never point it at a real salon: it opens a shift and rings up a sale.
// ignore_for_file: invalid_use_of_visible_for_testing_member
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:package_info_plus/package_info_plus.dart';
import 'package:qassa_pos/api.dart';
import 'package:qassa_pos/l10n.dart' as l10n;
import 'package:qassa_pos/screens/home.dart';
import 'package:qassa_pos/screens/login.dart';
import 'package:qassa_pos/state.dart';
import 'package:shared_preferences/shared_preferences.dart';

// logical size × ratio = the pixels the stores accept
const sizes = {
  'ipad13': (Size(1376, 1032), 2.0), // 2752 × 2064
  'tablet10': (Size(1280, 800), 1.5), // 1920 × 1200
  'tablet7': (Size(960, 600), 2.0), // 1920 × 1200
  'ipad_portrait': (Size(820, 1180), 1.0),
  'phone': (Size(393, 852), 1.0),
};

Future<void> loadFont(String family, String path) async =>
    (FontLoader(family)..addFont(File(path).readAsBytes().then((b) => ByteData.sublistView(b)))).load();

void main() {
  final env = Platform.environment;
  final url = env['QASSA_TEST_URL'], out = env['SHOTS_OUT'] ?? 'build/shots';
  final only = env['SHOTS_ONLY']?.split(',');
  for (final MapEntry(key: name, value: (size, ratio)) in sizes.entries) {
    if (only == null ? name == 'phone' : !only.contains(name)) continue;   // the till is not for phones: only on request
    testWidgets('screens at $name', (tester) async {
      HttpOverrides.global = null;
      SharedPreferences.setMockInitialValues({});
      PackageInfo.setMockInitialValues(appName: 'Qassa POS', packageName: 'x', version: env['SHOTS_VERSION'] ?? '1.0.0', buildNumber: '1', buildSignature: '');
      l10n.lang.value = env['SHOTS_LANG'] ?? 'ar';
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = size;
      addTearDown(tester.view.reset);
      final a = AppState(Api(url!));
      await tester.runAsync(() async {
        await loadFont('Alexandria', 'assets/fonts/Alexandria.ttf');
        await loadFont('MaterialIcons', '${File(Platform.resolvedExecutable).parent.path}/../../material_fonts/MaterialIcons-Regular.otf');
        expect(await a.login(env['QASSA_TEST_USER']!, env['QASSA_TEST_PASS']!), isNull);
        if (a.shift == null) {
          await a.api.post('/pos/sessions', {'branch_id': a.branch!['id'], 'opening_float': '50'});
          await a.refreshShift();
        }
      });
      final root = GlobalKey();
      Widget app(Widget home) => RepaintBoundary(key: root, child: MaterialApp(
            debugShowCheckedModeBanner: false,
            locale: Locale(l10n.lang.value),
            supportedLocales: const [Locale('ar'), Locale('en')],
            localizationsDelegates: const [GlobalMaterialLocalizations.delegate, GlobalWidgetsLocalizations.delegate, GlobalCupertinoLocalizations.delegate],
            theme: ThemeData(colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xFF0CD273), primary: const Color(0xFF067C44)),
                fontFamily: 'Alexandria', scaffoldBackgroundColor: const Color(0xFFF4F7F5),
                inputDecorationTheme: const InputDecorationTheme(border: OutlineInputBorder(), isDense: true)),
            home: home));
      final problems = <String>[];
      Future<void> shot(String step) async {
        for (var i = 0; i < 10; i++) {
          await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 80)));
          await tester.pump(const Duration(milliseconds: 100));
        }
        for (Object? e = tester.takeException(); e != null; e = tester.takeException()) {
          problems.add('$step: ${'$e'.split('\n').first}');
        }
        await tester.runAsync(() async {
          final img = await (root.currentContext!.findRenderObject()! as RenderRepaintBoundary).toImage(pixelRatio: ratio);
          final png = await img.toByteData(format: ui.ImageByteFormat.png);
          await (await File('$out/${name}_$step.png').create(recursive: true)).writeAsBytes(png!.buffer.asUint8List());
        });
      }

      await tester.pumpWidget(app(LoginScreen(app: a, onSignedIn: () {}, onChangeSalon: () {})));
      await tester.runAsync(() => precacheImage(const AssetImage('assets/logo.png'), root.currentContext!));
      await shot('1_login');
      await tester.pumpWidget(app(Home(app: a, onSignedOut: () {}, onChangeSalon: () {}, onLock: () {})));
      for (final s in a.branchServices.take(2)) {
        final f = find.text(a.name(s));
        if (f.evaluate().isNotEmpty) await tester.tap(f.first, warnIfMissed: false);
        await tester.pump(const Duration(milliseconds: 400));
      }
      await shot('2_pos');
      for (final (i, icon) in [Icons.lock_clock_outlined, Icons.receipt_long_outlined, Icons.local_shipping_outlined, Icons.settings_outlined].indexed) {
        final f = find.byIcon(icon);
        if (f.evaluate().isEmpty) continue;
        await tester.tap(f.first, warnIfMissed: false);
        await shot('${i + 3}_${['shift', 'invoices', 'purchases', 'settings'][i]}');
      }
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 60));
      debugPrint(problems.isEmpty ? '$name: no layout errors' : '$name: ${problems.join(' | ')}');
      if (name != 'phone') expect(problems, isEmpty);
    }, skip: url == null);
  }
}
