// Who is signed in, for which company, branch and place, and what they may do there. The server checks every request again.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'catalog.dart';
import 'device.dart';
import 'l10n.dart' as l10n;
import 'outbox.dart';

/// Amounts of money are not written to the device with the lists kept for offline work.
const _money = {'total', 'unit_cost', 'net', 'discount', 'value', 'match', 'receipts', 'amount', 'bill', 'supplier_phone', 'supplier_email', 'cost', 'purchase_price', 'avg_cost'};
dynamic withoutMoney(dynamic v) => v is Map
    ? {for (final e in v.entries) if (!_money.contains(e.key)) e.key: withoutMoney(e.value)}
    : v is List
        ? v.map(withoutMoney).toList()
        : v;

class App extends ChangeNotifier {
  App(this.api)
      : outbox = Outbox(api),
        catalog = Catalog(api) {
    l10n.lang.addListener(_langChanged);
    _langChanged();
    outbox.addListener(notifyListeners);
    outbox.onNet = _online;
  }
  final Api api;
  final Outbox outbox;
  final Catalog catalog;
  J? me, membership, branch;
  List<J> branches = [], warehouses = [];
  Set<String> features = {};
  int? warehouse; // null: the shop floor
  bool offline = false;
  bool outdated = false; // the server no longer accepts this version
  List<J> workspaces = [];
  String workspace = '';
  int unread = 0;
  bool _alerts = true; // an older server has no notifications
  String _basis = ''; // the permissions and features the workspaces were worked out from
  Timer? _timer;

  void _langChanged() {
    api.lang = l10n.lang.value;
    notifyListeners();
  }

  int get userId => me!['id'] as int;
  int get branchId => branch!['id'] as int;
  List<J> get memberships => asList(me?['memberships']);
  bool can(String p) => ((membership?['permissions'] as List?) ?? []).contains(p);
  bool has(String f) => features.contains(f);
  bool get training => membership?['training'] == true;
  Set<int> get places => ((membership?['places'] as List?) ?? []).cast<int>().toSet();
  bool get floorAllowed => places.isEmpty || places.contains(0);
  bool get stockWork => has('pda') && can('inventory.view');
  bool get management => has('management_app') && can('pos.invoices.view');
  bool get approver => has('management_app') && ['inventory.order.approve', 'inventory.transfer.approve', 'inventory.count.approve', 'cash.variance.approve'].any(can);
  String get placeName => warehouse == null ? l10n.tr('floor') : '${warehouses.where((w) => w['id'] == warehouse).firstOrNull?['name'] ?? ''}';
  String place(J row) => '${row['place'] ?? ''}'.isEmpty ? l10n.tr('floor') : '${row['place']}';
  String get whQuery => 'warehouse_id=${warehouse ?? 0}';

  List<String> get items => ((workspaces.where((w) => w['code'] == workspace).firstOrNull?['items'] as List?) ?? []).cast<String>();
  bool offers(String item) => workspaces.any((w) => (w['items'] as List).contains(item));
  bool get alertsOn => _alerts;
  String get _wsKey => 'workspace:${api.host}:${api.tenantId}:${me?['id']}';
  String get _now => jsonEncode([membership?['permissions'], membership?['features'], features.toList()..sort(), branch?['id']]);

  /// Which groups of screens the server offers this person here. An older server has no such list: then everything the app showed
  /// before, in one group.
  Future<void> _loadWorkspaces() async {
    final basis = _now;
    try {
      workspaces = asList(asJ(await cget('/workspaces?branch_id=$branchId'))['workspaces']);
    } on ApiError catch (e) {
      if (e.status != 404 && !e.later) rethrow;
      final all = [if (stockWork) 'stock_work', if (management) 'day', if (approver) 'approvals', if (stockWork) 'stock_history'];
      workspaces = [if (all.isNotEmpty) {'code': 'all', 'items': all}];
    }
    _basis = basis;
    final kept = (await SharedPreferences.getInstance()).getString(_wsKey);
    if (!workspaces.any((w) => w['code'] == workspace)) workspace = '${(workspaces.where((w) => w['code'] == kept).firstOrNull ?? workspaces.firstOrNull)?['code'] ?? ''}';
  }

  Future<void> chooseWorkspace(String code) async {
    workspace = code;
    notifyListeners();
    await (await SharedPreferences.getInstance()).setString(_wsKey, code);
  }

  Future<void> countAlerts() async {
    if (!_alerts || membership == null) return;
    try {
      setUnread(asJ(await api.get('/alerts/unread'))['unread'] as int);
    } on ApiError catch (e) {
      if (e.status == 404) {
        _alerts = false;
        notifyListeners();
      }
    }
  }

  void setUnread(int n) {
    if (n == unread) return;
    unread = n;
    notifyListeners();
  }

  /// Tells the server which device this session is on. Never in anyone's way: an older server does not know the address.
  Future<void> _register() async {
    try {
      final r = asJ(await api.post('/auth/app-devices', await thisDevice(api.vault)));
      if (outdated == (r['supported'] != false)) {
        outdated = !outdated;
        notifyListeners();
      }
    } catch (_) {}
  }

  /// GET with a copy on the device, for when there is no signal.
  Future<dynamic> cget(String path) async {
    final p = await SharedPreferences.getInstance();
    final k = 'cache:${api.host}:${api.tenantId}:${me?['id']}:$path';
    try {
      final v = await api.get(path);
      await p.setString(k, jsonEncode(withoutMoney(v)));
      _online(true);
      return v;
    } on ApiError catch (e) {
      if (!e.later) rethrow;
      _online(false);
      final kept = p.getString(k);
      if (kept == null) rethrow;
      return jsonDecode(kept);
    }
  }

