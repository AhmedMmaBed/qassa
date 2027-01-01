import 'dart:convert';
import 'dart:io';
import 'dart:isolate';

import 'package:path_provider/path_provider.dart';

/// JSON files in one folder of the app's own storage. Never throws: these are copies, and the server has the original.
class JsonFiles {
  JsonFiles(this.folder);
  final String folder;

  static Directory? root; // set by tests
  static Map<String, String>? memory; // set by tests of screens, where files cannot be waited for

  /// One change at a time, in the order asked for: a copy still being written at sign-out must not land after the clearing.
  Future<void> _last = Future.value();
  Future<T> _next<T>(Future<T> Function() f) {
    final r = _last.then((_) => f());
    _last = r.then<void>((_) {}, onError: (_) {});
    return r;
  }

  Future<Directory> _dir() async => Directory('${(root ?? await getApplicationSupportDirectory()).path}/$folder');

  /// Null when there is no copy, or it cannot be read. Read beside the screen: some megabytes would stop it.
  Future<Object?> read(String name) async {
    final m = memory;
    if (m != null) return m['$folder/$name'] == null ? null : jsonDecode(m['$folder/$name']!);
    try {
      final path = '${(await _dir()).path}/$name.json';
      if (!await File(path).exists()) return null;
      return await _load(path);
    } catch (_) {
      return null;
    }
  }

  /// Whole or not at all. False when there is no place for it: it then lasts until the app closes.
  Future<bool> write(String name, Object? value) async {
    final m = memory;
    if (m != null) {
      m['$folder/$name'] = jsonEncode(value);
      return true;
    }
    return _next(() async {
      try {
        final d = await _dir();
        await d.create(recursive: true);
        await _save('${d.path}/$name.json', value);
        return true;
      } catch (_) {
        return false;
      }
    });
  }

  /// Deletes the copies whose names start with [prefix]; all of the folder without one.
  Future<void> clear([String prefix = '']) async {
    memory?.removeWhere((k, _) => k.startsWith('$folder/$prefix'));
    if (memory != null) return;
    await _next(() async {
      try {
        final d = await _dir();
        if (!await d.exists()) return;
        await for (final f in d.list()) {
          if (f is File && f.uri.pathSegments.last.startsWith(prefix)) await f.delete();
        }
      } catch (_) {}
    });
  }
}

// Functions of their own, so that nothing of the app is taken along to the other isolate.
Future<Object?> _load(String path) => Isolate.run(() => jsonDecode(File(path).readAsStringSync()));
Future<void> _save(String path, Object? value) => Isolate.run(() => (File('$path.new')..writeAsStringSync(jsonEncode(value), flush: true)).renameSync(path));
