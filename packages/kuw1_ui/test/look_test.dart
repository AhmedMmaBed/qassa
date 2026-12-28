import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kuw1_ui/kuw1_ui.dart';

double contrast(Color a, Color b) {
  final x = a.computeLuminance(), y = b.computeLuminance();
  return ((x > y ? x : y) + .05) / ((x > y ? y : x) + .05);
}

Widget app(Widget home, {bool still = false, Brightness b = Brightness.light, TextDirection dir = TextDirection.rtl}) => MediaQuery(
    data: MediaQueryData(disableAnimations: still),
    child: MaterialApp(theme: kuw1Theme(b), home: Directionality(textDirection: dir, child: home)));

void main() {
  test('every text colour can be read on every background, light and dark', () {
    for (final t in [Tones.light, Tones.dark]) {
      for (final c in [t.text, t.muted, t.accent, t.good, t.warn, t.bad]) {
        for (final on in [t.page, t.card]) {
          expect(contrast(c, on), greaterThanOrEqualTo(4.5), reason: '$c on $on');
        }
      }
    }
    for (final c in [Fill.info, Fill.warn, Fill.bad, Fill.plain, Brand.blue, Brand.night]) {
      expect(contrast(Colors.white, c), greaterThanOrEqualTo(4.5), reason: 'white on $c');
    }
    for (final b in Brightness.values) {
      final s = kuw1Theme(b).colorScheme;
      expect(contrast(s.onPrimary, s.primary), greaterThanOrEqualTo(4.5));
    }
  });

  test('the times stay inside what was agreed', () {
    expect(Motion.start.inMilliseconds, lessThanOrEqualTo(900));
    expect(Motion.page.inMilliseconds, inInclusiveRange(150, 200));
  });

  testWidgets('the app under the start is built at once, and the start goes by itself', (t) async {
    await t.pumpWidget(app(const StartOverlay(falcon: Falcon.success, child: Scaffold(body: Text('ready')))));
    expect(find.text('ready'), findsOneWidget);
    expect(find.byKey(const Key('kuw1-start')), findsOneWidget);
    await t.pump(const Duration(milliseconds: 1));
    await t.pump(const Duration(milliseconds: 900));
    await t.pump();
    expect(find.byKey(const Key('kuw1-start')), findsNothing);
  });

  testWidgets('a touch ends it', (t) async {
    await t.pumpWidget(app(const StartOverlay(child: Scaffold(body: Text('ready')))));
    await t.tap(find.byKey(const Key('kuw1-start')));
    await t.pump();
    expect(find.byKey(const Key('kuw1-start')), findsNothing);
    expect(find.byType(FalconImage), findsNothing);
  });

  testWidgets('no movement for someone who turned it off', (t) async {
    await t.pumpWidget(app(still: true, const StartOverlay(child: Scaffold(body: Skeleton()))));
    expect(find.byKey(const Key('kuw1-start')), findsNothing);
    await t.pumpAndSettle(); // would time out if anything kept moving
  });

  testWidgets('a page moves in from the reading side', (t) async {
    for (final (dir, side) in [(TextDirection.ltr, 1), (TextDirection.rtl, -1)]) {
      await t.pumpWidget(app(dir: dir, const SizedBox()));
      final c = t.element(find.byType(SizedBox).first);
      final slide = const CalmPages().buildTransitions(MaterialPageRoute<void>(builder: (_) => const SizedBox()), c, const AlwaysStoppedAnimation(0), const AlwaysStoppedAnimation(0), const SizedBox()) as FadeTransition;
      final s = slide.child! as SlideTransition;
      expect(s.position.value.dx * (s.textDirection == TextDirection.rtl ? -1 : 1) * side, greaterThan(0));
    }
  });
}
