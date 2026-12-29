import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:geolocator/geolocator.dart';
import 'package:kuw1_ui/kuw1_ui.dart' show Falcon, StartOverlay;
import 'package:kuw1_ui/kuw1_ui.dart' as k show Brand;
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'config.dart';
import 'l10n.dart';
import 'screens/login.dart';
import 'screens/salon.dart';
import 'screens/shell.dart';
import 'secure.dart';
import 'theme.dart';
import 'ui.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final prefs = await SharedPreferences.getInstance();
  // A salon's own app is locked to it (SALON_SLUG). On a company's domain the host names the salon.
  // Elsewhere: ?salon=<slug> (local testing), or the salon chosen in the platform's store app (D-014).
  final slug = Config.salonSlug.isNotEmpty ? Config.salonSlug : Uri.base.queryParameters['salon'] ?? (kIsWeb ? null : prefs.getString(salonKey));
  runApp(QassaApp(controller: AppController(api: Api(salonSlug: slug), prefs: prefs)));
}

const salonKey = 'salon.slug';

/// App state: language, the salon's catalog, the signed-in customer.
class AppController extends ChangeNotifier {
  AppController({required this.api, required this.prefs, this.locate = true, this.canPickSalon = !kIsWeb && Config.salonSlug == ''})
      : secrets = SecretStore(prefs);
  final Api api;
  final SharedPreferences prefs;
  final SecretStore secrets;
  final bool locate;
  /// The platform's store app: the customer enters their salon. Never on the web or in a salon's own app.
  final bool canPickSalon;
  late String lang = prefs.getString('lang') ?? 'ar';
  Catalog? catalog;
  Me? me;
  String? fatal; // salon_not_found / network …
  bool booting = true;
  bool locationDenied = false;
  double? lat, lng;
  /// What the customer should know now, and which of it they have opened (remembered on this phone).
  List<Json> notices = [];
  late Set<String> seen = {...?prefs.getStringList('notices.seen')};

  /// KUW1's own app wears KUW1's look. A company's own app, and its web page, keep the company's.
  bool get kuw1 => canPickSalon;
  /// Light unless the person asks: a company's app must not change its look by itself. KUW1's own follows the phone.
  ThemeMode get mode => ThemeMode.values.asNameMap()[prefs.getString('mode')] ?? (kuw1 ? ThemeMode.system : ThemeMode.light);
  void setMode(ThemeMode m) {
    prefs.setString('mode', m.name);
    notifyListeners();
  }

  int get unseen => notices.where((n) => !seen.contains(n['key'])).length;

  /// Never in the way: without an answer the bell just shows nothing new.
  Future<void> loadNotices() async {
    final who = api.token;
    if (who == null) return;
    try {
      final r = await api.notices();
      if (api.token != who) return;   // signed out, or another company, meanwhile
      notices = r;
      notifyListeners();
    } on ApiError catch (_) {}
  }

  void markSeen() {
    seen = {...seen, for (final n in notices) n['key'] as String};
    if (seen.length > 200) seen = seen.skip(seen.length - 200).toSet();
    prefs.setStringList('notices.seen', [...seen]);
    notifyListeners();
  }

  /// A shop's wording where a salon's would be wrong: `key_shop`, when there is one.
  String t(String key, [Map<String, String> args = const {}]) => tr(lang, biz == 'retail' && strings['ar']!.containsKey('${key}_shop') ? '${key}_shop' : key, args);
  bool get bookable => catalog?.services.isNotEmpty ?? false;
  String get biz => catalog?.businessType ?? 'kids';
  String _tokenKey() => 'token:${api.salonSlug ?? Uri.base.host}';

  Future<void> boot() async {
    booting = true;
    fatal = null;
    notifyListeners();
    if (canPickSalon && api.salonSlug == null) {
      fatal = 'no_salon';
      booting = false;
      notifyListeners();
      return;
    }
    try {
      catalog = await api.catalog();
      api.token = await secrets.read(_tokenKey());
      if (api.token != null) {
        try {
          me = await api.me();
        } on ApiError catch (e) {
          if (e.code != 'auth') rethrow;
          await signOut(notify: false);
        }
      }
    } on ApiError catch (e) {
      fatal = e.code == 'salon_not_found' ? 'no_salon' : (e.code == 'network' ? 'err_network' : 'err_unknown');
    }
    booting = false;
    notifyListeners();
    if (me != null) {
      findNearest();
      loadNotices();
    }
  }

  Future<void> pickSalon(String slug) async {
    api.salonSlug = slug;
    api.token = null;
    me = null;
    notices = [];
    lat = lng = null;
    await boot();
    if (fatal == null) await prefs.setString(salonKey, slug);
  }

