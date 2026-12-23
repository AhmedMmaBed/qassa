// The small set of parts every screen is made of. Targets are large: many are used with gloves, one-handed.
import 'package:flutter/material.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import '../core/api.dart';
import '../core/catalog.dart';
import '../core/l10n.dart';
import '../core/outbox.dart';
import '../core/qty.dart';
import '../core/scan.dart';
import '../core/app.dart';

const green = Color(0xFF067C44), ink = Color(0xFF081510), paper = Color(0xFFF4F7F5), amber = Color(0xFF9A5B00), red = Color(0xFFB3261E), muted = Color(0xFF55625C);

ThemeData theme() => ThemeData(
      colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xFF0CD273), primary: green, error: red),
      fontFamily: 'Alexandria',
      useMaterial3: true,
      scaffoldBackgroundColor: paper,
      appBarTheme: const AppBarTheme(backgroundColor: ink, foregroundColor: Colors.white, titleTextStyle: TextStyle(fontFamily: 'Alexandria', fontSize: 18, fontWeight: FontWeight.w700, color: Colors.white)),
      cardTheme: CardThemeData(color: Colors.white, elevation: 0, margin: const EdgeInsets.symmetric(vertical: 5), shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12), side: const BorderSide(color: Color(0xFFDDE5E0)))),
      inputDecorationTheme: const InputDecorationTheme(border: OutlineInputBorder(), isDense: true, filled: true, fillColor: Colors.white),
      filledButtonTheme: FilledButtonThemeData(style: FilledButton.styleFrom(minimumSize: const Size(64, 50), textStyle: const TextStyle(fontFamily: 'Alexandria', fontWeight: FontWeight.w700, fontSize: 15))),
      outlinedButtonTheme: OutlinedButtonThemeData(style: OutlinedButton.styleFrom(minimumSize: const Size(64, 48), textStyle: const TextStyle(fontFamily: 'Alexandria', fontWeight: FontWeight.w600))),
    );

void toast(BuildContext c, String text, {bool bad = false}) => ScaffoldMessenger.of(c)
  ..clearSnackBars()
  ..showSnackBar(SnackBar(content: Text(text), backgroundColor: bad ? red : ink, behavior: SnackBarBehavior.floating, duration: Duration(seconds: bad ? 5 : 3)));

/// What happened to a movement: booked with its number, or kept until there is a connection.
void told(BuildContext c, Sent s) {
  final n = s.answer is Map ? s.answer['number'] : null;
  toast(c, s.queued ? tr('savedLater') : n == null ? tr('saved') : tr('savedN', {'n': n}));
}

Future<bool> ask(BuildContext c, String text, {String? yes, bool danger = false}) async =>
    await showDialog<bool>(
        context: c,
        builder: (d) => AlertDialog(content: Text(text), actions: [
              TextButton(onPressed: () => Navigator.pop(d, false), child: Text(tr('cancel'))),
              FilledButton(style: danger ? FilledButton.styleFrom(backgroundColor: red) : null, onPressed: () => Navigator.pop(d, true), child: Text(yes ?? tr('confirm'))),
            ])) ??
    false;

/// A short text from the person; null when they changed their mind.
Future<String?> askText(BuildContext c, String title, {String? yes, bool must = true, String? label}) {
  final t = TextEditingController();
  return showDialog<String>(
      context: c,
      builder: (d) => StatefulBuilder(
          builder: (d, set) => AlertDialog(
                title: Text(title, style: const TextStyle(fontSize: 17)),
                content: TextField(controller: t, autofocus: true, maxLength: 200, decoration: InputDecoration(labelText: label ?? tr(must ? 'reason' : 'note')), onChanged: (_) => set(() {})),
                actions: [
                  TextButton(onPressed: () => Navigator.pop(d), child: Text(tr('cancel'))),
                  FilledButton(onPressed: must && t.text.trim().isEmpty ? null : () => Navigator.pop(d, t.text.trim()), child: Text(yes ?? tr('confirm'))),
                ],
              )));
}

Future<T?> go<T>(BuildContext c, Widget screen) => Navigator.of(c).push<T>(MaterialPageRoute(builder: (_) => screen));

