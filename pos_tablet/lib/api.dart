// API client for the native till: Django session cookie + CSRF, the salon (X-Tenant) on every call, and an
// Idempotency-Key on every POST so a retried sale is never charged twice.
import 'dart:convert';
import 'dart:math';

import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

import 'secure.dart';

class ApiError implements Exception {
  ApiError(this.status, this.code, [this.message = '', this.details = const {}]);
  final int status;
  final String code;
  final String message;
  final Map<String, dynamic> details;
  @override
  String toString() => code;
}

String newKey() {
  final r = Random.secure();
  return List.generate(16, (_) => r.nextInt(256).toRadixString(16).padLeft(2, '0')).join();
}

class Api {
  Api(this.host, {http.Client? client}) : _http = client ?? http.Client();
  final String host;
  final http.Client _http;
  final Map<String, String> _cookies = {};
  int? tenantId;

  String get origin => host.startsWith('http') ? host : 'https://$host';   // a full URL is accepted for local testing

  String get _jar => 'cookies:$host';
  String _saved = '';

  /// The session of the last run. It lives in the device's secure storage; one kept in plain settings by an older version is
  /// moved there once.
  Future<void> restore() async {
    final p = await SharedPreferences.getInstance();
    final old = p.getString(_jar);
    try {
      if (old != null) {
        await SecretStore.write(_jar, old);
        await p.remove(_jar);
      }
      final saved = await SecretStore.read(_jar);
      if (saved != null) {
        _cookies.addAll(Map<String, String>.from(jsonDecode(saved) as Map));
        _saved = saved;
      }
    } catch (_) {
      if (old != null && _cookies.isEmpty) _cookies.addAll(Map<String, String>.from(jsonDecode(old) as Map));
    }
    tenantId = p.getInt('tenant:$host');
  }

  Future<void> _persist() async {
    final p = await SharedPreferences.getInstance();
    if (tenantId != null && p.getInt('tenant:$host') != tenantId) await p.setInt('tenant:$host', tenantId!);
    final now = jsonEncode(_cookies);
    if (now == _saved) return;
    try {
      await SecretStore.write(_jar, now);
      _saved = now;
    } catch (_) {/* not kept: the next run asks for the sign-in again, never a plain copy */}
  }

  Future<void> clear() async {
    _cookies.clear();
    _saved = '';
    tenantId = null;
    final p = await SharedPreferences.getInstance();
    await p.remove('tenant:$host');
    try {
      await SecretStore.delete(_jar);
    } catch (_) {
      await p.remove(_jar);
    }
  }

  void _take(http.BaseResponse r) {
    final raw = r.headers['set-cookie'];
    if (raw == null) return;
    // several cookies arrive joined by commas; split on the comma that starts a new "name=" pair
    for (final part in raw.split(RegExp(r',(?=\s*[A-Za-z0-9_\-]+=)'))) {
      final kv = part.split(';').first.trim();
      final i = kv.indexOf('=');
      if (i <= 0) continue;
      final name = kv.substring(0, i), value = kv.substring(i + 1);
      if (value.isEmpty || part.toLowerCase().contains('max-age=0')) {
        _cookies.remove(name);
      } else {
        _cookies[name] = value;
      }
    }
  }

  Map<String, String> _headers({bool write = false, String? key, Map<String, String>? more}) => {
        'Accept': 'application/json',
        'Accept-Language': 'ar',
        if (_cookies.isNotEmpty) 'Cookie': _cookies.entries.map((e) => '${e.key}=${e.value}').join('; '),
        if (tenantId != null) 'X-Tenant': '$tenantId',
        if (device != null) 'X-Device': device!,
        if (register != null) 'X-Register': '$register',
        if (write) ...{
          'Content-Type': 'application/json',
          'X-CSRFToken': _cookies['csrftoken'] ?? '',
          'Origin': origin,
          'Referer': '$origin/dashboard/pos',
        },
        if (key != null) 'Idempotency-Key': key,
        ...?more,
      };

  /// "<id>.<secret>" of this tablet's registered till device (PIN sign-in).
  String? device;

  /// The drawer this device works at, when the branch has several.
  int? register;

  Future<void> _ensureCsrf() async {
    if (_cookies.containsKey('csrftoken')) return;
    final r = await _http.get(Uri.parse('$origin/api/v1/auth/csrf'), headers: _headers());
    _take(r);
  }

  Future<dynamic> get(String path) => _send('GET', path);
  Future<dynamic> post(String path, [Object? body, String? key, Map<String, String>? headers]) => _send('POST', path, body: body, key: key ?? newKey(), more: headers);
  Future<dynamic> patch(String path, [Object? body]) => _send('PATCH', path, body: body);
  Future<dynamic> delete(String path) => _send('DELETE', path);

  Future<dynamic> _send(String method, String path, {Object? body, String? key, Map<String, String>? more}) async {
    final write = method != 'GET';
    if (write) {
      try {
        await _ensureCsrf().timeout(const Duration(seconds: 15));
      } catch (_) {
        throw ApiError(0, 'network');
      }
    }
    final req = http.Request(method, Uri.parse('$origin/api/v1$path'))..headers.addAll(_headers(write: write, key: key, more: more));
    if (body != null) req.body = jsonEncode(body);
    http.Response r;
    try {
      r = await http.Response.fromStream(await _http.send(req).timeout(const Duration(seconds: 25)));
    } catch (_) {
      throw ApiError(0, 'network');
    }
    _take(r);
    await _persist();
    if (r.statusCode == 204) return null;
    final text = utf8.decode(r.bodyBytes);
    dynamic data;
    try {
      data = text.isEmpty ? null : jsonDecode(text);
    } on FormatException {
      // a page from something in between (a proxy, a hotel's sign-in page), not from the server
      throw ApiError(r.statusCode < 400 ? 502 : r.statusCode, 'server_unreachable');
    }
    if (r.statusCode >= 400) {
      // an error page in JSON from something in between: the server's own refusals always carry `error`
      if (r.statusCode >= 500 && (data is! Map || data['error'] is! Map)) throw ApiError(r.statusCode, 'server_unreachable');
      final e = data is Map ? (data['error'] as Map? ?? {}) : {};
      throw ApiError(r.statusCode, (e['code'] ?? (r.statusCode == 403 ? 'forbidden' : 'unknown')) as String,
          (e['message'] ?? '') as String, Map<String, dynamic>.from((e['details'] ?? {}) as Map));
    }
    return data;
  }
}
