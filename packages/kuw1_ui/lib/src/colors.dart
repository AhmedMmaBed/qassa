import 'package:flutter/material.dart';

/// The brand's own colours (docs/KUW1_BRAND_GUIDELINES.md). They are the same in light and dark.
abstract final class Brand {
  static const night = Color(0xFF071426), panel = Color(0xFF0F2745), blue = Color(0xFF1364E8), blueDeep = Color(0xFF0F50BC), sky = Color(0xFF6BA6FF);
}

/// The colours of a screen, for light and for dark. Every text colour reaches 4.5:1 on [page] and on [card] (see the test).
class Tones {
  const Tones({required this.page, required this.card, required this.line, required this.text, required this.muted, required this.accent, required this.good, required this.warn, required this.bad});
  final Color page, card, line, text, muted, accent, good, warn, bad;

  static const light = Tones(
      page: Color(0xFFF3F7FC), card: Color(0xFFFFFFFF), line: Color(0xFFDDE7F3), text: Color(0xFF0C2040), muted: Color(0xFF51657E),
      accent: Color(0xFF1157CF), good: Color(0xFF14713A), warn: Color(0xFF8A5200), bad: Color(0xFFC02626));
  static const dark = Tones(
      page: Color(0xFF071426), card: Color(0xFF0F2745), line: Color(0xFF23405F), text: Color(0xFFEAF2FC), muted: Color(0xFFA9BCD3),
      accent: Color(0xFF6BA6FF), good: Color(0xFF4ADE80), warn: Color(0xFFFBBF24), bad: Color(0xFFFF8A8A));

  static Tones of(BuildContext context) => Theme.of(context).brightness == Brightness.dark ? dark : light;
}

/// Strips and messages with white text on them, the same in light and dark.
abstract final class Fill {
  static const info = Brand.blueDeep, warn = Color(0xFF8A5200), bad = Color(0xFFB3261E), plain = Brand.panel;
}