class Pill extends StatelessWidget {
  const Pill(this.text, {super.key, this.color = muted});
  final String text;
  final Color color;
  @override
  Widget build(BuildContext context) => Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(color: color.withValues(alpha: .12), borderRadius: BorderRadius.circular(20)),
      child: Text(text, style: TextStyle(color: color, fontSize: 12, fontWeight: FontWeight.w700)));
}

class Empty extends StatelessWidget {
  const Empty([this.text]) : super(key: null);
  final String? text;
  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.all(32), child: Center(child: Text(text ?? tr('empty'), textAlign: TextAlign.center, style: const TextStyle(color: muted))));
}

class Title2 extends StatelessWidget {
  const Title2(this.text, {super.key});
  final String text;
  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.only(top: 18, bottom: 6), child: Text(text, style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15)));
}

/// Codes, numbers and dates read left to right in Arabic too.
class Ltr extends StatelessWidget {
  const Ltr(this.text, {super.key, this.style});
  final String text;
  final TextStyle? style;
  @override
  Widget build(BuildContext context) => Text('\u2066$text\u2069', style: style);
}

/// A list the server gives a page at a time, with pull to refresh, a retry on failure, and the next page when asked.
class Paged extends StatefulWidget {
  const Paged({super.key, required this.load, required this.row, this.empty, this.header});
  final Future<J> Function(int page) load;
  final Widget Function(BuildContext, J row, VoidCallback reload) row;
  final String? empty;
  final Widget? header;
  @override
  State<Paged> createState() => _PagedState();
}

class _PagedState extends State<Paged> {
  List<J>? rows;
  int page = 1, count = 0, _turn = 0;
  Object? error;
  @override
  void initState() {
    super.initState();
    _get(1);
  }

  Future<void> _get(int n) async {
    final turn = ++_turn;
    try {
      final r = await widget.load(n);
      if (!mounted || turn != _turn) return;
      setState(() {
        rows = [if (n > 1) ...?rows, ...asList(r['results'])];
        count = r['count'] as int? ?? rows!.length;
        page = n;
        error = null;
      });
    } catch (e) {
      if (mounted && turn == _turn) setState(() => error = e);
    }
  }

  @override
  Widget build(BuildContext context) => RefreshIndicator(
      onRefresh: () => _get(1),
      child: ListView(padding: const EdgeInsets.all(12), physics: const AlwaysScrollableScrollPhysics(), children: [
        ?widget.header,
        if (error != null) Oops(error!, () => _get(1)),
        if (rows == null && error == null) const Padding(padding: EdgeInsets.all(40), child: Center(child: CircularProgressIndicator())),
        if (rows != null && rows!.isEmpty) Empty(widget.empty),
        for (final r in rows ?? const <J>[]) widget.row(context, r, () => _get(1)),
        if (rows != null && rows!.length < count) Padding(padding: const EdgeInsets.all(8), child: OutlinedButton(onPressed: () => _get(page + 1), child: Text(tr('more')))),
      ]));
}

class Oops extends StatelessWidget {
  const Oops(this.error, this.retry, {super.key});
  final Object error;
  final VoidCallback? retry;
  @override
  Widget build(BuildContext context) => Card(
      child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(children: [
            Text(errText(error), textAlign: TextAlign.center, style: const TextStyle(color: red)),
            if (retry != null) TextButton(onPressed: retry, child: Text(tr('retry'))),
          ])));
}

/// One thing from the server, shown when it is there.
class Loaded<T> extends StatefulWidget {
  const Loaded({super.key, required this.load, required this.builder});
  final Future<T> Function() load;
  final Widget Function(BuildContext, T value, Future<void> Function() reload) builder;
  @override
  State<Loaded<T>> createState() => _LoadedState<T>();
}

class _LoadedState<T> extends State<Loaded<T>> {
  T? value;
  Object? error;
  @override
  void initState() {
    super.initState();
    _get();
  }

