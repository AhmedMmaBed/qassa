// The shop till's screens on a phone, a handheld turned sideways and a tablet, in both languages: nothing runs off the screen, and a
// sale can be made from start to end.
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kuw1_ui/kuw1_ui.dart';
import 'package:qassa_pos/l10n.dart';
import 'package:qassa_pos/retail/snapshot.dart';
import 'package:qassa_pos/retail/till.dart';
import 'package:qassa_pos/screens/retail/back.dart';
import 'package:qassa_pos/screens/retail/retail_pos.dart';
import 'package:qassa_pos/screens/shift.dart';
import 'package:qassa_pos/screens/sync.dart';
import 'package:qassa_pos/state.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'till_test.dart' show Server, scan, start;

Widget shell(Widget child) => MaterialApp(theme: kuw1Theme(Brightness.light), locale: Locale(lang.value), supportedLocales: const [Locale('ar'), Locale('en')],
    localizationsDelegates: GlobalMaterialLocalizations.delegates, home: Scaffold(body: child));

Future<(AppState, Till, Server)> show(WidgetTester t, Size size, {Widget Function(AppState, Till)? page}) async {
  t.view.devicePixelRatio = 1;
  t.view.physicalSize = size;
  addTearDown(t.view.reset);
  final s = (await t.runAsync(start))!;
  await t.pumpWidget(shell(page?.call(s.$1, s.$2) ?? RetailPos(app: s.$1, till: s.$2, goShift: () {})));
  await wait(t);
  return s;
}

/// Real time for the made-up server and the pause before a price is asked for.
Future<void> wait(WidgetTester t) async {
  for (var i = 0; i < 10; i++) {
    await t.runAsync(() => Future.delayed(const Duration(milliseconds: 40)));
    await t.pump(const Duration(milliseconds: 100));
  }
}

