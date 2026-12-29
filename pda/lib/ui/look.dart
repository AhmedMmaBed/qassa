import 'package:flutter/material.dart';
import 'package:kuw1_ui/kuw1_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'kit.dart';

/// Light, dark, or as the device is.
final look = ValueNotifier<ThemeMode>(ThemeMode.system);

Future<void> loadLook() async => look.value = ThemeMode.values.asNameMap()[(await SharedPreferences.getInstance()).getString('look')] ?? ThemeMode.system;

Future<void> setLook(ThemeMode v) async {
  look.value = v;
  await (await SharedPreferences.getInstance()).setString('look', v.name);
}

/// Hands the colours in use to the screens, and draws all of them again when they change.
class Kuw1Look extends StatefulWidget {
  const Kuw1Look({super.key, required this.child});
  final Widget child;
  @override
  State<Kuw1Look> createState() => _Kuw1LookState();
}

class _Kuw1LookState extends State<Kuw1Look> {
  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final now = Tones.of(context);
    if (identical(now, tones)) return;
    tones = now;
    void again(Element e) {
      e.markNeedsBuild();
      e.visitChildren(again);
    }
    WidgetsBinding.instance.addPostFrameCallback((_) { if (mounted) context.visitChildElements(again); });
  }

  @override
  Widget build(BuildContext context) => widget.child;
}
