// What the till needs in memory: who is signed in, which salon and branch, the catalogue and staff, the open shift.
import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'l10n.dart' as l10n;

typedef J = Map<String, dynamic>;

J asJ(dynamic v) => Map<String, dynamic>.from(v as Map);
List<J> asList(dynamic v) => (v as List? ?? []).map(asJ).toList();

class AppState extends ChangeNotifier {
  AppState(this.api);
  final Api api;
  J? me;
  J? membership;
  List<J> branches = [];
  J? branch;
  List<J> categories = [], services = [], staff = [], products = [];
  J? salonSettings;
  J? shift; // the branch's open cash session, or null
  bool loading = false;

  String get lang => (me?['language'] as String?) ?? 'ar';
  bool can(String p) => ((membership?['permissions'] as List?) ?? []).contains(p);
  bool get perInvoiceStaff => salonSettings?['staff_assignment'] == 'invoice';
  String get salonName => (membership?['tenant_name'] as String?) ?? '';

  /// Session from a previous run: is it still signed in?
  Future<bool> resume() async {
    await api.restore();
    try {
      me = asJ(await api.get('/auth/me'));
    } catch (_) {
      return false;
    }
    await _afterLogin();
    return true;
  }

  /// Returns null when signed in, or the MFA step the server asks for.
  Future<J?> login(String id, String password) async {
    await api.clear();
    final r = asJ(await api.post('/auth/login', {'email': id.trim(), 'password': password}));
    if (r.containsKey('mfa')) return r;
    me = r;
    await _afterLogin();
    return null;
  }

  Future<void> verifyMfa(String code, String method) async {
    me = asJ(await api.post('/auth/mfa/verify', {'token': code, 'method': method, 'remember': true}));
    await _afterLogin();
  }

  Future<void> sendWhatsAppCode() async => api.post('/auth/mfa/whatsapp');

  Future<void> logout() async {
    try {
      await api.post('/auth/logout');
    } catch (_) {}
    await api.clear();
    me = null;
    membership = null;
    branch = null;
    notifyListeners();
  }

  Future<void> _afterLogin() async {
    final ms = asList(me!['memberships']);
    final host = api.host.split('.').first;
    // the salon whose address this tablet is set to, else the first membership
    membership = ms.firstWhere((m) => (m['tenant_slug'] ?? '') == host, orElse: () => ms.isNotEmpty ? ms.first : <String, dynamic>{});
    api.tenantId = membership!['tenant_id'] as int?;
    await loadSalon();
  }

  Future<void> loadSalon() async {
    loading = true;
    notifyListeners();
    final org = asJ(await api.get('/org'));
    final ids = (membership!['branch_ids'] as List?)?.cast<int>() ?? [];
    branches = asList(org['branches']).where((b) => b['is_active'] == true && (membership!['all_branches'] == true || ids.contains(b['id']))).toList();
    final p = await SharedPreferences.getInstance();
    final saved = p.getInt('branch:${api.host}');
    branch = branches.firstWhere((b) => b['id'] == saved, orElse: () => branches.isNotEmpty ? branches.first : <String, dynamic>{});
    final res = await Future.wait([
      api.get('/catalog/categories'), api.get('/catalog/services'), api.get('/staff'),
      api.get('/salon-settings'),
    ]);
    categories = asList(res[0]);
    services = asList(res[1]);
    staff = asList(res[2]);
    salonSettings = asJ(res[3]);
    await refreshBranch();
    loading = false;
    notifyListeners();
  }

  Future<void> setBranch(J b) async {
    branch = b;
    (await SharedPreferences.getInstance()).setInt('branch:${api.host}', b['id'] as int);
    await refreshBranch();
    notifyListeners();
  }

  /// Products (with this branch's stock) and the open shift.
  Future<void> refreshBranch() async {
    if (branch == null || branch!['id'] == null) return;
    final id = branch!['id'];
    try {
      products = asList(await api.get('/inventory/products?branch_id=$id'));
    } catch (_) {
      products = [];
    }
    await refreshShift();
  }

  Future<void> refreshShift() async {
    if (branch == null) return;
    try {
      final all = asList(await api.get('/pos/sessions?branch_id=${branch!['id']}'));
      shift = all.where((s) => s['status'] == 'open').firstOrNull;
    } catch (_) {
      shift = null;
    }
    notifyListeners();
  }

  // catalogue for this branch
  List<J> get branchServices => services.where((s) => s['is_active'] == true && s['business_type'] == branch?['business_type']).toList();
  List<J> get branchCategories => categories.where((c) => c['business_type'] == branch?['business_type']).toList();
  List<J> get sellableProducts => products.where((p) => p['is_active'] == true && p['kind'] == 'retail' && (p['sale_price'] != null || p['open_price'] == true)).toList();
  List<J> staffFor(int serviceId) => staff.where((p) => p['is_active'] == true &&
      ((p['branch_ids'] as List?) ?? []).contains(branch?['id']) && ((p['service_ids'] as List?) ?? []).contains(serviceId)).toList();
  List<J> get branchStaff => staff.where((p) => p['is_active'] == true && ((p['branch_ids'] as List?) ?? []).contains(branch?['id'])).toList();

  String name(J x) => l10n.lang.value == 'en' && ((x['name_en'] ?? x['full_name_en'] ?? '') as String).isNotEmpty
      ? (x['name_en'] ?? x['full_name_en']) as String
      : (x['name_ar'] ?? x['full_name_ar'] ?? x['full_name'] ?? '') as String;
}