  Future<void> _get() async {
    try {
      final v = await widget.load();
      if (mounted) setState(() { value = v; error = null; });
    } catch (e) {
      if (mounted) setState(() => error = e);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (value != null) return widget.builder(context, value as T, _get);
    if (error != null) return ListView(padding: const EdgeInsets.all(12), children: [Oops(error!, () { setState(() => error = null); _get(); })]);
    return const Center(child: CircularProgressIndicator());
  }
}

/// A button that cannot be pressed twice while it works, and says what went wrong.
class Act extends StatefulWidget {
  const Act({super.key, required this.label, required this.run, this.icon, this.enabled = true, this.outlined = false, this.danger = false});
  final String label;
  final IconData? icon;
  final Future<void> Function() run;
  final bool enabled, outlined, danger;
  @override
  State<Act> createState() => _ActState();
}

class _ActState extends State<Act> {
  bool busy = false;
  Future<void> _go() async {
    setState(() => busy = true);
    try {
      await widget.run();
    } catch (e) {
      if (mounted) toast(context, errText(e), bad: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final go = busy || !widget.enabled ? null : _go;
    final child = Row(mainAxisSize: MainAxisSize.min, mainAxisAlignment: MainAxisAlignment.center, children: [
      if (busy) const Padding(padding: EdgeInsetsDirectional.only(end: 8), child: SizedBox.square(dimension: 18, child: CircularProgressIndicator(strokeWidth: 2))) else if (widget.icon != null) Padding(padding: const EdgeInsetsDirectional.only(end: 8), child: Icon(widget.icon, size: 20)),
      Flexible(child: Text(widget.label, textAlign: TextAlign.center)),
    ]);
    if (widget.outlined) return OutlinedButton(style: widget.danger ? OutlinedButton.styleFrom(foregroundColor: red) : null, onPressed: go, child: child);
    return FilledButton(style: widget.danger ? FilledButton.styleFrom(backgroundColor: red) : null, onPressed: go, child: child);
  }
}

/// Type or scan. Enter hands over what was typed; [onText] is for searching while typing.
class ScanField extends StatefulWidget {
  const ScanField({super.key, required this.onCode, this.onText, this.hint});
  final void Function(String code) onCode;
  final void Function(String text)? onText;
  final String? hint;
  @override
  State<ScanField> createState() => _ScanFieldState();
}

class _ScanFieldState extends State<ScanField> {
  final t = TextEditingController(), f = FocusNode();
  void _take(String v) {
    final c = cleanCode(latin(v));
    t.clear();
    widget.onText?.call('');
    if (c != null) widget.onCode(c);
  }

  @override
  void dispose() {
    t.dispose();
    f.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => TextField(
        controller: t, focusNode: f, textInputAction: TextInputAction.search,
        decoration: InputDecoration(
            hintText: widget.hint ?? tr('scanOrSearch'), prefixIcon: const Icon(Icons.search),
            suffixIcon: IconButton(icon: const Icon(Icons.photo_camera_outlined), tooltip: tr('camera'), onPressed: () async {
              final c = await go<String>(context, const CameraScreen());
              if (c != null) ScanHub.it.emit(c);
            })),
        onChanged: widget.onText, onSubmitted: (v) { _take(v); f.requestFocus(); });
}

/// A quantity. A scanner that types its code into this field by accident is noticed: the code goes where scans go.
class QtyField extends StatefulWidget {
  const QtyField({super.key, required this.value, required this.onChanged, this.width = 96, this.label});
  final int value;
  final void Function(int) onChanged;
  final double width;
  final String? label;
  @override
  State<QtyField> createState() => _QtyFieldState();
}

class _QtyFieldState extends State<QtyField> {
  late final t = TextEditingController(text: qtyText(widget.value));
  final f = FocusNode();
  @override
  void initState() {
    super.initState();
    f.addListener(() {
      if (f.hasFocus) t.selection = TextSelection(baseOffset: 0, extentOffset: t.text.length);
      if (!f.hasFocus) t.text = qtyText(widget.value);
    });
  }

  @override
  void didUpdateWidget(QtyField old) {
    super.didUpdateWidget(old);
    if (milli(t.text) != widget.value) t.text = qtyText(widget.value);
  }

  @override
  void dispose() {
    t.dispose();
    f.dispose();
    super.dispose();
  }

  static bool looksScanned(String v) => v.trim().length >= 7;

  @override
  Widget build(BuildContext context) => SizedBox(
      width: widget.width,
      child: TextField(
        controller: t, focusNode: f, textAlign: TextAlign.center, textDirection: TextDirection.ltr,
        keyboardType: const TextInputType.numberWithOptions(decimal: true), decoration: InputDecoration(labelText: widget.label),
        style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w700),
        onChanged: (v) {
          final n = milli(v);
          if (n != null && n >= 0 && !looksScanned(v)) widget.onChanged(n);
        },
        onSubmitted: (v) {
          if (looksScanned(v)) {
            t.text = qtyText(widget.value);
            f.unfocus();
            ScanHub.it.emit(v);
          }
        },
      ));
}

class CameraScreen extends StatefulWidget {
  const CameraScreen({super.key});
  @override
  State<CameraScreen> createState() => _CameraScreenState();
}

class _CameraScreenState extends State<CameraScreen> {
  final cam = MobileScannerController(detectionSpeed: DetectionSpeed.noDuplicates);
  bool done = false;
  @override
  void dispose() {
    cam.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(tr('camera')), actions: [IconButton(icon: const Icon(Icons.flashlight_on), tooltip: tr('torch'), onPressed: cam.toggleTorch)]),
      body: MobileScanner(
          controller: cam,
          errorBuilder: (_, _) => Center(child: Padding(padding: const EdgeInsets.all(24), child: Text(tr('cameraFailed'), textAlign: TextAlign.center))),
          onDetect: (c) {
            final code = c.barcodes.map((b) => cleanCode(b.rawValue)).nonNulls.firstOrNull;
            if (code == null || done) return;
            done = true;
            Navigator.pop(context, code);
          }));
}

/// Finds a product by scan or by name; answers from the device when there is no signal.
class ProductFinder extends StatefulWidget {
  const ProductFinder({super.key, required this.app, required this.onHit, this.onUnknown, this.hint});
  final App app;
  final void Function(Hit) onHit;

