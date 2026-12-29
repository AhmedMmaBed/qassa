// Three ways a barcode reaches the app: a scanner that types like a keyboard, the handheld's own scan engine (a broadcast on
// Android), and the camera. All end up in one stream; the screen on top gets the code.
import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Tells a scanner's burst of keys from a person typing: at least [min] characters, none more than [gap] apart, then Enter.
class KeyWedge {
  KeyWedge({this.gap = const Duration(milliseconds: 80), this.min = 4});
  final Duration gap;
  final int min;
  final StringBuffer _buf = StringBuffer();
  DateTime? _last;

  void char(String c, DateTime at) {
    if (_last != null && at.difference(_last!) > gap) _buf.clear();
    _last = at;
    _buf.write(c);
  }

  String? enter(DateTime at) {
    final code = _last != null && at.difference(_last!) <= gap ? _buf.toString() : '';
    _buf.clear();
    _last = null;
    return code.length >= min ? code : null;
  }
}

/// How a maker's handheld hands over a scan: the broadcast it sends and where the code is in it.
class Engine {
  const Engine(this.id, this.name, this.action, this.extra);
  final String id, name, action, extra;
}

/// From the makers' documentation; each still has to be tried on the device itself. "custom" is for any other.
const engines = [
  Engine('datawedge', 'Zebra (DataWedge)', 'com.qassa.retail.SCAN', 'com.symbol.datawedge.data_string'),
  Engine('honeywell', 'Honeywell', 'com.qassa.retail.SCAN', 'data'),
  Engine('sunmi', 'Sunmi', 'com.sunmi.scanner.ACTION_DATA_CODE_RECEIVED', 'data'),
  Engine('urovo', 'Urovo', 'android.intent.ACTION_DECODE_DATA', 'barcode_string'),
  Engine('newland', 'Newland', 'nlscan.action.SCANNER_RESULT', 'SCAN_BARCODE1'),
  Engine('idata', 'iData', 'android.intent.action.SCANRESULT', 'value'),
];

/// A code as it may enter the app: printable, no line ends, of a sane length.
String? cleanCode(String? raw) {
  final s = (raw ?? '').replaceAll(RegExp(r'[\x00-\x1f\x7f]'), '').trim();
  return s.isEmpty || s.length > 64 ? null : s;
}

class ScanHub {
  ScanHub._();
  static final it = ScanHub._();
  static const _events = EventChannel('qassa/scan'), _calls = MethodChannel('qassa/scan/setup');
  final _out = StreamController<String>.broadcast();
  final _wedge = KeyWedge();
  StreamSubscription<dynamic>? _engine;
  Stream<String> get codes => _out.stream;

  void emit(String? raw) {
    final c = cleanCode(raw);
    if (c == null) return;
    HapticFeedback.selectionClick();
    _out.add(c);
  }

  Future<void> start() async {
    HardwareKeyboard.instance.addHandler(_key);
    await listenToEngine();
  }

  static bool get inFront => WidgetsBinding.instance.lifecycleState != AppLifecycleState.paused && WidgetsBinding.instance.lifecycleState != AppLifecycleState.hidden;
  static bool get _android => !kIsWeb && defaultTargetPlatform == TargetPlatform.android;

  /// The chosen maker's broadcast, or none.
  Future<void> listenToEngine() async {
    await _engine?.cancel();
    _engine = null;
    if (!_android) return;
    final p = await SharedPreferences.getInstance();
    final id = p.getString('engine') ?? '';
    if (id.isEmpty) return;
    final e = engines.where((x) => x.id == id).firstOrNull;
    final action = e?.action ?? p.getString('engine.action') ?? '', extra = e?.extra ?? p.getString('engine.extra') ?? '';
    if (action.isEmpty || extra.isEmpty) return;
    try {
      await _calls.invokeMethod('listen', {'action': action, 'extra': extra});
      _engine = _events.receiveBroadcastStream().listen((v) {
        if (inFront) emit(v as String?); // the maker's service tells every open app; only the one in front takes it
      }, onError: (_) {});
    } catch (_) {/* an app built without the adapter: the other two ways still work */}
  }

  bool _key(KeyEvent e) {
    if (e is! KeyDownEvent) return false;
    // a text field in use takes its own keys and hands the code over itself (see ScanField and QtyField)
    if (FocusManager.instance.primaryFocus?.context?.findAncestorStateOfType<EditableTextState>() != null) return false;
    final now = DateTime.now();
    if (e.logicalKey == LogicalKeyboardKey.enter || e.logicalKey == LogicalKeyboardKey.numpadEnter || e.logicalKey == LogicalKeyboardKey.tab) {
      final code = _wedge.enter(now);
      if (code == null) return false;
      emit(code);
      return true;
    }
    final c = e.character;
    if (c != null && c.length == 1 && c.codeUnitAt(0) >= 32) _wedge.char(c, now);
    return false;
  }
}

/// Gives scans to the screen that is on top, and only to it.
class OnScan extends StatefulWidget {
  const OnScan({super.key, required this.onCode, required this.child});
  final void Function(String code) onCode;
  final Widget child;
  @override
  State<OnScan> createState() => _OnScanState();
}

class _OnScanState extends State<OnScan> {
  StreamSubscription<String>? _sub;
  @override
  void initState() {
    super.initState();
    _sub = ScanHub.it.codes.listen((c) {
      if (mounted && (ModalRoute.of(context)?.isCurrent ?? true) && TickerMode.valuesOf(context).enabled) widget.onCode(c);
    });
  }

  @override
  void dispose() {
    _sub?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.child;
}
