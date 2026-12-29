import 'package:flutter/material.dart';

import 'colors.dart';
import 'logo.dart';
import 'motion.dart';

/// Grey shapes where the content will be, for a list that is on its way.
class Skeleton extends StatefulWidget {
  const Skeleton({super.key, this.rows = 5, this.hero = false});
  final int rows;
  final bool hero;
  @override
  State<Skeleton> createState() => _SkeletonState();
}

class _SkeletonState extends State<Skeleton> with SingleTickerProviderStateMixin {
  late final AnimationController c = AnimationController(vsync: this, duration: const Duration(milliseconds: 1100), lowerBound: .45);

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    Motion.still(context) ? c.value = .7 : c.repeat(reverse: true);
  }

  @override
  void dispose() {
    c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final line = Tones.of(context).line;
    Widget box(double h) => Container(height: h, margin: const EdgeInsets.symmetric(vertical: 5), decoration: BoxDecoration(color: line, borderRadius: BorderRadius.circular(14)));
    return FadeTransition(opacity: c, child: ListView(physics: const NeverScrollableScrollPhysics(), shrinkWrap: true, padding: const EdgeInsets.all(12), children: [if (widget.hero) box(170), for (var i = 0; i < widget.rows; i++) box(64)]));
  }
}

/// Nothing to show, or something that went wrong: the falcon, one sentence, and what can be done.
class Notice extends StatelessWidget {
  const Notice({super.key, required this.text, this.falcon, this.action});
  final String text;
  final Falcon? falcon;
  final Widget? action;
  @override
  Widget build(BuildContext context) => Center(
      child: Padding(
          padding: const EdgeInsets.all(28),
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            if (falcon != null) Padding(padding: const EdgeInsets.only(bottom: 14), child: FalconImage(falcon!, height: 132)),
            Text(text, textAlign: TextAlign.center, style: TextStyle(color: Tones.of(context).muted, height: 1.6)),
            if (action != null) Padding(padding: const EdgeInsets.only(top: 14), child: action),
          ])));
}

/// A coloured strip under the app bar: training, no connection, work waiting.
class Strip extends StatelessWidget {
  const Strip(this.text, {super.key, this.color = Fill.info, this.onTap});
  final String text;
  final Color color;
  final VoidCallback? onTap;
  @override
  Widget build(BuildContext context) => Material(
      color: color,
      child: InkWell(
          onTap: onTap,
          child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
              child: Row(children: [
                Expanded(child: Text(text, style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700, fontSize: 13))),
                if (onTap != null) const Icon(Icons.chevron_right, color: Colors.white, size: 18),
              ]))));
}
