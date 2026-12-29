import 'package:flutter/cupertino.dart' show CupertinoPageTransitionsBuilder;
import 'package:flutter/material.dart';
import 'package:kuw1_ui/kuw1_ui.dart' show CalmPages, Mark, Tones, kFont, kFontArabic;
import 'package:kuw1_ui/kuw1_ui.dart' as k show Brand;

/// brand, brand-700, brand-soft per business type (kids default), from the approved design (reference/salon-pos-demo/assets/css/themes.css).
class Brand {
  const Brand(this.base, this.dark, this.soft);
  final Color base, dark, soft;
  static const kids = Brand(Color(0xFF0CD273), Color(0xFF067C44), Color(0xFFEAFBF2));
  static const men = Brand(Color(0xFFC9A24B), Color(0xFF7A5A12), Color(0xFFF7F0E1));
  static const women = Brand(Color(0xFFEC6F9A), Color(0xFFB02A5B), Color(0xFFFDECF2));
  static const retail = Brand(Color(0xFF8DB9FF), Color(0xFF1157CF), Color(0xFFEAF2FF));
  static Brand of(String? biz) => switch (biz) { 'men' => men, 'women' => women, 'retail' => retail, _ => kids };
}

/// Every colour of a screen. A company's own app and web page wear its colours; the KUW1 app wears KUW1's. Light and dark for both.
class Look extends ThemeExtension<Look> {
  const Look({required this.kuw1, required this.bg, required this.surface, required this.surface2, required this.ink, required this.muted, required this.line,
      required this.lineStrong, required this.head, required this.onHead, required this.onHeadSoft, required this.accent, required this.onAccent, required this.link,
      required this.soft, required this.primary, required this.onPrimary, required this.bad, required this.badBg, required this.warn, required this.warnBg});
  final bool kuw1;
  final Color bg, surface, surface2, ink, muted, line, lineStrong;
  final Color head, onHead, onHeadSoft;   // the bar on top
  final Color accent, onAccent;           // the one action a screen is for
  final Color link, soft;                 // brand-coloured words and icons, and the tint behind them
  final Color primary, onPrimary;         // other filled buttons, chosen chips
  final Color bad, badBg, warn, warnBg;
  static const rMd = 12.0, rLg = 18.0, onDark = Color(0xFF081510);

  static Look of(BuildContext c) => Theme.of(c).extension<Look>()!;

  /// The company's own colours. In light these are the approved design's, unchanged.
  factory Look.company(String? biz, Brightness mode) {
    final b = Brand.of(biz);
    if (mode == Brightness.light) {
      return Look(kuw1: false, bg: const Color(0xFFF6F8F6), surface: Colors.white, surface2: const Color(0xFFF0F4F1), ink: onDark, muted: const Color(0xFF5C6862),
          line: const Color(0xFFDDE5E0), lineStrong: const Color(0xFFCCD7D0), head: b.base, onHead: onDark, onHeadSoft: onDark, accent: b.base, onAccent: onDark,
          link: b.dark, soft: b.soft, primary: onDark, onPrimary: Colors.white, bad: const Color(0xFFA52E3B), badBg: const Color(0xFFFCECEF),
          warn: const Color(0xFF8B5A08), warnBg: const Color(0xFFFFF5DA));
    }
    const card = Color(0xFF16211C);
    return Look(kuw1: false, bg: const Color(0xFF0C1411), surface: card, surface2: const Color(0xFF1E2B25), ink: const Color(0xFFEDF4F0), muted: const Color(0xFFA6B6AE),
        line: const Color(0xFF2A3932), lineStrong: const Color(0xFF3C4E46), head: b.base, onHead: onDark, onHeadSoft: onDark, accent: b.base, onAccent: onDark,
        link: b.base, soft: Color.alphaBlend(b.base.withValues(alpha: .16), card), primary: b.base, onPrimary: onDark,
        bad: const Color(0xFFFF9DA6), badBg: const Color(0xFF3A1B20), warn: const Color(0xFFFBC865), warnBg: const Color(0xFF35290F));
  }