void main() {
  late Directory dir;
  setUp(() {
    SharedPreferences.setMockInitialValues({'autoPrint': false});
    dir = Snapshots.folder = Directory.systemTemp.createTempSync();
  });
  tearDown(() => dir.deleteSync(recursive: true));

  const sizes = {'small phone': Size(360, 640), 'phone': Size(412, 915), 'phone sideways': Size(800, 360), 'tablet': Size(1280, 800), 'tablet upright': Size(800, 1280)};
  for (final e in sizes.entries) {
    for (final l in ['ar', 'en']) {
      testWidgets('sells on a ${e.key} ($l)', (t) async {
        lang.value = l;
        final (_, till, sv) = await show(t, e.value);
        await t.runAsync(() => scan(till, '111'));
        await wait(t);
        expect(till.total, BigInt.from(500));
        await t.tap(find.text(tr('toPay')));
        await wait(t);
        await t.tap(find.text(tr('tendered')).last);
        await wait(t);
        for (final k in ['2', '.', '5']) { await t.ensureVisible(find.widgetWithText(FilledButton, k)); await t.tap(find.widgetWithText(FilledButton, k)); await t.pump(); }
        await t.ensureVisible(find.text(tr('done')));
        await t.tap(find.text(tr('done')));
        await wait(t);
        expect(till.change, BigInt.from(2000));
        await t.ensureVisible(find.text(tr('sellNow')));
        await t.tap(find.text(tr('sellNow')));
        await wait(t);
        expect(sv.made, hasLength(1));
        expect(find.textContaining('INV-1'), findsOneWidget);
        await t.tap(find.text(tr('done')));
        await wait(t);
        expect(till.lines, isEmpty);
        await t.pumpWidget(const SizedBox());
      });
    }
  }

  for (final e in sizes.entries) {
    testWidgets('one press sells on a ${e.key}', (t) async {
      lang.value = 'ar';
      final (a, till, sv) = await show(t, e.value);
      a.salonSettings = {'knet_reference': true, 'till_one_press': true};
      await t.runAsync(() => scan(till, '111'));
      await wait(t);
      final cash = find.byKey(const ValueKey('one-cash'));
      await t.tap(cash);
      await t.tap(cash, warnIfMissed: false); // pressed twice
      await wait(t);
      expect([sv.to('/pos/checkout').length, sv.made.length, till.lines.length], [1, 1, 0]);
      expect(jsonDecode(sv.to('/pos/checkout').single.body)['payments'], [{'method': 'cash', 'amount': '0.500', 'reference': ''}]);
      expect(find.textContaining('INV-1'), findsOneWidget);
      await t.pumpWidget(const SizedBox());
    });
  }

  testWidgets('one press on KNET asks for the approval number first, and sells at once where the shop wants none', (t) async {
    lang.value = 'en';
    final (a, till, sv) = await show(t, const Size(1280, 800));
    a.salonSettings = {'knet_reference': true, 'till_one_press': true};
    await t.runAsync(() => scan(till, '111'));
    await wait(t);
    await t.tap(find.byKey(const ValueKey('one-knet')));
    await wait(t);
    expect([sv.made.length, till.pays.single.method], [0, 'knet']);
    expect(find.text(tr('approval')), findsOneWidget);
    await t.tap(find.text(tr('cancel')));
    await wait(t);
    a.salonSettings = {'knet_reference': false, 'till_one_press': true};
    till.touch();
    await t.pump();
    await t.tap(find.byKey(const ValueKey('one-knet')));
    await wait(t);
    expect(jsonDecode(sv.to('/pos/checkout').single.body)['payments'], [{'method': 'knet', 'amount': '0.500', 'reference': ''}]);
    await t.pumpWidget(const SizedBox());
  });

  testWidgets('one press without an answer never makes a second invoice, and a refused price opens the window with the reason', (t) async {
    lang.value = 'en';
    final (a, till, sv) = await show(t, const Size(1280, 800));
    a.salonSettings = {'knet_reference': true, 'till_one_press': true};
    await t.runAsync(() => scan(till, '111'));
    await wait(t);
    sv.checkoutStatus = 422;
    sv.checkoutError = {'code': 'discount_over_limit'};
    await t.tap(find.byKey(const ValueKey('one-cash')));
    await wait(t);
    expect(find.text(tr('askManager')), findsOneWidget);
    await t.tap(find.text(tr('cancel')));
    await wait(t);
    sv.checkoutStatus = 201;
    sv.answers = false;
    await t.tap(find.byKey(const ValueKey('one-cash')));
    await wait(t);
    expect(find.byKey(const ValueKey('one-cash')), findsNothing);
    sv.answers = true;
    await t.tap(find.text(tr('sendAgain')));
    await wait(t);
    expect([sv.made.length, till.unfinished], [1, null]);
    await t.pumpWidget(const SizedBox());
  });

  testWidgets('a sale without an answer takes the whole till until it is settled', (t) async {
    lang.value = 'en';
    final (_, till, sv) = await show(t, const Size(412, 915));
    await t.runAsync(() => scan(till, '111'));
    await wait(t);
    sv.answers = false;
    await t.tap(find.text(tr('toPay')));
    await wait(t);
    await t.tap(find.text(tr('sellNow')));
    await wait(t);
    expect(find.text(tr('toPay')), findsNothing);
    sv.answers = true;
    await t.tap(find.text(tr('sendAgain')));
    await wait(t);
    expect([sv.made.length, sv.to('/pos/checkout').length, till.unfinished], [1, 2, null]);
    await t.pumpWidget(const SizedBox());
  });

  testWidgets('a return sends the quantity, the worth and the way back', (t) async {
    lang.value = 'en';
    final inv = <String, dynamic>{'id': 9, 'number': 'INV-9', 'customer': null, 'state': {'balance': '0.000'}, 'payments': [{'method': 'cash', 'direction': 'in', 'amount': '1.000'}],
      'lines': [{'id': 3, 'kind': 'product', 'name_ar': 'حليب', 'name_en': 'Milk with a very long name that does not fit on one line of a phone', 'quantity': '3.000', 'line_total': '1.000', 'returned': '0.000', 'unit_name': 'قطعة', 'serials': []}]};
    final (a, _, sv) = await show(t, const Size(360, 640), page: (a, _) => GoodsBack(app: a, inv: inv));
    a.membership = {...a.membership!, 'permissions': ['pos.sell', 'pos.return']};
    await t.tap(find.widgetWithText(OutlinedButton, tr('back')));
    await wait(t);
    await t.tap(find.text('1').last);
    await t.pump();
    await t.tap(find.text(tr('done')));
    await wait(t);
    await t.enterText(find.byType(TextField), 'Broken');
    await t.pump();
    await t.drag(find.byType(ListView), const Offset(0, -400));
    await t.pump();
    await t.tap(find.text(tr('confirmReturn')));
    await wait(t);
    final r = sv.to('/pos/invoices/9/credit-notes');
    expect(r, hasLength(1));
    expect(r.single.headers['Idempotency-Key'], isNotEmpty);
    expect(find.textContaining('CN-1'), findsOneWidget);
    expect(r.single.body, '{"reason":"Broken","lines":[{"invoice_line_id":3,"amount":"0.333","restock_qty":"1","serials":[]}],"refund":{"method":"cash","amount":"0.333","reference":""}}');
    await t.pumpWidget(const SizedBox());
  });

  testWidgets('the sync screen shows what waits, and offers no way to delete it', (t) async {
    lang.value = 'en';
    final (a, till, sv) = await show(t, const Size(360, 640), page: (a, _) => SyncScreen(app: a));
    await t.runAsync(() async {
      sv.up = false;
      a.offline = true;
      await scan(till, '111');
      await Future.delayed(const Duration(milliseconds: 260));
      await till.checkout();
    });
    await wait(t);
    expect(find.textContaining('OFF-'), findsOneWidget);
    expect(find.byIcon(Icons.delete), findsNothing);
    expect(find.byIcon(Icons.delete_outline), findsNothing);
    await t.pumpWidget(const SizedBox());
  });

  for (final e in sizes.entries) {
    testWidgets('sells a gift card and hands its number over on a ${e.key}', (t) async {
      lang.value = 'ar';
      final (a, till, sv) = await show(t, e.value);
      a..features = {...a.features, 'gift_cards'}..notify();
      till.touch();
      await t.pump();
      await t.tap(find.byTooltip(tr('sellCard')));
      await wait(t);
      await t.tap(find.widgetWithText(ChoiceChip, '10.000 د.ك'));
      await t.pump();
      await t.tap(find.text(tr('cardAdd')));
      await wait(t);
      expect(till.total, BigInt.from(10000));
      await t.tap(find.text(tr('toPay')));
      await wait(t);
      await t.ensureVisible(find.text(tr('sellNow')));
      await t.tap(find.text(tr('sellNow')));
      await wait(t);
      await t.tap(find.text(tr('done')));
      await wait(t);
      expect(find.text('ABCD-EFGH-JKLM-WXYZ'), findsOneWidget);
      expect(sv.made, hasLength(1));
      await t.tap(find.text(tr('done')));
      await wait(t);
      expect(till.empty, isTrue);
      await t.pumpWidget(const SizedBox());
    });
  }

  testWidgets('cash goes to the safe from the shift screen on a small phone', (t) async {
    lang.value = 'en';
    final (a, _, sv) = await show(t, const Size(360, 640), page: (a, _) {
      a..membership = {...a.membership!, 'permissions': ['pos.sell', 'cash.session.open']}..branch = {'id': 1, 'legal_entity': 3}
        ..shift = {'id': 1, 'status': 'open', 'opened_at': '2026-12-29T08:00:00Z', 'opening_float': '5.000', 'expected_now': '40.000'};
      return ShiftScreen(app: a);
    });
    expect(a.branch!['legal_entity'], 3);
    // the made-up server knows no shifts: the one above is put back after the screen has asked
    a..shift = {'id': 1, 'status': 'open', 'opened_at': '2026-12-29T08:00:00Z', 'opening_float': '5.000', 'expected_now': '40.000'}..notify();
    await t.pump();
    await t.tap(find.text(tr('moveCash')));
    await wait(t);
    await t.tap(find.text(tr('amount')));
    await wait(t);
    for (final k in ['2', '0']) { await t.ensureVisible(find.widgetWithText(FilledButton, k)); await t.tap(find.widgetWithText(FilledButton, k)); await t.pump(); }
    await t.ensureVisible(find.text(tr('done')));
    await t.tap(find.text(tr('done')));
    await wait(t);
    await t.tap(find.widgetWithText(FilledButton, tr('moveCash')));
    await wait(t);
    expect([sv.moves.length, sv.moves.values.single['amount']], [1, '20.000']);
    await t.pumpWidget(const SizedBox());
  });
}
