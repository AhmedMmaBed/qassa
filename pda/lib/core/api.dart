// API client: the Django session cookie and CSRF token, the company (X-Tenant) on every call, and an Idempotency-Key on every
// POST so a retried movement is never booked twice. The session is kept in the device's secure storage.
import 'dart:convert';
import 'dart:math';

import 'package:http/http.dart' as http;

import 'vault.dart';

typedef J = Map<String, dynamic>;
J asJ(dynamic v) => Map<String, dynamic>.from(v as Map);
List<J> asList(dynamic v) => (v as List? ?? []).map(asJ).toList();

class ApiError implements Exception {
  ApiError(this.status, this.code, [this.message = '', this.details = const {}]);
  final int status;
  final String code;
  final String message;
  final J details;

  /// Nobody answered, or the server was in no state to: worth sending again later, exactly as it was.
  bool get later => status == 0 || status >= 500 || status == 429 || code == 'idempotency_in_progress';

  /// The session ended: nothing is wrong with what was sent, someone has to sign in.
  bool get signedOut => status == 401 || (status == 403 && (code == 'not_authenticated' || message.contains('CSRF')));
  @override
  String toString() => code;
}

String newKey() {
  final r = Random.secure();
  return List.generate(16, (_) => r.nextInt(256).toRadixString(16).padLeft(2, '0')).join();
}

/// A version 4 UUID, for the scans of a count.
String newUuid() {
  final r = Random.secure();
  final b = List.generate(16, (_) => r.nextInt(256));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  final h = b.map((x) => x.toRadixString(16).padLeft(2, '0')).join();
  return '${h.substring(0, 8)}-${h.substring(8, 12)}-${h.substring(12, 16)}-${h.substring(16, 20)}-${h.substring(20)}';
}

class Api {
  Api(this.host, {http.Client? client, Vault? vault})
      : _http = client ?? http.Client(),
        _vault = vault ?? SecureVault();
  final String host;
  final http.Client _http;
  final Vault _vault;
  final Map<String, String> _cookies = {};
  String? _csrf;
  int? tenantId;
  String lang = 'ar';

  String get origin => host.startsWith('http') ? host : 'https://$host'; // a full address is accepted for local testing

  Future<void> restore() async {
    final saved = await _vault.read('session:$host');
    if (saved == null) return;
    final s = asJ(jsonDecode(saved));
    _cookies.addAll(Map<String, String>.from(s['cookies'] as Map));
    tenantId = s['tenant'] as int?;
  }

  Future<void> remember() => _vault.write('session:$host', jsonEncode({'cookies': _cookies, 'tenant': tenantId}));

  Future<void> clear() async {
    _cookies.clear();
    _csrf = null;
    tenantId = null;
    await _vault.delete('session:$host');
  }

  bool _take(http.BaseResponse r) {
    final raw = r.headers['set-cookie'];
    if (raw == null) return false;
    // several cookies arrive joined by commas; split on the comma that starts a new "name=" pair
    for (final part in raw.split(RegExp(r',(?=\s*[A-Za-z0-9_\-]+=)'))) {
      final kv = part.split(';').first.trim();
      final i = kv.indexOf('=');
      if (i <= 0) continue;
      final name = kv.substring(0, i), value = kv.substring(i + 1);
      if (value.isEmpty || value == '""' || part.toLowerCase().contains('max-age=0')) {
        _cookies.remove(name);
      } else {
        _cookies[name] = value;
      }
    }
    return true;
  }

  Map<String, String> _headers({bool write = false, String? key}) => {
        'Accept': 'application/json',
        'Accept-Language': lang,
        if (_cookies.isNotEmpty) 'Cookie': _cookies.entries.map((e) => '${e.key}=${e.value}').join('; '),
        if (tenantId != null) 'X-Tenant': '$tenantId',
        if (write) ...{
          'Content-Type': 'application/json',
          'X-CSRFToken': _csrf ?? _cookies['csrftoken'] ?? '',
          'Origin': origin,
          'Referer': '$origin/dashboard/stock',
        },
        'Idempotency-Key': ?key,
      };

  Future<void> _ensureCsrf() async {
    if (_csrf != null || _cookies.containsKey('csrftoken')) return;
    final r = await _http.get(Uri.parse('$origin/api/v1/auth/csrf'), headers: _headers());
    _take(r);
    if (r.statusCode == 200) _csrf = asJ(jsonDecode(utf8.decode(r.bodyBytes)))['csrfToken'] as String?;
  }

  Future<dynamic> get(String path) => _send('GET', path);
  Future<dynamic> post(String path, [Object? body, String? key]) => _send('POST', path, body: body, key: key ?? newKey());
  Future<dynamic> patch(String path, [Object? body]) => _send('PATCH', path, body: body);
  Future<dynamic> put(String path, [Object? body]) => _send('PUT', path, body: body);
  Future<dynamic> delete(String path) => _send('DELETE', path);
  Vault get vault => _vault;

  Future<dynamic> _send(String method, String path, {Object? body, String? key}) async {
    final write = method != 'GET';
    http.Response r;
    try {
      if (write) await _ensureCsrf().timeout(const Duration(seconds: 15));
      final req = http.Request(method, Uri.parse('$origin/api/v1$path'))
        ..followRedirects = false
        ..headers.addAll(_headers(write: write, key: key));
      if (body != null) req.body = jsonEncode(body);
      r = await http.Response.fromStream(await _http.send(req).timeout(const Duration(seconds: 25)));
    } catch (_) {
      throw ApiError(0, 'network');
    }
    if (path.startsWith('/auth/') && write) _csrf = null; // the token changes with the session
    if (_take(r)) await remember();
    if (r.statusCode == 204) return null;
    dynamic data;
    try {
      final text = utf8.decode(r.bodyBytes);
      data = text.isEmpty ? null : jsonDecode(text);
    } catch (_) {
      // a page instead of data: a hotel or shop wifi that wants a sign-in, or a proxy's own error
      throw ApiError(r.statusCode < 500 ? 0 : r.statusCode, 'network');
    }
    if (r.statusCode >= 300) {
      final e = data is Map ? (data['error'] as Map? ?? {}) : {};
      if (r.statusCode == 403) _csrf = null; // may have been about the token: the next try asks for a new one
      throw ApiError(r.statusCode, '${e['code'] ?? (r.statusCode == 403 ? 'forbidden' : 'unknown')}', '${e['message'] ?? ''}',
          e['details'] is Map ? asJ(e['details']) : const {});
    }
    return data;
  }
}
