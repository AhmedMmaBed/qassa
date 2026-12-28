import 'dart:math' as math;

import 'package:flutter/material.dart';

import 'colors.dart';

/// The crossed bars, drawn from the owner's shapes (frontend/site/logo.ts). [progress] draws them in, one after the other.
class Mark extends StatelessWidget {
  const Mark({super.key, this.size = 72, this.color = Brand.blue, this.progress = 1});
  final double size, progress;
  final Color color;
  @override
  Widget build(BuildContext context) => Semantics(label: 'KUW1', image: true, child: CustomPaint(size: Size.square(size), painter: MarkPainter(color, progress)));
}

class MarkPainter extends CustomPainter {
  const MarkPainter(this.color, [this.progress = 1]);
  final Color color;
  final double progress;

  @override
  void paint(Canvas canvas, Size size) {
    // the two bars fill 109 × 100 units; the drawing is centred on 54.5, 50.5
    canvas.save();
    canvas.translate(size.width / 2, size.height / 2);
    canvas.scale(size.shortestSide / 104);
    canvas.translate(-54.5, -50.5);
    canvas.translate(54.5, 50);
    canvas.rotate(-42 * math.pi / 180);
    canvas.translate(-54.5, -50);
    void bar(double x, double y, double w, double h, double alpha, double p) {
      if (p <= 0) return;
      final grown = w > h ? Rect.fromLTWH(x, y, math.max(h, w * p), h) : Rect.fromLTWH(x, y, w, math.max(w, h * p));
      canvas.drawRRect(RRect.fromRectAndRadius(grown, const Radius.circular(16.5)), Paint()..color = color.withValues(alpha: alpha));
    }
    bar(8, 34, 90, 33, 1, (progress * 2).clamp(0, 1).toDouble());
    bar(29, 10, 33, 81, .6, (progress * 2 - 1).clamp(0, 1).toDouble());
    canvas.restore();
  }

  @override
  bool shouldRepaint(MarkPainter old) => old.color != color || old.progress != progress;
}

/// The owner's falcon, one pose per occasion. Never in an app that carries a customer's own brand.
enum Falcon { success, reports, stock, warning, support }

class FalconImage extends StatelessWidget {
  const FalconImage(this.pose, {super.key, this.height = 160});
  final Falcon pose;
  final double height;
  @override
  Widget build(BuildContext context) => ExcludeSemantics(
      child: Image.asset('assets/falcon/${pose.name}.webp', package: 'kuw1_ui', height: height, cacheHeight: (height * MediaQuery.devicePixelRatioOf(context)).round().clamp(1, 480), filterQuality: FilterQuality.medium, errorBuilder: (_, _, _) => SizedBox(height: height)));
}
