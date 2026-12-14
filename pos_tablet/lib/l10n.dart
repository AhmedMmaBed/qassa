// App texts in Modern Standard Arabic and English. The language follows the tablet's language until chosen in settings.
import 'dart:ui' as ui;

import 'errors_gen.dart';
import 'package:flutter/widgets.dart';
import 'package:shared_preferences/shared_preferences.dart';

final lang = ValueNotifier<String>(ui.PlatformDispatcher.instance.locale.languageCode == 'en' ? 'en' : 'ar');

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
  'enterSalon': ['أدخل عنوان الصالون', 'Enter the salon address'],
  'continue': ['متابعة', 'Continue'],
  'login': ['تسجيل الدخول', 'Sign in'],
  'emailOrPhone': ['البريد الإلكتروني أو رقم الجوال', 'Email or mobile number'],
  'password': ['كلمة المرور', 'Password'],
  'mfaTitle': ['رمز التحقق', 'Verification code'],
  'mfaHelp': ['أدخل الرمز المكوّن من 6 أرقام', 'Enter the 6-digit code'],
  'mfaWhatsApp': ['أرسل الرمز عبر واتساب', 'Send the code on WhatsApp'],
  'mfaSetupWeb': ['يجب تفعيل التحقق بخطوتين من لوحة التحكم في المتصفح أولاً.', 'Set up two-step verification in the web dashboard first.'],
  'verify': ['تحقق', 'Verify'],
  'logout': ['تسجيل الخروج', 'Sign out'],
  'pos': ['الكاشير', 'Till'],
  'shift': ['الوردية', 'Shift'],
  'invoices': ['الفواتير', 'Invoices'],
  'settings': ['الإعدادات', 'Settings'],
  'all': ['الكل', 'All'],
  'products': ['المنتجات', 'Products'],
  'search': ['بحث', 'Search'],
  'invoice': ['الفاتورة', 'Invoice'],
  'upToDate': ['التطبيق محدَّث.', 'The app is up to date.'],
  'updateTitle': ['يتوفر تحديث', 'Update available'],
  'updateBody': ['توجد نسخة أحدث من التطبيق. نزّلها وثبّتها فوق النسخة الحالية.', 'A newer version is available. Download it and install it over this one.'],
  'pinChoose': ['اختر رمز دخول من 4 أرقام', 'Choose a 4-digit PIN'],
  'pinRepeat': ['أعد إدخال الرمز', 'Enter the PIN again'],
  'pinEnter': ['أدخل رمز الدخول', 'Enter your PIN'],
  'pinMismatch': ['الرمزان غير متطابقين، حاول مجددًا.', 'The PINs do not match. Try again.'],
  'pinWrong': ['رمز غير صحيح.', 'Wrong PIN.'],
  'pinForgot': ['نسيت الرمز؟ سجّل الدخول بالبريد', 'Forgot PIN? Sign in with email'],
  'lock': ['قفل', 'Lock'],
  'savedOffline': ['محفوظة على الجهاز', 'saved on this tablet'],
  'offlineBanner': ['بدون إنترنت — الفواتير تُحفظ على الجهاز وتُرسل عند عودة الاتصال', 'Offline — sales are kept on this tablet and sent when the connection returns'],
  'pendingN': ['فواتير بانتظار الإرسال', 'sales waiting to be sent'],
  'sendNow': ['إرسال الآن', 'Send now'],
  'pinPickStaff': ['اختر اسمك', 'Choose your name'],
  'pinSetup': ['رمز الدخول السريع', 'Quick PIN'],
  'pinSaved': ['حُفظ رمزك. يمكنك الدخول به من هذا الجهاز.', 'Your PIN is saved. You can sign in with it on this tablet.'],
  'pinLocked': ['أخطأت الرمز عدة مرات. حاول بعد 5 دقائق.', 'Too many wrong tries. Try again in 5 minutes.'],
  'signInEmail': ['الدخول بالبريد أو الهاتف', 'Sign in with email or phone'],
  'switchUser': ['تبديل الموظف', 'Switch user'],
  'whatsapp': ['واتساب', 'WhatsApp'],
  'mobile': ['رقم الجوال', 'Mobile number'],
  'send': ['إرسال', 'Send'],
  'whatsappMissing': ['تعذّر فتح واتساب على هذا الجهاز.', 'Could not open WhatsApp on this tablet.'],
  'later': ['لاحقًا', 'Later'],
  'updateNow': ['تحديث الآن', 'Update now'],
  'updateFailed': ['تعذّر التحقق من التحديثات.', 'Could not check for updates.'],
  'checkUpdate': ['التحقق من التحديثات', 'Check for updates'],
  'clear': ['تفريغ', 'Clear'],
  'customer': ['العميل (اختياري)', 'Customer (optional)'],
  'customerSearch': ['ابحث بالاسم أو الجوال', 'Search by name or mobile'],
  'newCustomer': ['عميل جديد', 'New customer'],
  'fullName': ['الاسم', 'Name'],
  'phone': ['الجوال', 'Mobile'],
  'add': ['إضافة', 'Add'],
  'tapToAdd': ['اضغط على خدمة لإضافتها', 'Tap a service to add it'],
  'staff': ['الموظف', 'Staff'],
  'staffAll': ['الموظف لكل خدمات الفاتورة', 'Staff for all services'],
  'enterPrice': ['أدخل السعر', 'Enter price'],
  'openPrice': ['سعر مفتوح', 'Open price'],
  'discount': ['الخصم', 'Discount'],
  'subtotal': ['الإجمالي قبل الخصم', 'Subtotal'],
  'total': ['المطلوب', 'Total'],
  'tip': ['بقشيش', 'Tip'],
  'coupon': ['كود الخصم', 'Coupon'],
  'payBy': ['طريقة الدفع', 'Payment'],
  'm_cash': ['نقدي', 'Cash'],
  'm_knet': ['كي نت', 'KNET'],
  'm_transfer': ['تحويل', 'Transfer'],
  'm_online': ['أونلاين', 'Online'],
  'm_deposit': ['عربون', 'Deposit'],
  'm_split': ['نقدي + كي نت', 'Cash + KNET'],
  'm_credit': ['آجل', 'Credit'],
  'tendered': ['المدفوع نقداً', 'Cash received'],
  'change': ['الباقي للعميل', 'Change'],
  'cashPart': ['نقدي', 'Cash'],
  'knetPart': ['كي نت', 'KNET'],
  'approval': ['رقم الموافقة من جهاز كي نت', 'KNET approval code'],
  'transferRef': ['مرجع التحويل', 'Transfer reference'],
  'payNow': ['المدفوع الآن (اختياري)', 'Paid now (optional)'],
  'checkout': ['تحصيل وطباعة الإيصال', 'Charge and print receipt'],
  'shiftClosed': ['الوردية مغلقة — لا يمكن البيع حتى تُفتح الوردية.', 'The shift is closed — no sales until it is opened.'],
  'openShift': ['فتح الوردية', 'Open shift'],
  'closeShift': ['إقفال الوردية', 'Close shift'],
  'float': ['العهدة', 'Opening float'],
  'floatHelp': ['النقد الموجود في الدرج عند البدء', 'Cash in the drawer at the start'],
  'expected': ['المتوقع في الدرج', 'Expected in drawer'],
  'counted': ['الفعلي (بعد العدّ)', 'Counted'],
  'variance': ['الفرق', 'Difference'],
  'countHelp': ['عدّ كل فئة في الدرج واكتب عددها.', 'Count each note and coin in the drawer.'],
  'noCashToCount': ['لم يدخل الدرجَ نقد في هذه الوردية، فلا حاجة إلى العدّ.', 'No cash went into the drawer this shift; nothing to count.'],
  'openedAt': ['فُتحت', 'Opened'],
  'shiftOpen': ['الوردية مفتوحة', 'Shift open'],
  'shiftReport': ['تقرير الوردية', 'Shift report'],
  'printReport': ['طباعة التقرير', 'Print report'],
  'sales': ['إجمالي المبيعات', 'Total sales'],
  'invoicesN': ['عدد الفواتير', 'Invoices'],
  'transactions': ['عدد العمليات', 'Transactions'],
  'returns': ['مرتجعات', 'Returns'],
  'byMethod': ['حسب طريقة الدفع', 'By payment method'],
  'staffSales': ['مبيعات الموظفين', 'Sales by staff'],
  'salesN': ['بيعة', 'sales'],
  'split': ['مقسّم', 'Split'],
  'credit': ['آجل', 'Credit'],
  'printedAt': ['طُبع', 'Printed'],
  'refund': ['استرداد', 'Refund'],
  'balance': ['المتبقي', 'Balance'],
  'cr': ['س.ت', 'CR'],
  'thanks': ['شكراً لزيارتكم', 'Thank you for your visit'],
  'print': ['طباعة', 'Print'],
  'done': ['تم', 'Done'],
  'cancel': ['إلغاء', 'Cancel'],
  'save': ['حفظ', 'Save'],
  'today': ['اليوم', 'Today'],
  'empty': ['لا توجد بيانات', 'Nothing here'],
  'paid': ['مدفوعة', 'Paid'],
  'unpaid': ['غير مدفوعة', 'Unpaid'],
  'retry': ['إعادة المحاولة', 'Retry'],
  'saleDone': ['تم البيع', 'Sale completed'],
  'branch': ['الفرع', 'Branch'],
  'noPrinter': ['لا توجد طابعة متصلة، افتح الإعدادات', 'No printer is set up. Open the settings'],
  'printFailed': ['تعذّرت الطباعة', 'Printing failed'],
  'printer': ['الطابعة', 'Printer'],
  'link': ['طريقة الاتصال', 'Connection'],
  'bluetooth': ['بلوتوث', 'Bluetooth'],
  'network': ['شبكة WiFi/LAN', 'WiFi/LAN network'],
  'ip': ['عنوان الطابعة (IP)', 'Printer address (IP)'],
  'ipHelp': ['اطبع صفحة الإعدادات من الطابعة نفسها لمعرفة عنوان IP. المنفذ الافتراضي 9100.',
      "Print the printer's own settings page to find its IP address. The default port is 9100."],
  'searchPrinters': ['البحث عن الطابعات', 'Find printers'],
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
  'salon': ['الصالون', 'Salon'],
  'changeSalon': ['تغيير الصالون', 'Change salon'],
  'language': ['اللغة', 'Language'],
  'autoPrint': ['طباعة الإيصال تلقائياً بعد البيع', 'Print the receipt automatically after a sale'],
};

