import 'package:flutter/material.dart';

import 'package:url_launcher/url_launcher.dart';
import 'package:kuw1_ui/kuw1_ui.dart' show Falcon, FalconImage, Skeleton;

import 'api.dart';
import 'config.dart';
import 'l10n.dart';
import 'theme.dart';

/// Widgets reproducing the approved customer-app design (reference/salon-pos-demo/assets/css/customer-app.css).

/// `.ph-head`: brand-coloured header with the logo.
class PhHead extends StatelessWidget {
  const PhHead({super.key, required this.biz, required this.title, this.name = '', this.subtitle, this.trailing, this.child, this.onBack});
  final String biz, title, name;   // name: the company's, for its mark
  final String? subtitle;
  final Widget? trailing, child;
  final VoidCallback? onBack;
  @override
  Widget build(BuildContext context) {
    final l = Look.of(context);
    return Container(
      decoration: BoxDecoration(color: l.head, border: l.kuw1 ? Border(bottom: BorderSide(color: l.line)) : null),
      padding: EdgeInsets.fromLTRB(18, MediaQuery.paddingOf(context).top + 14, 18, child == null ? 16 : 22),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Row(children: [
          if (onBack != null) ...[
            Material(color: l.kuw1 ? l.soft : Colors.white.withValues(alpha: .4), borderRadius: BorderRadius.circular(Look.rMd),
                child: InkWell(borderRadius: BorderRadius.circular(Look.rMd), onTap: onBack,
                    child: Padding(padding: const EdgeInsets.all(12), child: Icon(Icons.arrow_back, size: 20, color: l.onHead, semanticLabel: MaterialLocalizations.of(context).backButtonTooltip)))),
            const SizedBox(width: 10),
          ] else ...[CompanyMark(biz: biz, name: name, size: 38), const SizedBox(width: 10)],
          Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(title, style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700, color: l.onHead)),
            if (subtitle != null) Text(subtitle!, style: TextStyle(fontSize: 11, color: l.onHeadSoft)),
          ])),
          ?trailing,
        ]),
        ?child,
      ]),
    );
  }
}

/// Both stores ask for the privacy policy inside the app as well as on the listing.
class PrivacyLink extends StatelessWidget {
  const PrivacyLink({super.key, required this.label});
  final String label;
  @override
  Widget build(BuildContext context) => Center(child: TextButton(
        onPressed: () => launchUrl(Uri.parse(Config.privacyUrl), mode: LaunchMode.externalApplication),
        child: Text(label, style: TextStyle(color: Look.of(context).muted, fontSize: 12, decoration: TextDecoration.underline))));
}

/// `.scard`: tappable row card.
class SCard extends StatelessWidget {
  const SCard({super.key, required this.child, this.onTap, this.selected = false, this.leading});
  final Widget child;
  final Widget? leading;
  final VoidCallback? onTap;
  final bool selected;
  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: Material(
          color: Look.of(context).surface,
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16),
              side: BorderSide(color: selected ? Look.of(context).primary : Look.of(context).line, width: selected ? 2 : 1)),
          child: InkWell(
            borderRadius: BorderRadius.circular(16), onTap: onTap,
            child: Padding(padding: const EdgeInsets.all(10), child: Row(children: [
              if (leading != null) ...[leading!, const SizedBox(width: 12)],
              Expanded(child: child),
            ])),
          ),
        ),
      );
}

/// `.chip` / `.chip.on`
class DChip extends StatelessWidget {
  const DChip({super.key, required this.label, required this.on, this.onTap, this.center = false});
  final String label;
  final bool on, center;
  final VoidCallback? onTap;
  @override
  Widget build(BuildContext context) {
    final l = Look.of(context);
    final text = Text(label, style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: on ? l.onPrimary : l.ink));
    return Material(
        color: on ? l.primary : l.surface,
        shape: StadiumBorder(side: BorderSide(color: on ? l.primary : l.lineStrong)),
        child: InkWell(customBorder: const StadiumBorder(), onTap: onTap,
            child: Padding(padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 7),
                child: center ? Align(widthFactor: 1, heightFactor: 1, child: text) : text)),
      );
  }
}

/// `.steps`: progress bar of the booking flow.
class Steps extends StatelessWidget {
  const Steps({super.key, required this.count, required this.at, required this.biz});
  final int count, at;
  final String biz;
  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: Row(children: [
          for (var i = 0; i < count; i++) ...[
            Expanded(child: Container(height: 4, decoration: BoxDecoration(color: i <= at ? Look.of(context).accent : Look.of(context).line, borderRadius: BorderRadius.circular(99)))),
            if (i < count - 1) const SizedBox(width: 4),
          ],
        ]),
      );
}

class Pill extends StatelessWidget {
  const Pill(this.text, {super.key, this.on = false});
  final String text;
  final bool on;
  @override
  Widget build(BuildContext context) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 1),
        decoration: BoxDecoration(color: on ? Look.of(context).soft : Look.of(context).surface2, borderRadius: BorderRadius.circular(99)),
        child: Text(text, style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: on ? Look.of(context).link : Look.of(context).muted)),
      );
}

