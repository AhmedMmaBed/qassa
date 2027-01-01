// What the till needs in memory: who is signed in, which salon and branch, the catalogue and staff, the open shift.
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'l10n.dart' as l10n;
import 'offline.dart';
import 'retail/snapshot.dart';
export 'offline.dart' show J;


J asJ(dynamic v) => Map<String, dynamic>.from(v as Map);
List<J> asList(dynamic v) => (v as List? ?? []).map(asJ).toList();

class AppState extends ChangeNotifier {
  AppState(this.api) {
    l10n.lang.addListener(notifyListeners); // every screen redraws in the new language at once
  }
  final Api api;
  J? me;
  J? membership;
  List<J> branches = [];
  J? branch;
  List<J> categories = [], services = [], staff = [], products = [];
  J? salonSettings;
  List<J> payMethods = []; // the salon's own payment methods (Tabby, Deema…)
  /// A sale above the legal limit takes no cash at all, not even part of it (0 or missing: no limit).
  bool overCashLimit(Object? total) {
    int fils(Object? v) => ((double.tryParse('$v') ?? 0) * 1000).round();
    final max = fils(salonSettings?['cash_limit']);
    return max > 0 && fils(total) > max;
  }

  J? shift; // the branch's open cash session, or null
  bool shiftHidden = false; // this person may sell but not see the drawer: the server alone knows whether it is open
  bool loading = false;
  bool offline = false; // last call could not reach the server: sales are kept on the tablet
  int pending = 0; // receipts waiting to be sent
  int failed = 0; // receipts the server would not take
  DateTime? lastSync; // the server last answered about the receipts
  String? syncError; // why the last sending stopped, when it was not the connection
  int? deviceBranch; // the branch this tablet is registered for

  // ---------- what this branch is ----------
  Set<String> features = {};
  String posMode = 'salon';
  List<J> cashRules = [];
  List<J> registers = [];
  int? register;
  bool has(String f) => features.contains(f);

  /// The shop's till instead of the salon's: the same rule as the web dashboard. While it is not known, the salon's.
  bool get isShop => has('retail_pos') && posMode != 'salon';

  /// Several drawers, and this device has not been told which is its own.
  bool get mustPickRegister => registers.isNotEmpty && register == null;
  late final store = OfflineStore(api.host);
  late final snapshots = Snapshots(api.host);

  /// GET with a copy kept on the tablet, used when there is no internet.
  Future<dynamic> cget(String path) async {
    final p = await SharedPreferences.getInstance();
    final k = 'cache:${api.host}:$path';
    try {
      final v = await api.get(path);
      p.setString(k, jsonEncode(v));
      offline = false;
      return v;
    } on ApiError catch (e) {
      if (e.status != 0 || p.getString(k) == null) rethrow;
      offline = true;
      return jsonDecode(p.getString(k)!);
    }
  }

  Future<void> loadDevice() async {
    final d = await store.device();
    api.device = d == null ? null : '${d['id']}.${d['secret']}';
    deviceBranch = d?['branch_id'] as int?;
    await _count();
  }

  Future<void> _count() async {
    pending = (await store.queue()).length;
    failed = await store.failedCount();
  }

  /// Sends waiting receipts when the connection is back.
  Future<void> syncNow() async {
    try {
      await _count(); // what is really kept, not what was counted last
      if (pending == 0) {
        if (offline) await api.get('/auth/me'); // nothing to send: only ask whether the server is there again
      } else {
        await store.sync(api);
        lastSync = DateTime.now();
      }
      offline = false;
      syncError = null;
    } on ApiError catch (e) {
      if (e.status == 0) {
        offline = true;
      } else {
        syncError = e.code;
      }
    } catch (_) {
      syncError = 'unknown';
    }
    await _count();
    notifyListeners();
  }

  /// Sends again what the server refused before.
  Future<void> retryFailed() async {
    await store.retryFailed();
    await _count();
    await syncNow();
  }