  /// A code no product has: may be the serial number of a piece. True when it was used.
  final bool Function(String code)? onUnknown;
  final String? hint;
  @override
  State<ProductFinder> createState() => _ProductFinderState();
}

class _ProductFinderState extends State<ProductFinder> {
  List<J> found = [];
  Future<void> _line = Future.value(); // scans are looked up one after the other, in the order they were made

  Future<void> _code(String code) {
    return _line = _line.then((_) async {
      if (!mounted) return;
      if (widget.onUnknown != null && widget.app.catalog.find(code) == null && widget.onUnknown!(code)) return;
      try {
        final hit = await widget.app.catalog.scan(code, widget.app.branchId);
        if (mounted) widget.onHit(hit);
      } on ApiError catch (e) {
        if (!mounted) return;
        final rows = widget.app.catalog.search(code);
        if (rows.length == 1) return widget.onHit(Hit(rows.first));
        toast(context, e.code == 'barcode_unknown' ? tr('notFound', {'c': code}) : errText(e), bad: true);
      } catch (e, at) {
        // an answer of an unexpected shape must not stop the scans after it
        FlutterError.reportError(FlutterErrorDetails(exception: e, stack: at));
        if (mounted) toast(context, errText('unknown'), bad: true);
      }
    });
  }

  @override
  Widget build(BuildContext context) => OnScan(
      onCode: _code,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        ScanField(hint: widget.hint, onCode: _code, onText: (v) => setState(() => found = v.trim().length < 2 ? [] : widget.app.catalog.search(v, max: 12))),
        if (found.isNotEmpty)
          Card(
              child: Column(children: [
            for (final p in found)
              ListTile(dense: true, title: Text(nameOf(p)), subtitle: Ltr('${p['sku']}'), trailing: Text('${p['stock'] ?? ''}'), onTap: () {
                setState(() => found = []);
                FocusScope.of(context).unfocus();
                widget.onHit(Hit(p));
              })
          ])),
      ]));
}
