// Management tab (experimental): the full web back-office (reports, accounting, staff, inventory, settings...) inside
// the till app, opened as the person signed in on the tablet. The web app shows each person only what their role allows,
// and the server checks every request, so this tab adds no new access: it only saves the manager a trip to a computer.
import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';
import 'package:webview_flutter/webview_flutter.dart';

import '../l10n.dart';
import '../state.dart';

/// Who gets the tab: roles that use the back-office (owner, managers, accountant, inventory, auditor). Cashiers and
/// service providers do not; the server still enforces each page's own permission.
bool canUseBackOffice(AppState a) => a.can('org.view') || a.can('accounting.view') || a.can('audit.view');

class BackOfficeScreen extends StatefulWidget {
  const BackOfficeScreen({super.key, required this.app});
  final AppState app;

  @override
  State<BackOfficeScreen> createState() => _BackOfficeScreenState();
}

class _BackOfficeScreenState extends State<BackOfficeScreen> {
  WebViewController? _c;
  int _progress = 0;
  String? _error;

  Uri get _origin => Uri.parse(widget.app.api.origin);

  @override
  void initState() {
    super.initState();
    _open();
  }

  Future<void> _open() async {
    final origin = _origin;
    final cm = WebViewCookieManager();
    // Start from a clean jar so the page never shows a previous person's session, then hand over this session.
    await cm.clearCookies();
    for (final e in widget.app.api.cookies.entries) {
      await cm.setCookie(WebViewCookie(name: e.key, value: e.value, domain: origin.host, path: '/'));
    }
    final c = WebViewController()
      ..setJavaScriptMode(JavaScriptMode.unrestricted)
      ..setNavigationDelegate(NavigationDelegate(
        onProgress: (p) { if (mounted) setState(() => _progress = p); },
        onWebResourceError: (e) {
          if (e.isForMainFrame == true && mounted) setState(() => _error = e.description);
        },
        // Stay on this salon's site; anything else (WhatsApp, maps, payment pages) opens outside the app.
        onNavigationRequest: (r) {
          final u = Uri.tryParse(r.url);
          if (u != null && u.host == origin.host) return NavigationDecision.navigate;
          if (u != null && (u.scheme == 'https' || u.scheme == 'http' || u.scheme == 'tel' || u.scheme == 'mailto')) {
            launchUrl(u, mode: LaunchMode.externalApplication);
          }
          return NavigationDecision.prevent;
        },
      ))
      ..loadRequest(origin.replace(path: '/dashboard'));
    if (mounted) setState(() { _c = c; _error = null; });
  }

  @override
  Widget build(BuildContext context) {
    final c = _c;
    return Column(children: [
      Material(
        color: Colors.white,
        child: Row(children: [
          IconButton(tooltip: tr('back'), icon: Icon(isAr ? Icons.arrow_forward : Icons.arrow_back),
              onPressed: c == null ? null : () async { if (await c.canGoBack()) await c.goBack(); }),
          IconButton(tooltip: tr('refresh'), icon: const Icon(Icons.refresh), onPressed: c == null ? null : () { setState(() => _error = null); c.reload(); }),
          IconButton(tooltip: tr('home'), icon: const Icon(Icons.home_outlined), onPressed: _open),
          const Spacer(),
          if (_progress > 0 && _progress < 100)
            const Padding(padding: EdgeInsets.all(12), child: SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))),
        ]),
      ),
      const Divider(height: 1),
      Expanded(
        child: _error != null
            ? Center(child: Column(mainAxisSize: MainAxisSize.min, children: [
                const Icon(Icons.cloud_off, size: 48, color: Colors.black38),
                const SizedBox(height: 8),
                Text(tr('backOfficeOffline'), textAlign: TextAlign.center),
                const SizedBox(height: 12),
                FilledButton(onPressed: _open, child: Text(tr('refresh'))),
              ]))
            : c == null
                ? const Center(child: CircularProgressIndicator())
                : WebViewWidget(controller: c),
      ),
    ]);
  }
}