  /// Staff who can sign in with a PIN at this tablet.
  Future<List<J>> pinStaff() async => asList(asJ(await api.get('/pos/devices/staff'))['staff']);

  Future<void> pinLogin(int membershipId, String pin) async {
    await api.clear();
    me = asJ(await api.post('/auth/pin/login', {'membership_id': membershipId, 'pin': pin}));
    await _afterLogin();
  }

  Future<void> setPin(String pin) async => api.post('/auth/pin', {'pin': pin});

  /// Something outside this class changed what it holds.
  void notify() => notifyListeners();

  String get lang => l10n.lang.value;
  bool can(String p) => ((membership?['permissions'] as List?) ?? []).contains(p);
  /// The salon's country calling code (Settings), put before local mobile numbers.
  String get countryCode => '${salonSettings?['phone_country_code'] ?? '965'}';
  List<J> get activePayMethods => payMethods.where((m) => m['is_active'] == true).toList();

  /// The name of a payment's method: built-ins are translated by the caller (null), the salon's own by name.
  String? ownMethodName(J p) {
    if (p['method'] != 'custom' && !'${p['method']}'.startsWith('custom:')) return null;
    final n = lang == 'en' && '${p['name_en'] ?? ''}'.isNotEmpty ? p['name_en'] : p['name_ar'];
    if ('${n ?? ''}'.isNotEmpty) return '$n';
    final id = p['method_id'] ?? int.tryParse('${p['method']}'.replaceFirst('custom:', ''));
    final m = payMethods.where((x) => x['id'] == id).firstOrNull;
    return m == null ? null : (lang == 'en' && '${m['name_en'] ?? ''}'.isNotEmpty ? '${m['name_en']}' : '${m['name_ar']}');
  }

  bool get perInvoiceStaff => salonSettings?['staff_assignment'] == 'invoice';
  /// Practising before opening (Settings on the dashboard): shown on every screen and printed on every receipt.
  bool get training => (salonSettings?['training'] ?? membership?['training']) == true;
  String get salonName => (membership?['tenant_name'] as String?) ?? '';