  /// KUW1's own: blue on white, or on night (packages/kuw1_ui).
  factory Look.kuw1(Brightness mode) {
    final dark = mode == Brightness.dark, t = dark ? Tones.dark : Tones.light;
    final blue = dark ? k.Brand.sky : k.Brand.blue, onBlue = dark ? k.Brand.night : Colors.white;
    Color tint(Color c, double a) => Color.alphaBlend(c.withValues(alpha: a), t.card);
    return Look(kuw1: true, bg: t.page, surface: t.card, surface2: tint(t.accent, .06), ink: t.text, muted: t.muted, line: t.line, lineStrong: tint(t.muted, .5),
        head: t.card, onHead: t.text, onHeadSoft: t.muted, accent: blue, onAccent: onBlue, link: t.accent, soft: tint(t.accent, .1),
        primary: blue, onPrimary: onBlue, bad: t.bad, badBg: tint(t.bad, .1), warn: t.warn, warnBg: tint(t.warn, .1));
  }

  TextStyle get cap => TextStyle(fontSize: 12, color: muted);

  @override
  Look copyWith() => this;
  @override
  Look lerp(Look? other, double t) => t < .5 || other == null ? this : other;
}

ThemeData themeFor(Look l, Brightness brightness) {
  final font = l.kuw1 ? kFont : 'Alexandria', more = l.kuw1 ? kFontArabic : null;
  final base = ThemeData(useMaterial3: true, fontFamily: font, fontFamilyFallback: more, brightness: brightness);
  TextStyle s(double size, FontWeight w) => TextStyle(fontFamily: font, fontFamilyFallback: more, fontSize: size, fontWeight: w);
  final corner = RoundedRectangleBorder(borderRadius: BorderRadius.circular(Look.rMd));
  return base.copyWith(
    extensions: [l],
    scaffoldBackgroundColor: l.bg,
    colorScheme: ColorScheme.fromSeed(seedColor: l.link, brightness: brightness).copyWith(primary: l.primary, onPrimary: l.onPrimary, secondary: l.accent, surface: l.surface,
        onSurface: l.ink, onSurfaceVariant: l.muted, outline: l.lineStrong, outlineVariant: l.line, error: l.bad),
    textTheme: base.textTheme.apply(bodyColor: l.ink, displayColor: l.ink),
    pageTransitionsTheme: const PageTransitionsTheme(builders: {TargetPlatform.android: CalmPages(), TargetPlatform.iOS: CupertinoPageTransitionsBuilder(), TargetPlatform.linux: CalmPages(), TargetPlatform.macOS: CalmPages(), TargetPlatform.windows: CalmPages()}),
    appBarTheme: AppBarTheme(backgroundColor: l.surface, foregroundColor: l.ink, elevation: 0, scrolledUnderElevation: 0,
        titleTextStyle: s(17, FontWeight.w700).copyWith(color: l.ink), shape: Border(bottom: BorderSide(color: l.line))),
    cardTheme: CardThemeData(color: l.surface, elevation: 0, margin: EdgeInsets.zero,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(Look.rLg), side: BorderSide(color: l.line))),
    dialogTheme: DialogThemeData(backgroundColor: l.surface, surfaceTintColor: Colors.transparent),
    bottomSheetTheme: BottomSheetThemeData(backgroundColor: l.surface, surfaceTintColor: Colors.transparent, showDragHandle: true),
    dividerColor: l.line,
    inputDecorationTheme: InputDecorationTheme(filled: true, fillColor: l.surface, contentPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 12),
        enabledBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(Look.rMd), borderSide: BorderSide(color: l.lineStrong)),
        focusedBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(Look.rMd), borderSide: BorderSide(color: l.link, width: 2)),
        border: OutlineInputBorder(borderRadius: BorderRadius.circular(Look.rMd))),
    filledButtonTheme: FilledButtonThemeData(style: FilledButton.styleFrom(backgroundColor: l.primary, foregroundColor: l.onPrimary,
        minimumSize: const Size.fromHeight(52), textStyle: s(17, FontWeight.w600), shape: corner)),
    outlinedButtonTheme: OutlinedButtonThemeData(style: OutlinedButton.styleFrom(foregroundColor: l.ink, side: BorderSide(color: l.lineStrong),
        textStyle: s(13, FontWeight.w600), padding: const EdgeInsets.symmetric(horizontal: 10), minimumSize: const Size(0, 44), shape: corner)),
    textButtonTheme: TextButtonThemeData(style: TextButton.styleFrom(foregroundColor: l.ink, textStyle: s(14, FontWeight.w600))),
  );
}

