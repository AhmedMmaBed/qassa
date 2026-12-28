import 'package:flutter/cupertino.dart' show CupertinoPageTransitionsBuilder;
import 'package:flutter/material.dart';

import 'colors.dart';
import 'motion.dart';

/// Manrope for Latin letters and numbers; Arabic letters are not in it and come from Noto Sans Arabic.
const kFont = 'packages/kuw1_ui/Manrope';
const kFontArabic = ['packages/kuw1_ui/NotoSansArabic'];

ThemeData kuw1Theme(Brightness b) {
  final t = b == Brightness.dark ? Tones.dark : Tones.light;
  final scheme = ColorScheme.fromSeed(seedColor: Brand.blue, brightness: b).copyWith(
      primary: b == Brightness.dark ? Brand.sky : Brand.blue, onPrimary: b == Brightness.dark ? Brand.night : Colors.white,
      secondaryContainer: Color.alphaBlend(t.accent.withValues(alpha: .16), t.card), onSecondaryContainer: t.text,
      surface: t.card, onSurface: t.text, onSurfaceVariant: t.muted, outline: t.muted, outlineVariant: t.line, error: t.bad);
  TextStyle s(double size, FontWeight w, [Color? c]) => TextStyle(fontFamily: kFont, fontFamilyFallback: kFontArabic, fontSize: size, fontWeight: w, color: c);
  final shape = RoundedRectangleBorder(borderRadius: BorderRadius.circular(14));
  return ThemeData(
    useMaterial3: true, brightness: b, colorScheme: scheme, fontFamily: kFont, fontFamilyFallback: kFontArabic,
    scaffoldBackgroundColor: t.page, dividerColor: t.line,
    pageTransitionsTheme: const PageTransitionsTheme(builders: {TargetPlatform.android: CalmPages(), TargetPlatform.iOS: CupertinoPageTransitionsBuilder(), TargetPlatform.linux: CalmPages(), TargetPlatform.macOS: CalmPages(), TargetPlatform.windows: CalmPages()}),
    appBarTheme: AppBarTheme(backgroundColor: Brand.night, foregroundColor: Colors.white, elevation: 0, titleTextStyle: s(18, FontWeight.w700, Colors.white)),
    cardTheme: CardThemeData(color: t.card, elevation: 0, margin: const EdgeInsets.symmetric(vertical: 5), shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14), side: BorderSide(color: t.line))),
    inputDecorationTheme: InputDecorationTheme(border: OutlineInputBorder(borderRadius: BorderRadius.circular(12)), enabledBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(12), borderSide: BorderSide(color: t.muted)), isDense: true, filled: true, fillColor: t.card),
    filledButtonTheme: FilledButtonThemeData(style: FilledButton.styleFrom(minimumSize: const Size(64, 50), shape: shape, textStyle: s(15, FontWeight.w700))),
    outlinedButtonTheme: OutlinedButtonThemeData(style: OutlinedButton.styleFrom(minimumSize: const Size(64, 48), shape: shape, textStyle: s(14, FontWeight.w600))),
    navigationBarTheme: NavigationBarThemeData(backgroundColor: t.card, surfaceTintColor: Colors.transparent, indicatorColor: scheme.primary.withValues(alpha: .16)),
    bottomSheetTheme: BottomSheetThemeData(backgroundColor: t.card, surfaceTintColor: Colors.transparent, showDragHandle: true),
    dialogTheme: DialogThemeData(backgroundColor: t.card, surfaceTintColor: Colors.transparent),
  );
}