  /// Session from a previous run: is it still signed in?
  Future<bool> resume() async {
    await api.restore();
    final p = await SharedPreferences.getInstance();
    try {
      me = asJ(await api.get('/auth/me'));
      p.setString('me:${api.host}', jsonEncode(me));
    } on ApiError catch (e) {
      // no internet: keep working with the last signed-in user
      if (e.status != 0 || p.getString('me:${api.host}') == null) return false;
      me = asJ(jsonDecode(p.getString('me:${api.host}')!));
      offline = true;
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
    await _worksHere();
    await _afterLogin();
    return null;
  }

  /// The password was right, but the person is in no company at this address: out again, with the reason.
  Future<void> _worksHere() async {
    if (asList(me!['memberships']).isNotEmpty) return;
    await logout();
    throw ApiError(403, 'no_company_here');
  }

  Future<void> verifyMfa(String code, String method) async {
    me = asJ(await api.post('/auth/mfa/verify', {'token': code, 'method': method, 'remember': true}));
    await _worksHere();
    await _afterLogin();
  }

  Future<void> sendWhatsAppCode() async => api.post('/auth/mfa/whatsapp');

  Future<void> logout() async {
    try {
      await api.post('/auth/logout');
    } catch (_) {}
    await api.clear();
    final p = await SharedPreferences.getInstance();
    await p.remove('me:${api.host}');
    for (final k in p.getKeys().where((k) => k.startsWith('till:${api.host}:')).toList()) {
      // the goods wait for the next person at the counter; the customer's name, phone and the note do not
      try {
        await p.setString(k, jsonEncode({'lines': (jsonDecode(p.getString(k)!) as Map)['lines']}));
      } catch (_) {
        await p.remove(k);
      }
    }
    await snapshots.clear(); // customers and prices; receipts not sent yet stay
    api.register = null;
    register = null;
    registers = [];
    features = {};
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
    if (!offline) (await SharedPreferences.getInstance()).setString('me:${api.host}', jsonEncode(me));
    await loadSalon();
    // a manager's first sign-in registers the tablet (offline receipts, staff PIN sign-in); then send anything left
    if (!offline && branch?['id'] != null && can('pos.discount.override')) {
      try {
        await store.ensureDevice(api, branch!['id'] as int);
      } catch (_) {}
    }
    await loadDevice();
    if (!offline && isShop && branch?['id'] != null) await snapshots.refresh(api, branch!['id'] as int, deviceBranch);
    if (!offline) await syncNow();
  }

  /// The branches this person works in; stays on the current one while they still may use it.
  Future<void> _loadBranches() async {
    final org = asJ(await cget('/org'));
    final ids = (membership!['branch_ids'] as List?)?.cast<int>() ?? [];
    branches = asList(org['branches']).where((b) => b['is_active'] == true && (membership!['all_branches'] == true || ids.contains(b['id']))).toList();
    final p = await SharedPreferences.getInstance();
    final saved = branch?['id'] ?? p.getInt('branch:${api.host}');
    branch = branches.firstWhere((b) => b['id'] == saved, orElse: () => branches.isNotEmpty ? branches.first : <String, dynamic>{});
  }

  /// Re-reads what this person may do, so a permission changed on the dashboard shows at this till without signing in
  /// again. Returns false when it could not be read; the last known permissions then stay.
  Future<bool> refreshAccess() async {
    final before = me;
    if (before == null) return false;
    try {
      final m = asJ(await api.get('/auth/me'));
      if (me?['id'] != before['id'] || m['id'] != before['id']) return false; // someone else signed in meanwhile
      final mine = asList(m['memberships']).where((x) => x['tenant_id'] == api.tenantId).firstOrNull;
      me = m;
      membership = mine ?? {...?membership, 'permissions': <String>[]}; // no longer works here
      (await SharedPreferences.getInstance()).setString('me:${api.host}', jsonEncode(me));
      notifyListeners();
      return true;
    } catch (_) {
      return false;
    }
  }

  /// The refresh button: permissions, branches, services, staff, products, settings and the shift.
  Future<bool> refreshAll() async {
    if (!await refreshAccess()) return false;
    try {
      final was = branch?['id'];
      await _loadBranches();
      if (branch?['id'] != was) await refreshBranch();
    } catch (_) {
      return false;
    }
    final ok = await refreshCatalog();
    await refreshSettings();
    await refreshShift();
    return ok && !offline;
  }

  Future<void> loadSalon() async {
    loading = true;
    notifyListeners();
    await _loadBranches();
    await _loadKind();
    if (isShop) {
      salonSettings = await _readSettings();
    } else {
      final res = await Future.wait([
        cget('/catalog/categories'), cget('/catalog/services'), cget('/staff'),
        _readSettings(),
      ]);
      categories = asList(res[0]);
      services = asList(res[1]);
      staff = asList(res[2]);
      salonSettings = asJ(res[3]);
    }
    try { payMethods = asList(await cget('/pos/payment-methods')); } catch (_) {}
    await refreshBranch();
    loading = false;
    notifyListeners();
  }

  /// The till's switches can differ from branch to branch, so the settings are read for the one it works in.
  /// The company's own are the fallback: a till updated while offline kept only those.
  Future<J> _readSettings() async {
    final id = branch?['id'];
    if (id != null) {
      try { return asJ(await cget('/salon-settings?branch_id=$id')); } on ApiError catch (e) { if (e.status != 0) rethrow; }
    }
    return asJ(await cget('/salon-settings'));
  }

  /// Re-reads the receipt / payment settings so changes made on the dashboard reach this till
  /// without signing in again. Silent: keeps the last copy when offline.
  Future<void> refreshSettings() async {
    try {
      salonSettings = await _readSettings();
      payMethods = asList(await cget('/pos/payment-methods'));
      notifyListeners();
    } catch (_) {}
  }

  /// What the branch sells and how: its features, the kind of till, its cash rules and its drawers.
  Future<void> _loadKind() async {
    final id = branch?['id'];
    if (id == null) return;
    try {
      final f = asJ(await cget('/features?branch_id=$id'));
      if (branch?['id'] != id) return;
      features = {...((f['features'] as List?) ?? []).map((x) => '$x')};
      posMode = '${f['pos_mode'] ?? 'salon'}';
      cashRules = asList(f['cash_rules']);
    } catch (_) {/* what was known stays */}
    if (!has('registers') || !can('pos.sell')) {
      registers = [];
      api.register = register = null;
      return;
    }
    try {
      registers = asList(await cget('/pos/registers?branch_id=$id')).where((r) => r['is_active'] == true).toList();
    } catch (_) {}
    final saved = (await SharedPreferences.getInstance()).getInt('register:${api.host}:$id');
    api.register = register = registers.any((r) => r['id'] == saved) ? saved : null;
  }

  Future<void> pickRegister(int id) async {
    (await SharedPreferences.getInstance()).setInt('register:${api.host}:${branch!['id']}', id);
    api.register = register = id;
    await refreshShift();
  }

  DateTime _catalogAt = DateTime.fromMillisecondsSinceEpoch(0);

  /// Re-reads services, staff and products, so someone added on the dashboard shows at this till without signing in
  /// again. Skipped when it was read less than [minAge] ago. Returns false when nothing could be read.
  Future<bool> refreshCatalog({Duration minAge = Duration.zero}) async {
    if (branch?['id'] == null || DateTime.now().difference(_catalogAt) < minAge) return true;
    _catalogAt = DateTime.now();
    final id = branch!['id'];
    final was = isShop;
    await _loadKind();
    if (isShop) {
      if (!offline) await snapshots.refresh(api, id as int, deviceBranch);
      notifyListeners();
      return !offline;
    }
    if (was) await refreshSettings();
    try {
      final res = await Future.wait([
        cget('/catalog/categories'), cget('/catalog/services'), cget('/staff'), cget('/inventory/products?branch_id=$id'),
      ]);
      categories = asList(res[0]);
      services = asList(res[1]);
      staff = asList(res[2]);
      if (branch?['id'] == id) products = asList(res[3]); // the branch may have been switched meanwhile
      notifyListeners();
      return !offline;
    } catch (_) {
      return false;
    }
  }

  Future<void> setBranch(J b) async {
    branch = b;
    (await SharedPreferences.getInstance()).setInt('branch:${api.host}', b['id'] as int);
    await _loadKind();
    await refreshSettings();
    if (!isShop && services.isEmpty) await refreshCatalog(); // from a shop to a salon branch of the same company
    await refreshBranch();
    notifyListeners();
  }

  /// Products (with this branch's stock) and the open shift.
  Future<void> refreshBranch() async {
    if (branch == null || branch!['id'] == null) return;
    final id = branch!['id'];
    if (isShop) {
      products = [];
      await refreshShift();
      if (!offline) await snapshots.refresh(api, id as int, deviceBranch, force: true);
      return;
    }
    try {
      products = asList(await cget('/inventory/products?branch_id=$id'));
    } catch (_) {
      products = [];
    }
    await refreshShift();
  }

  Future<void> refreshShift() async {
    if (branch == null) return;
    shiftHidden = false;
    try {
      final all = asList(await cget('/pos/sessions?branch_id=${branch!['id']}'));
      shift = mustPickRegister ? null : all.where((s) => s['status'] == 'open' && (register == null || s['register'] == register)).firstOrNull;
    } on ApiError catch (e) {
      shift = null;
      shiftHidden = e.status == 403;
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
