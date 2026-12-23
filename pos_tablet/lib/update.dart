// Version shown in the side bar, and an update check: the site publishes /_q/apps/version.json
// next to the APK; a higher build number offers to download the new APK in the browser.
// Store builds (--dart-define=STORE_BUILD=true) and iOS never check: the store updates them, and both stores refuse
// an app that offers its own update. Tablets installed from the site keep the check.
import 'dart:convert';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:package_info_plus/package_info_plus.dart';
import 'package:url_launcher/url_launcher.dart';
import 'l10n.dart';

const _base = 'https://kuw1.com/_q/apps/';
/// Whether this build updates itself from the site (the APK given to salons directly).
bool get selfUpdates => !const bool.fromEnvironment('STORE_BUILD') && defaultTargetPlatform == TargetPlatform.android;

final appVersion = ValueNotifier<String>('');

Future<void> checkUpdate(BuildContext context, {bool quiet = true}) async {
  final info = await PackageInfo.fromPlatform();
  appVersion.value = '${info.version} (${info.buildNumber})';
  if (!selfUpdates) return;
  try {
    final r = await http.get(Uri.parse('${_base}version.json?t=${DateTime.now().millisecondsSinceEpoch}')).timeout(const Duration(seconds: 10));
    final j = jsonDecode(r.body) as Map<String, dynamic>;
    final latest = (j['build'] as num).toInt();
    if (latest <= (int.tryParse(info.buildNumber) ?? 0)) {
      if (!quiet && context.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(tr('upToDate'))));
      return;
    }
    if (!context.mounted) return;
    final go = await showDialog<bool>(context: context, builder: (c) => AlertDialog(
      title: Text(tr('updateTitle')),
      content: Text('${tr('updateBody')}\n${appVersion.value} → ${j['version']} ($latest)'),
      actions: [
        TextButton(onPressed: () => Navigator.pop(c, false), child: Text(tr('later'))),
        FilledButton(onPressed: () => Navigator.pop(c, true), child: Text(tr('updateNow'))),
      ],
    ));
    if (go == true) await launchUrl(Uri.parse('${_base}qassa-pos.apk?v=$latest'), mode: LaunchMode.externalApplication);
  } catch (_) {
    if (!quiet && context.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(tr('updateFailed'))));
  }
}