  /// Back to the salon screen. The login of the previous salon stays saved under that salon.
  Future<void> leaveSalon() async {
    await prefs.remove(salonKey);
    api.salonSlug = null;
    api.token = null;
    me = null;
    catalog = null;
    notices = [];
    lat = lng = null;
    fatal = 'no_salon';
    notifyListeners();
  }

  Future<void> deleteAccount() async {
    await api.deleteAccount();
    await signOut();
  }

  /// Ask for the location once; the server sorts branches nearest first and marks the recommended one.
  Future<void> findNearest() async {
    if (!locate || lat != null) return;
    try {
      var perm = await Geolocator.checkPermission();
      if (perm == LocationPermission.denied) perm = await Geolocator.requestPermission();
      if (perm == LocationPermission.denied || perm == LocationPermission.deniedForever) {
        locationDenied = true;
        notifyListeners();
        return;
      }
      final pos = await Geolocator.getCurrentPosition(locationSettings: const LocationSettings(accuracy: LocationAccuracy.low, timeLimit: Duration(seconds: 10)));
      // about 1 km: enough to order branches, and all that leaves the phone
      lat = double.parse(pos.latitude.toStringAsFixed(2));
      lng = double.parse(pos.longitude.toStringAsFixed(2));
      catalog = await api.catalog(lat: lat, lng: lng);
      notifyListeners();
    } catch (_) {
      locationDenied = true;
      notifyListeners();
    }
  }

  Future<void> signedIn(String token) async {
    api.token = token;
    await secrets.write(_tokenKey(), token);
    me = await api.me();
    notifyListeners();
    findNearest();
    loadNotices();
  }

  Future<void> refreshMe() async {
    me = await api.me();
    notifyListeners();
  }

  Future<void> signOut({bool notify = true}) async {
    api.token = null;
    me = null;
    notices = [];
    await secrets.delete(_tokenKey());
    if (notify) notifyListeners();
  }

  void toggleLang() {
    lang = lang == 'ar' ? 'en' : 'ar';
    prefs.setString('lang', lang);
    notifyListeners();
    if (me != null) api.saveProfile({'preferred_language': lang}).then((_) {}, onError: (_) {});   // the company's messages follow
  }
}

class QassaApp extends StatefulWidget {
  const QassaApp({super.key, required this.controller});
  final AppController controller;
  @override
  State<QassaApp> createState() => _QassaAppState();
}

class _QassaAppState extends State<QassaApp> {
  @override
  void initState() {
    super.initState();
    widget.controller.boot();
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.controller;
    return ListenableBuilder(
      listenable: c,
      builder: (context, _) => MaterialApp(
        title: c.catalog?.salonName ?? c.t('app_name'),
        debugShowCheckedModeBanner: false,
        locale: Locale(c.lang),
        supportedLocales: const [Locale('ar'), Locale('en')],
        localizationsDelegates: GlobalMaterialLocalizations.delegates,
        theme: themeFor(look(c, Brightness.light), Brightness.light),
        darkTheme: themeFor(look(c, Brightness.dark), Brightness.dark),
        themeMode: c.mode,
        builder: (_, child) => c.kuw1 ? StartOverlay(ground: Colors.white, mark: k.Brand.blue, falcon: Falcon.success, child: child!) : child!,
        home: c.booting
            ? const Scaffold(body: Center(child: CircularProgressIndicator()))
            : c.fatal != null
                ? (c.fatal == 'no_salon' && c.canPickSalon ? SalonScreen(c: c) : FatalScreen(c: c))
                : c.me == null
                    ? LoginScreen(c: c)
                    : Shell(c: c),
      ),
    );
  }
}

Look look(AppController c, Brightness b) => c.kuw1 ? Look.kuw1(b) : Look.company(c.biz, b);

class FatalScreen extends StatelessWidget {
  const FatalScreen({super.key, required this.c});
  final AppController c;
  @override
  Widget build(BuildContext context) {
    final noSalon = c.fatal == 'no_salon';
    return Scaffold(
      body: Center(child: Padding(padding: const EdgeInsets.all(24), child: Column(mainAxisSize: MainAxisSize.min, children: [
        const CompanyMark(biz: 'kids', size: 56),
        const SizedBox(height: 16),
        Text(noSalon ? c.t('no_salon_title') : c.t(c.fatal!), style: title18, textAlign: TextAlign.center),
        if (noSalon) ...[const SizedBox(height: 8), Text(c.t('no_salon_body'), style: TextStyle(color: Look.of(context).muted), textAlign: TextAlign.center)],
        if (!noSalon) ...[const SizedBox(height: 16), OutlinedButton(onPressed: c.boot, child: Text(c.t('retry')))],
        const SizedBox(height: 24),
        Text('${c.t('version')} \u2066${Config.version}\u2069', style: Look.of(context).cap),
      ]))),
    );
  }
}
