import 'dart:async';

import 'package:flutter/material.dart';

import 'colors.dart';
import 'logo.dart';

/// Calm motion. All of it stops when the person asked their device for less movement.
abstract final class Motion {
  static const page = Duration(milliseconds: 180), start = Duration(milliseconds: 850);
  static bool still(BuildContext c) => MediaQuery.maybeDisableAnimationsOf(c) ?? false;
}

/// A page comes in with a short slide from the side reading starts towards, and a fade.
class CalmPages extends PageTransitionsBuilder {
  const CalmPages();
  @override
  Duration get transitionDuration => Motion.page;
  @override
  Duration get reverseTransitionDuration => Motion.page;
  @override
  Widget buildTransitions<T>(PageRoute<T> route, BuildContext context, Animation<double> animation, Animation<double> secondaryAnimation, Widget child) {
    if (Motion.still(context)) return child;
    final a = CurvedAnimation(parent: animation, curve: Curves.easeOutCubic);
    return FadeTransition(
        opacity: a,
        child: SlideTransition(textDirection: Directionality.of(context), position: Tween(begin: const Offset(.06, 0), end: Offset.zero).animate(a), child: child));
  }
}

/// The logo and the falcon over the first screen for less than a second. The app underneath starts at once and never waits for it;
/// a touch ends it, and it does not run when movement is turned off.
class StartOverlay extends StatefulWidget {
  const StartOverlay({super.key, required this.child, this.falcon, this.ground = Brand.blue, this.mark = Colors.white});
  final Widget child;
  final Color ground, mark; // the same as the app's icon and its still start picture
  final Falcon? falcon; // null in an app under a customer's own brand
  @override
  State<StartOverlay> createState() => _StartOverlayState();
}

class _StartOverlayState extends State<StartOverlay> with SingleTickerProviderStateMixin {
  late final AnimationController c = AnimationController(vsync: this, duration: Motion.start)..addStatusListener((s) { if (s == AnimationStatus.completed) _end(); });
  bool over = false, asked = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (asked) return;
    asked = true;
    if (Motion.still(context)) {
      over = true;
    } else {
      unawaited(c.forward().orCancel.catchError((_) {}));
    }
  }

  void _end() {
    if (mounted && !over) setState(() => over = true);
  }

  @override
  void dispose() {
    c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Stack(textDirection: TextDirection.ltr, fit: StackFit.expand, children: [
        widget.child,
        if (!over)
          ExcludeSemantics(
              child: GestureDetector(
                  key: const Key('kuw1-start'),
                  behavior: HitTestBehavior.opaque,
                  onTap: _end,
                  child: AnimatedBuilder(
                      animation: c,
                      builder: (_, _) {
                        final v = c.value, bird = Curves.easeOutCubic.transform(((v - .35) / .4).clamp(0, 1).toDouble());
                        return Opacity(
                            opacity: 1 - ((v - .85) / .15).clamp(0, 1).toDouble(),
                            child: ColoredBox(
                                color: widget.ground,
                                child: Center(
                                    child: Column(mainAxisSize: MainAxisSize.min, children: [
                                  Mark(size: 92, color: widget.mark, progress: Curves.easeOut.transform((v / .45).clamp(0, 1).toDouble())),
                                  if (widget.falcon != null) Opacity(opacity: bird, child: Transform.translate(offset: Offset(0, 24 * (1 - bird)), child: Padding(padding: const EdgeInsets.only(top: 20), child: FalconImage(widget.falcon!, height: 150)))),
                                ]))));
                      }))),
      ]);
}