  void _online(bool yes) {
    if (offline == !yes) return;
    offline = !yes;
    notifyListeners();
  }

  /// Is a session from an earlier run still good? Without a connection the last known person goes on working.
  Future<bool> resume() async {
    await api.restore();
    await outbox.load();
    final p = await SharedPreferences.getInstance();
    try {
      me = asJ(await api.get('/auth/me'));
      await p.setString('me:${api.host}', jsonEncode(me));
      unawaited(_register());
    } on ApiError catch (e) {
      final kept = p.getString('me:${api.host}');
      if (!e.later || kept == null) return false;
      me = asJ(jsonDecode(kept));
      offline = true;
    }
    return true;
  }

  /// Null when signed in, otherwise the second step the server asks for.
  Future<J?> login(String id, String password) async {
    await api.clear();
    final r = asJ(await api.post('/auth/login', {'email': id.trim(), 'password': password}));
    if (r.containsKey('mfa')) return r;
    await _signedIn(r);
    return null;
  }

  Future<void> verifyMfa(String code, String method) async => _signedIn(asJ(await api.post('/auth/mfa/verify', {'token': code, 'method': method, 'remember': true})));
  Future<void> sendWhatsAppCode() async => api.post('/auth/mfa/whatsapp');

  Future<void> _signedIn(J r) async {
    me = r;
    offline = false;
    unawaited(_register());
    await outbox.load();
    await (await SharedPreferences.getInstance()).setString('me:${api.host}', jsonEncode(me));
  }

  Future<void> choose(J m) async {
    membership = m;
    api.tenantId = m['tenant_id'] as int;
    await api.remember();
    outbox.user = userId;
    _alerts = true;
    unread = 0;
    workspaces = [];
    workspace = '';
    final org = asJ(await cget('/org'));
    final ids = ((m['branch_ids'] as List?) ?? []).cast<int>();
    branches = asList(org['branches']).where((b) => b['is_active'] == true && (m['all_branches'] == true || ids.contains(b['id']))).toList();
    final saved = (await SharedPreferences.getInstance()).getInt('branch:${api.host}:${api.tenantId}');
    final b = branches.where((b) => b['id'] == saved).firstOrNull ?? branches.firstOrNull;
    if (b != null) await chooseBranch(b);
    _timer ??= Timer.periodic(const Duration(seconds: 45), (_) => tick());
    unawaited(outbox.flush());
    unawaited(countAlerts());
  }

  Future<void> chooseBranch(J b) async {
    branch = b;
    final p = await SharedPreferences.getInstance();
    await p.setInt('branch:${api.host}:${api.tenantId}', branchId);
    features = ((asJ(await cget('/features?branch_id=$branchId'))['features'] as List?) ?? []).cast<String>().toSet();
    warehouses = has('warehouses') && can('inventory.view')
        ? asList(await cget('/stock/warehouses?branch_id=$branchId')).where((w) => w['is_active'] == true && w['kind'] != 'transit').toList()
        : [];
    final saved = p.getInt('place:${api.host}:$branchId');
    warehouse = warehouses.any((w) => w['id'] == saved) || (saved == 0 && floorAllowed) ? (saved == 0 ? null : saved) : (floorAllowed ? null : warehouses.firstOrNull?['id'] as int?);
    await catalog.open(branchId);
    await _loadWorkspaces();
    notifyListeners();
    if (stockWork && (catalog.at == null || DateTime.now().difference(catalog.at!).inHours >= 6)) unawaited(refreshCatalog());
  }

  Future<void> choosePlace(int? w) async {
    warehouse = w;
    await (await SharedPreferences.getInstance()).setInt('place:${api.host}:$branchId', w ?? 0);
    notifyListeners();
  }

  /// False when there was no connection; the copy on the device then stays as it was.
  Future<bool> refreshCatalog() async {
    try {
      await catalog.refresh(branchId);
      _online(true);
      return true;
    } on ApiError catch (e) {
      if (e.later) _online(false);
      return false;
    } finally {
      notifyListeners();
    }
  }

  /// Every while: is the server back, and may this person still do what they could?
  Future<void> tick() async {
    if (me == null || membership == null) return;
    if (outbox.waiting > 0) await outbox.flush();
    try {
      final m = asJ(await api.get('/auth/me'));
      if (me == null || m['id'] != me!['id']) return;
      final mine = asList(m['memberships']).where((x) => x['tenant_id'] == api.tenantId).firstOrNull;
      me = m;
      membership = mine ?? {...membership!, 'permissions': <String>[]};
      await (await SharedPreferences.getInstance()).setString('me:${api.host}', jsonEncode(me));
      offline = false;
      if (branch != null && _now != _basis) await _loadWorkspaces(); // what they may do has changed
      notifyListeners();
      await countAlerts();
    } on ApiError catch (e) {
      if (e.later) _online(false);
      if (e.signedOut) onSignedOut?.call();
    }
  }

  VoidCallback? onSignedOut;

  Future<void> logout() async {
    _timer?.cancel();
    _timer = null;
    try {
      await api.post('/auth/logout');
    } catch (_) {/* the session on this device goes either way */}
    await api.clear();
    await Catalog.forget(api.host);
    await (await SharedPreferences.getInstance()).remove('me:${api.host}');
    me = membership = branch = null;
    workspaces = [];
    workspace = '';
    unread = 0;
    outbox.user = null;
    notifyListeners();
  }

  @override
  void dispose() {
    _timer?.cancel();
    l10n.lang.removeListener(_langChanged);
    super.dispose();
  }
}