class Notice extends StatelessWidget {
  const Notice(this.text, {super.key, this.bad = false});
  final String text;
  final bool bad;
  @override
  Widget build(BuildContext context) => Container(
        margin: const EdgeInsets.symmetric(vertical: 8), padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(color: bad ? Look.of(context).badBg : Look.of(context).warnBg, borderRadius: BorderRadius.circular(Look.rMd)),
        child: Text(text, style: TextStyle(fontSize: 13, color: bad ? Look.of(context).bad : Look.of(context).warn)),
      );
}

const title18 = TextStyle(fontSize: 18, fontWeight: FontWeight.w700);
const small = TextStyle(fontSize: 13);

String kwd(String v, String lang) {
  final parts = v.split('.');
  final i = parts[0].replaceAllMapped(RegExp(r'\B(?=(\d{3})+(?!\d))'), (_) => ',');
  return '$i.${(parts.length > 1 ? parts[1] : '000').padRight(3, '0')} ${lang == 'ar' ? 'د.ك' : 'KWD'}';
}


/// Service photo (rounded) or, without one, the brand-tinted tile with scissors (reference artOr()).
class SvcImage extends StatelessWidget {
  const SvcImage({super.key, required this.url, required this.biz, this.size = 64, this.radius = 16});
  final String url, biz;
  final double size, radius;
  @override
  Widget build(BuildContext context) {
    final b = Look.of(context);
    final fallback = Container(width: size, height: size, alignment: Alignment.center,
        decoration: BoxDecoration(color: b.soft, borderRadius: BorderRadius.circular(radius)),
        child: Icon(biz == 'retail' ? Icons.shopping_bag_outlined : Icons.content_cut, color: b.link, size: size * .42));
    if (url.isEmpty) return fallback;
    return ClipRRect(borderRadius: BorderRadius.circular(radius),
        child: Image.network(url, width: size, height: size, fit: BoxFit.cover, errorBuilder: (_, _, _) => fallback));
  }
}

/// Loading, then the content, or what went wrong with a way to try again. The page fills itself again when [again] changes or it is pulled down.
class Loads<T> extends StatefulWidget {
  const Loads({super.key, required this.lang, required this.load, required this.builder, this.again = 0});
  final String lang;
  final Future<T> Function() load;
  final List<Widget> Function(BuildContext, T, VoidCallback reload) builder;
  final int again;
  @override
  State<Loads<T>> createState() => _LoadsState<T>();
}

class _LoadsState<T> extends State<Loads<T>> {
  T? data;
  String? error;
  int turn = 0;

  @override
  void initState() {
    super.initState();
    load();
  }

  @override
  void didUpdateWidget(Loads<T> old) {
    super.didUpdateWidget(old);
    if (old.again != widget.again) load();
  }

  Future<void> load() async {
    final mine = ++turn;
    try {
      final r = await widget.load();
      if (mounted && mine == turn) setState(() { data = r; error = null; });
    } on ApiError catch (e) {
      if (mounted && mine == turn) setState(() => error = errKey(e.code));
    }
  }

  @override
  Widget build(BuildContext context) {
    final d = data;
    if (d == null && error == null) return const Skeleton();
    return RefreshIndicator(onRefresh: load, child: ListView(physics: const AlwaysScrollableScrollPhysics(), padding: const EdgeInsets.all(14), children: [
      if (error != null) ...[Notice(tr(widget.lang, error!), bad: true), Center(child: OutlinedButton(onPressed: load, child: Text(tr(widget.lang, 'retry')))), const SizedBox(height: 8)],
      if (d != null) ...widget.builder(context, d, load),
    ]));
  }
}

/// Nothing here yet. The falcon only in KUW1's own app.
class Empty extends StatelessWidget {
  const Empty(this.text, {super.key, this.falcon = Falcon.support});
  final String text;
  final Falcon falcon;
  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.all(28), child: Column(children: [
        if (Look.of(context).kuw1) Padding(padding: const EdgeInsets.only(bottom: 14), child: FalconImage(falcon, height: 120)),
        Text(text, textAlign: TextAlign.center, style: TextStyle(color: Look.of(context).muted, height: 1.6)),
      ]));
}

class Head extends StatelessWidget {
  const Head(this.text, {super.key});
  final String text;
  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.fromLTRB(0, 16, 0, 8), child: Semantics(header: true, child: Text(text, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16))));
}

/// A round icon in the brand's tint.
class Dot extends StatelessWidget {
  const Dot(this.icon, {super.key});
  final IconData icon;
  @override
  Widget build(BuildContext context) => CircleAvatar(radius: 18, backgroundColor: Look.of(context).soft, child: Icon(icon, color: Look.of(context).link, size: 20));
}

/// The name in the language of the screen; the Arabic one when the other is empty.
String nameIn(String lang, Map<String, dynamic> j, [String key = 'name']) {
  final en = (j['${key}_en'] as String?) ?? '';
  return lang == 'en' && en.isNotEmpty ? en : (j['${key}_ar'] as String?) ?? '';
}

/// 2026-10-27 or an ISO time → 27/10/2026, read left to right in both languages.
String dayOf(String iso) {
  final p = iso.substring(0, 10).split('-');
  return '\u2066${int.parse(p[2])}/${int.parse(p[1])}/${p[0]}\u2069';
}
