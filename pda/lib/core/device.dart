// This installation, as the person sees it in their list of devices: an id made up here, never the hardware's own.
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:package_info_plus/package_info_plus.dart';

import 'api.dart';
import 'vault.dart';

const _calls = MethodChannel('qassa/device');

Future<J> thisDevice(Vault vault) async {
  var id = await vault.read('install');
  if (id == null) await vault.write('install', id = newKey());
  String name = '', version = '';
  try {
    name = await _calls.invokeMethod<String>('name') ?? '';
  } catch (_) {/* not on this platform */}
  try {
    final v = await PackageInfo.fromPlatform();
    version = '${v.version}+${v.buildNumber}';
  } catch (_) {}
  return {
    'app': 'kuw1', 'install_id': id, 'name': name.length > 80 ? name.substring(0, 80) : name, 'app_version': version,
    'platform': switch (defaultTargetPlatform) { TargetPlatform.android => 'android', TargetPlatform.iOS => 'ios', _ => 'other' },
  };
}