String tr(String key) => (_t[key] ?? [key, key])[isAr ? 0 : 1];

/// Server error codes in the user's language (the common ones at the till; others show the code).
const _errors = <String, List<String>>{
  'network': ['تعذّر الاتصال بالخادم. تحقق من الإنترنت.', 'Cannot reach the server. Check the internet.'],
  'invalid_credentials': ['البريد/الجوال أو كلمة المرور غير صحيحة', 'Wrong email/mobile or password'],
  'no_open_session': ['الوردية مغلقة — افتح الوردية أولاً', 'The shift is closed — open it first'],
  'price_required': ['أدخل سعر الخدمة أو المنتج', 'Enter the price'],
  'payment_reference_required': ['أدخل رقم الموافقة أو المرجع', 'Enter the approval code or reference'],
  'stock_insufficient': ['الكمية غير متوفرة في المخزون', 'Not enough stock'],
  'credit_sale_forbidden': ['ليست لديك صلاحية البيع الآجل', 'You may not sell on credit'],
  'otp_invalid': ['الرمز غير صحيح', 'Wrong code'],
  'count_required': ['اكتب عدد النقود في الدرج', 'Enter the cash count'],
  'forbidden': ['ليست لديك صلاحية لهذا', 'You do not have permission for this'],
  'phone_invalid': ['رقم الجوال غير صحيح', 'Invalid mobile number'],
};

String errText(Object e) {
  final code = e is Exception ? e.toString() : '$e';
  final m = _errors[code] ?? serverErrors[code];
  if (m != null) return m[isAr ? 0 : 1];
  // never show a bare code: fall back to a plain sentence
  return isAr ? 'تعذّرت العملية. حاول مرة أخرى.' : 'That did not work. Please try again.';
}