/// What stands for the company at the top of a screen. In the KUW1 app: its first letter, or KUW1's bars where no company is chosen yet.
class CompanyMark extends StatelessWidget {
  const CompanyMark({super.key, required this.biz, this.name = '', this.size = 40});
  final String? biz;
  final String name;
  final double size;
  @override
  Widget build(BuildContext context) {
    final l = Look.of(context);
    if (!l.kuw1) return LogoMark(biz: biz, size: size);
    if (name.isEmpty) return Mark(size: size, color: l.accent);
    return ExcludeSemantics(child: Container(width: size, height: size, alignment: Alignment.center,
        decoration: BoxDecoration(color: l.soft, borderRadius: BorderRadius.circular(size * .28)),
        child: Text(name.characters.first, textScaler: TextScaler.noScaling, style: TextStyle(color: l.link, fontSize: size * .46, height: 1.2, fontWeight: FontWeight.w700))));
  }
}

/// The design's logo: scissors on the brand colour with a per-type accent (crown / moustache / bow).
class LogoMark extends StatelessWidget {
  const LogoMark({super.key, required this.biz, this.size = 40});
  final String? biz;
  final double size;
  @override
  Widget build(BuildContext context) => CustomPaint(size: Size.square(size), painter: _LogoPainter(biz));
}

class _LogoPainter extends CustomPainter {
  _LogoPainter(this.biz);
  final String? biz;
  @override
  void paint(Canvas c, Size s) {
    c.scale(s.width / 64);
    c.drawRRect(RRect.fromRectAndRadius(const Rect.fromLTWH(0, 0, 64, 64), const Radius.circular(18)), Paint()..color = Brand.of(biz).base);
    final fill = Paint()..style = PaintingStyle.fill;
    if (biz == 'retail') {   // a shop: a bag, not scissors
      c.drawRRect(RRect.fromRectAndRadius(const Rect.fromLTWH(16, 25, 32, 27), const Radius.circular(6)), fill..color = Look.onDark);
      c.drawArc(const Rect.fromLTWH(23, 13, 18, 22), 3.14159, 3.14159, false, Paint()..style = PaintingStyle.stroke..strokeWidth = 4..color = Look.onDark);
      return;
    }
    if (biz == 'kids' || biz == null) {
      c.drawPath(Path()..moveTo(20, 15)..lineTo(24, 10)..lineTo(28, 15)..lineTo(32, 10)..lineTo(36, 15)..lineTo(40, 10)..lineTo(44, 15)
        ..lineTo(44, 19)..lineTo(20, 19)..close(), fill..color = const Color(0xFFFFC83D));
    } else if (biz == 'men') {
      c.drawPath(Path()..moveTo(32, 17)..cubicTo(29, 12, 23, 12, 20, 16)..cubicTo(23, 15, 26, 16, 28, 18)..cubicTo(30, 19, 32, 18, 32, 17)
        ..moveTo(32, 17)..cubicTo(35, 12, 41, 12, 44, 16)..cubicTo(41, 15, 38, 16, 36, 18)..cubicTo(34, 19, 32, 18, 32, 17), fill..color = Look.onDark);
    } else {
      c.drawPath(Path()..moveTo(32, 15)..lineTo(23, 9)..lineTo(23, 21)..close()..moveTo(32, 15)..lineTo(41, 9)..lineTo(41, 21)..close(), fill..color = Colors.white);
      c.drawCircle(const Offset(32, 15), 2.6, fill..color = Colors.white);
    }
    final stroke = Paint()..style = PaintingStyle.stroke..strokeWidth = 4..strokeCap = StrokeCap.round..color = Look.onDark;
    c.drawCircle(const Offset(23, 46), 6, stroke);
    c.drawCircle(const Offset(41, 46), 6, stroke);
    c.drawLine(const Offset(27, 41), const Offset(41, 24), stroke);
    c.drawLine(const Offset(37, 41), const Offset(23, 24), stroke);
  }

  @override
  bool shouldRepaint(_LogoPainter old) => old.biz != biz;
}
