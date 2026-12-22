// API client for the native till: Django session cookie + CSRF, the salon (X-Tenant) on every call, and an
// Idempotency-Key on every POST so a retried sale is never charged twice.
import 'dart:convert';
import 'dart:math';

import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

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

  /// The signed-in session's cookies, so the back-office web view opens as the same person (read-only copy).
  Map<String, String> get cookies => Map.unmodifiable(_cookies);

  String get origin => host.startsWith('http') ? host : 'https://$host';   // a full URL is accepted for local testing

  Future<void> restore() async {
    final p = await SharedPreferences.getInstance();
    final saved = p.getString('cookies:$host');
    if (saved != null) _cookies.addAll(Map<String, String>.from(jsonDecode(saved) as Map));
    tenantId = p.getInt('tenant:$host');
  }

  Future<void> _persist() async {
    final p = await SharedPreferences.getInstance();
    await p.setString('cookies:$host', jsonEncode(_cookies));
    if (tenantId != null) await p.setInt('tenant:$host', tenantId!);
  }

  Future<void> clear() async {
    _cookies.clear();
    tenantId = null;
    final p = await SharedPreferences.getInstance();
    await p.remove('cookies:$host');
    await p.remove('tenant:$host');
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

  Map<String, String> _headers({bool write = false, String? key}) => {
        'Accept': 'application/json',
        'Accept-Language': 'ar',
        if (_cookies.isNotEmpty) 'Cookie': _cookies.entries.map((e) => '${e.key}=${e.value}').join('; '),
        if (tenantId != null) 'X-Tenant': '$tenantId',
        if (device != null) 'X-Device': device!,
        if (write) ...{
          'Content-Type': 'application/json',
          'X-CSRFToken': _cookies['csrftoken'] ?? '',
          'Origin': origin,
          'Referer': '$origin/dashboard/pos',
        },
        if (key != null) 'Idempotency-Key': key,
      };

  /// "<id>.<secret>" of this tablet's registered till device (PIN sign-in).
  String? device;

  Future<void> _ensureCsrf() async {
    if (_cookies.containsKey('csrftoken')) return;
    final r = await _http.get(Uri.parse('$origin/api/v1/auth/csrf'), headers: _headers());
    _take(r);
  }

  Future<dynamic> get(String path) => _send('GET', path);
  Future<dynamic> post(String path, [Object? body, String? key]) => _send('POST', path, body: body, key: key ?? newKey());
  Future<dynamic> patch(String path, [Object? body]) => _send('PATCH', path, body: body);
  Future<dynamic> delete(String path) => _send('DELETE', path);

  Future<dynamic> _send(String method, String path, {Object? body, String? key}) async {
    final write = method != 'GET';
    if (write) {
      try {
        await _ensureCsrf().timeout(const Duration(seconds: 15));
      } catch (_) {
        throw ApiError(0, 'network');
      }
    }
    final req = http.Request(method, Uri.parse('$origin/api/v1$path'))..headers.addAll(_headers(write: write, key: key));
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
    final data = text.isEmpty ? null : jsonDecode(text);
    if (r.statusCode >= 400) {
      final e = data is Map ? (data['error'] as Map? ?? {}) : {};
      throw ApiError(r.statusCode, (e['code'] ?? (r.statusCode == 403 ? 'forbidden' : 'unknown')) as String,
          (e['message'] ?? '') as String, Map<String, dynamic>.from((e['details'] ?? {}) as Map));
    }
    return data;
  }
}
