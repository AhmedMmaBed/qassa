// App texts in Modern Standard Arabic and English. The language follows the tablet's language until chosen in settings.
import 'dart:ui' as ui;

import 'package:flutter/widgets.dart';
import 'package:shared_preferences/shared_preferences.dart';

final lang = ValueNotifier<String>(ui.PlatformDispatcher.instance.locale.languageCode == 'ar' ? 'ar' : 'en');

Future<void> loadLang() async {
  final v = (await SharedPreferences.getInstance()).getString('lang');
  if (v == 'ar' || v == 'en') lang.value = v!;
}

Future<void> setLang(String v) async {
  lang.value = v;
  (await SharedPreferences.getInstance()).setString('lang', v);
}

bool get isAr => lang.value == 'ar';

const _t = <String, List<String>>{
  // key: [Arabic, English]
  'enterSalon': ['أدخل عنوان الصالون كما يظهر في المتصفح', 'Enter the salon address as it appears in the browser'],
  'login': ['دخول', 'Continue'],
  'noPrinter': ['لا توجد طابعة متصلة، افتح الإعدادات', 'No printer is set up. Open the settings'],
  'printFailed': ['تعذّرت الطباعة', 'Printing failed'],
  'settings': ['الإعدادات', 'Settings'],
  'printer': ['الطابعة', 'Printer'],
  'link': ['طريقة الاتصال', 'Connection'],
  'bluetooth': ['بلوتوث', 'Bluetooth'],
  'network': ['شبكة WiFi/LAN', 'WiFi/LAN network'],
  'ip': ['عنوان الطابعة (IP)', 'Printer address (IP)'],
  'ipHelp': ['اطبع صفحة الإعدادات من الطابعة نفسها لمعرفة عنوان IP. المنفذ الافتراضي 9100.',
      "Print the printer's own settings page to find its IP address. The default port is 9100."],
  'search': ['البحث عن الطابعات', 'Find printers'],
  'btOff': ['يرجى تشغيل البلوتوث أولاً', 'Please turn Bluetooth on first'],
  'pairFirst': ['يرجى إقران الطابعة من إعدادات البلوتوث في الجهاز أولاً', "Pair the printer in the tablet's Bluetooth settings first"],
  'noBt': ['لم يُعثر على طابعات بلوتوث', 'No Bluetooth printers found'],
  'noUsb': ['لم يُعثر على طابعة USB متصلة', 'No USB printer connected'],
  'saved': ['تم الحفظ', 'Saved'],
  'savedPrinter': ['الطابعة المحفوظة', 'Saved printer'],
  'printed': ['تمت الطباعة ✓', 'Printed ✓'],
  'paper': ['عرض الورق', 'Paper width'],
  'mm80': ['80 مم', '80 mm'],
  'mm58': ['58 مم', '58 mm'],
  'cut': ['قص الورق بعد الطباعة', 'Cut the paper after printing'],
  'saveTest': ['حفظ وطباعة صفحة تجريبية', 'Save and print a test page'],
  'save': ['حفظ', 'Save'],
  'salon': ['الصالون', 'Salon'],
  'changeSalon': ['تغيير الصالون', 'Change salon'],
  'language': ['اللغة', 'Language'],
};

String tr(String key) => (_t[key] ?? [key, key])[isAr ? 0 : 1];
