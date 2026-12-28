// App texts in Modern Standard Arabic and English. The language follows the device until it is chosen in the settings.
import 'dart:ui' as ui;

import 'package:flutter/widgets.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'errors_gen.dart';

final lang = ValueNotifier<String>(ui.PlatformDispatcher.instance.locale.languageCode == 'en' ? 'en' : 'ar');
bool get isAr => lang.value == 'ar';

Future<void> loadLang() async {
  final v = (await SharedPreferences.getInstance()).getString('lang');
  if (v == 'ar' || v == 'en') lang.value = v!;
}

Future<void> setLang(String v) async {
  lang.value = v;
  await (await SharedPreferences.getInstance()).setString('lang', v);
}

/// The name of a product, branch… in the language in use; the other one when it was never written.
String nameOf(J? row, [String key = 'name']) {
  final ar = '${row?['${key}_ar'] ?? row?[key] ?? ''}', en = '${row?['${key}_en'] ?? ''}';
  return isAr || en.isEmpty ? (ar.isEmpty ? en : ar) : en;
}

/// Arabic-Indic digits as 0–9.
String latin(String s) => s.replaceAllMapped(RegExp('[٠-٩۰-۹]'), (m) {
      final c = m[0]!.codeUnitAt(0);
      return String.fromCharCode(48 + c - (c >= 0x6f0 ? 0x6f0 : 0x660));
    });

/// "2026-12-23T18:05:00Z" → 23/12 21:05 in Kuwait, wherever the device's own clock is set.
String when(dynamic iso) {
  final d = DateTime.tryParse('${iso ?? ''}')?.toUtc().add(const Duration(hours: 3));
  if (d == null) return '';
  String two(int n) => '$n'.padLeft(2, '0');
  return '\u2066${two(d.day)}/${two(d.month)} ${two(d.hour)}:${two(d.minute)}\u2069'; // reads left to right inside Arabic too
}

const _t = <String, List<String>>{
  // signing in
  'address': ['عنوان الشركة على KUW1', 'Your company’s KUW1 address'],
  'addressHint': ['مثال: store.example.com', 'For example: store.example.com'],
  'continue': ['متابعة', 'Continue'],
  'login': ['تسجيل الدخول', 'Sign in'],
  'emailOrPhone': ['البريد الإلكتروني أو رقم الجوال', 'Email or mobile number'],
  'password': ['كلمة المرور', 'Password'],
  'mfaTitle': ['رمز التحقق', 'Verification code'],
  'mfaHelp': ['أدخل الرمز المكوّن من 6 أرقام', 'Enter the 6-digit code'],
  'mfaWhatsApp': ['أرسل الرمز عبر واتساب', 'Send the code on WhatsApp'],
  'mfaSetupWeb': ['فعّل التحقق بخطوتين من لوحة التحكم في المتصفح أولاً.', 'Set up two-step verification in the web dashboard first.'],
  'verify': ['تحقق', 'Verify'],
  'changeAddress': ['تغيير العنوان', 'Change the address'],
  'chooseCompany': ['اختر الشركة', 'Choose the company'],
  'noAccess': ['لا توجد لك صلاحية لاستخدام هذا التطبيق في هذه الشركة. اطلب من المدير تفعيل «أجهزة PDA» أو «تطبيق الإدارة».', 'You have no access to this app in this company. Ask your manager to switch on “PDA access” or “Management app”.'],
  'noBranch': ['لا يوجد فرع مسموح لك العمل فيه.', 'There is no branch you may work in.'],
  'logout': ['تسجيل الخروج', 'Sign out'],
  'logoutLeft': ['ما زالت على الجهاز حركات لم تُرسل ({n}). تبقى محفوظة ولا تُرسل إلا بعد أن تسجّل أنت الدخول من جديد. هل تريد الخروج؟', '{n} entries on this device have not been sent. They stay here and are sent only after you sign in again. Sign out?'],
  // general
  'work': ['المخزن', 'Stock'],
  'manage': ['الإدارة', 'Manage'],
  'approvals': ['الموافقات', 'Approvals'],
  'history': ['السجل', 'History'],
  'settings': ['الإعدادات', 'Settings'],
  'branch': ['الفرع', 'Branch'],
  'place': ['المكان', 'Place'],
  'floor': ['صالة البيع', 'Shop floor'],
  'cancel': ['إلغاء', 'Cancel'],
  'close': ['إغلاق', 'Close'],
  'confirm': ['تأكيد', 'Confirm'],
  'yes': ['نعم', 'Yes'],
  'retry': ['إعادة المحاولة', 'Retry'],
  'empty': ['لا توجد بيانات', 'Nothing here'],
  'more': ['المزيد', 'More'],
  'note': ['ملاحظة', 'Note'],
  'reason': ['السبب', 'Reason'],
  'qty': ['الكمية', 'Quantity'],
  'product': ['المنتج', 'Product'],
  'price': ['السعر', 'Price'],
  'total': ['الإجمالي', 'Total'],
  'saved': ['تم الحفظ', 'Saved'],
  'savedN': ['تم · {n}', 'Done · {n}'],
  'savedLater': ['حُفظت على الجهاز وتُرسل عند عودة الاتصال', 'Kept on this device; it is sent when the connection returns'],
  'offlineBanner': ['بدون اتصال: تُحفظ الحركات على الجهاز وتُرسل لاحقاً', 'No connection: movements are kept here and sent later'],
  'holdsDoc': ['سُجّلت هذه الخطوة على الجهاز وتنتظر الإرسال. راجع السجل.', 'This step is on the device, waiting to be sent. See the history.'],
  'waitingN': ['بانتظار الإرسال: {n}', 'Waiting to be sent: {n}'],
  'failedN': ['حركات رفضها الخادم وتحتاج قراراً: {n}', 'Refused by the server, needs a decision: {n}'],
  'training': ['وضع التدريب', 'Training mode'],
  'leaveForm': ['لديك إدخالات لم تُحفظ. هل تريد الخروج؟', 'You have entries that are not saved. Leave?'],
  // scanning
  'scanOrSearch': ['امسح الباركود أو اكتب الاسم', 'Scan a barcode or type a name'],
  'camera': ['الكاميرا', 'Camera'],
  'cameraFailed': ['تعذّر تشغيل الكاميرا. اسمح بها من إعدادات الجهاز.', 'The camera could not be used. Allow it in the device settings.'],
  'torch': ['الإضاءة', 'Light'],
  'notFound': ['لا يوجد منتج بهذا الرمز: {c}', 'No product has this code: {c}'],
  'scanSerial': ['امسح الأرقام التسلسلية للقطع', 'Now scan the serial numbers'],
  'notInList': ['هذا المنتج ليس في هذا المستند', 'This product is not on this document'],
  'serialTwice': ['هذا الرقم أُضيف بالفعل', 'This number was already added'],
  // modules
  'lookup': ['استعلام عن منتج', 'Product lookup'],
  'receive': ['استلام بضاعة', 'Receive goods'],
  'counts': ['الجرد', 'Stock counts'],
  'transfers': ['التحويلات', 'Transfers'],
  'relocate': ['نقل داخل الفرع', 'Move within the branch'],
  'damaged': ['تالف ومفقود', 'Damaged and missing'],
  'expiry': ['الصلاحية والتشغيلات', 'Expiry and batches'],
  'serials': ['الأرقام التسلسلية', 'Serial numbers'],
  'labels': ['طباعة الملصقات', 'Print labels'],
  'tasks': ['مهامي', 'My tasks'],
  // product
  'onShelf': ['في الصالة', 'On the floor'],
  'inStore': ['في المخازن', 'In the warehouses'],
  'whereItIs': ['أماكن وجوده', 'Where it is'],
  'available': ['متاح {n}', '{n} available'],
  'batches': ['التشغيلات', 'Batches'],
  'expires': ['تنتهي {d}', 'Expires {d}'],
  'daysLeft': ['باقي {n} يوم', '{n} days left'],
  'expiredAgo': ['انتهت منذ {n} يوم', 'Expired {n} days ago'],
  'offlineCopy': ['من النسخة المحفوظة على الجهاز ({d})', 'From the copy on this device ({d})'],
  // receiving
  'noOrder': ['استلام بدون أمر شراء', 'Receive without an order'],
  'leftN': ['المتبقي {n}', '{n} left'],
  'orderedN': ['المطلوب {n}', '{n} ordered'],
  'late': ['متأخر', 'Late'],
  'supplier': ['المورد', 'Supplier'],
  'supplierRef': ['رقم فاتورة المورد (اختياري)', 'Supplier’s invoice number (optional)'],
  'unitCost': ['تكلفة الوحدة', 'Unit cost'],
  'receiveInto': ['يُستلم في: {p}', 'Received into: {p}'],
  'allArrived': ['وصل كل المتبقي', 'Everything arrived'],
  'confirmReceive': ['تأكيد الاستلام', 'Confirm receipt'],
  'overOrdered': ['أكثر من المتبقي في الأمر', 'More than is left on the order'],
  'batchNo': ['رقم التشغيلة', 'Batch number'],
  'expiryDate': ['تاريخ الانتهاء', 'Expiry date'],
  'batchMissing': ['أدخل رقم التشغيلة وتاريخ الانتهاء', 'Enter the batch number and expiry date'],
  'addBatch': ['تشغيلة أخرى', 'Another batch'],
  // counting
  'newCount': ['جرد جديد', 'New count'],
  'countFull': ['كل المنتجات في هذا المكان', 'Everything in this place'],
  'countCycle': ['عيّنة من المنتجات (50)', 'A sample of products (50)'],
  'countedOf': ['تم جرد {a} من {b}', '{a} of {b} counted'],
  'eachScan': ['كل مسح يضيف', 'Each scan adds'],
  'sendCount': ['إنهاء الجرد وإرساله للمراجعة', 'Finish and send for review'],
  'sendCountAsk': ['بعد الإرسال لا يمكن إضافة كميات. هل انتهى العد؟', 'Nothing can be added after this. Is the counting finished?'],
  'scansWaiting': ['عمليات مسح لم تُرسل بعد: {n}', 'Scans not sent yet: {n}'],
  'scanRefused': ['لم تُحسب: {c} — {e}', 'Not counted: {c}. {e}'],
  'lastScans': ['آخر ما جُرد', 'Last counted'],
  'st_counting': ['جارٍ العد', 'Counting'],
  'st_review': ['للمراجعة', 'In review'],
  // transfers
  'newTransfer': ['طلب تحويل', 'Request a transfer'],
  'from': ['من', 'From'],
  'to': ['إلى', 'To'],
  'st_requested': ['بانتظار الموافقة', 'Waiting for approval'],
  'st_approved': ['جاهز للشحن', 'Ready to send'],
  'st_sent': ['في الطريق', 'On the way'],
  'st_done': ['تم', 'Done'],
  'st_cancelled': ['ملغى', 'Cancelled'],
  'dispatch': ['شحن البضاعة', 'Send the goods'],
  'takeIn': ['استلام التحويل', 'Take the goods in'],
  'everything': ['الكل كما هو', 'All of it'],
  'shortWarn': ['الكمية أقل من المُرسل: يذهب الفرق للمراجعة', 'Less than was sent: the difference goes to review'],
  'awayPlace': ['هذه الخطوة ليست من مكانك', 'This step is not yours to do'],
  'otherPlace': ['المكان الآخر', 'The other place'],
  // write-off
  'cause_damaged': ['تالف', 'Damaged'],
  'cause_expired': ['منتهي الصلاحية', 'Expired'],
  'cause_shrinkage': ['مفقود', 'Missing'],
  'cause_consumed': ['استهلاك داخلي', 'Used in the shop'],
  'writeOff': ['خصم من المخزون', 'Take out of stock'],
  'writeOffAsk': ['يُخصم {q} من {p} نهائياً من {w}. هل أنت متأكد؟', '{q} of {p} will leave the stock of {w} for good. Are you sure?'],
  'takenFrom': ['من: {p}', 'From: {p}'],
  'anyBatch': ['الأقرب انتهاءً', 'The first to expire'],
  // expiry, serials
  'expired': ['منتهية', 'Expired'],
  'near': ['تنتهي خلال 30 يوماً', 'Within 30 days'],
  'inStock': ['بالمخزون', 'In stock'],
  'held': ['موقوفة', 'On hold'],
  'findBatch': ['رقم التشغيلة أو اسم المنتج', 'Batch number or product'],
  'findSerial': ['امسح أو اكتب الرقم التسلسلي', 'Scan or type a serial number'],
  's_in_stock': ['بالمخزون', 'In stock'],
  's_sold': ['مباع', 'Sold'],
  's_out': ['خارج المخزون', 'Out of stock'],
  'warrantyUntil': ['الضمان حتى {d}', 'Warranty until {d}'],
  'warrantyOver': ['انتهى الضمان {d}', 'Warranty ended {d}'],
  'movesTitle': ['الحركات', 'Movements'],
  // tasks
  'task_count': ['جرد', 'Count'],
  'task_receive': ['استلام', 'Receiving'],
  'task_transfer': ['تحويل', 'Transfer'],
  'task_expiry': ['صلاحية', 'Expiry'],
  'task_shelf': ['ترتيب الرف', 'Shelf work'],
  'task_other': ['أخرى', 'Other'],
  'dueOn': ['حتى {d}', 'Due {d}'],
  'openDoc': ['فتح {n}', 'Open {n}'],
  'finish': ['تم التنفيذ', 'Done'],
  'noTasks': ['لا توجد مهام مفتوحة لك', 'You have no open tasks'],
  // history
  'device': ['من هذا الجهاز', 'From this device'],
  'mine': ['كل حركاتي', 'All my movements'],
  'sendNow': ['إرسال الآن', 'Send now'],
  'discard': ['حذف نهائياً', 'Delete for good'],
  'discardAsk': ['لن تُسجّل هذه الحركة في المخزون أبداً. هل تريد حذفها؟', 'This movement will never reach the stock. Delete it?'],
  'othersLeft': ['على الجهاز {n} حركة لمستخدم آخر تنتظر دخوله', '{n} entries of another person wait here for them to sign in'],
  'k_receipt': ['استلام', 'Receipt'],
  'k_sale': ['بيع', 'Sale'],
  'k_return': ['مرتجع', 'Return'],
  'k_adjust': ['تسوية', 'Adjustment'],
  'k_consume': ['استهلاك', 'Consumption'],
  'k_transfer': ['تحويل', 'Transfer'],
  'k_damage': ['تالف', 'Damage'],
  'k_expiry': ['انتهاء صلاحية', 'Expiry'],
  'k_supplier': ['مرتجع مورد', 'Supplier return'],
  // settings
  'language': ['اللغة', 'Language'],
  'scanner': ['قارئ الجهاز', 'Built-in scanner'],
  'scannerNone': ['بدون (كاميرا أو قارئ يكتب كلوحة مفاتيح)', 'None (camera, or a scanner that types)'],
  'scannerOther': ['جهاز آخر', 'Another device'],
  'scannerHelp': ['اضبط الجهاز ليرسل القراءة كبث (Intent broadcast) بالاسم التالي:', 'Set the device to send scans as an intent broadcast with this action:'],
  'scannerAction': ['اسم البث (action)', 'Broadcast action'],
  'scannerExtra': ['حقل الباركود (extra)', 'Field with the barcode (extra)'],
  'scannerTest': ['امسح أي باركود للتجربة', 'Scan any barcode to try it'],
  'products': ['المنتجات على الجهاز', 'Products on this device'],
  'productsN': ['{n} منتج · {d}', '{n} products · {d}'],
  'refresh': ['تحديث', 'Refresh'],
  'version': ['الإصدار', 'Version'],
  // labels
  'printer': ['طابعة الملصقات', 'Label printer'],
  'printerIp': ['عنوان الطابعة على الشبكة (IP)', 'Printer’s network address (IP)'],
  'labelSize': ['مقاس الملصق (مم)', 'Label size (mm)'],
  'copies': ['عدد النسخ', 'Copies'],
  'print': ['طباعة', 'Print'],
  'printed': ['أُرسلت للطابعة', 'Sent to the printer'],
  'noPrinter': ['أدخل عنوان الطابعة من الإعدادات أولاً', 'Set the printer’s address in the settings first'],
  'noPrice': ['لا يوجد سعر بيع لهذا المنتج', 'This product has no selling price'],
  // management
  'today': ['اليوم', 'Today'],
  'netSales': ['صافي المبيعات', 'Net sales'],
  'invoices': ['الفواتير', 'Invoices'],
  'average': ['متوسط الفاتورة', 'Average invoice'],
  'returns': ['المرتجعات', 'Returns'],
  'vsBefore': ['عن اليوم السابق', 'against the day before'],
  'vsWeek': ['عن نفس اليوم الأسبوع الماضي', 'against the same day last week'],
  'noCompare': ['لا مبيعات للمقارنة', 'nothing to compare with'],
  'branches': ['الفروع', 'Branches'],
  'allBranches': ['كل الفروع', 'All branches'],
  'payments': ['طرق الدفع', 'How it was paid'],
  'topItems': ['الأكثر مبيعاً', 'Best sellers'],
  'shifts': ['الورديات المفتوحة', 'Open shifts'],
  'noShifts': ['لا توجد وردية مفتوحة', 'No shift is open'],
  'inDrawer': ['في الدرج {n}', '{n} in the drawer'],
  'since': ['منذ {d}', 'since {d}'],
  'alerts': ['تحتاج انتباهك', 'Needs attention'],
  'allGood': ['لا توجد تنبيهات', 'No alerts'],
  'a_out': ['منتجات نفدت: {n}', 'Out of stock: {n}'],
  'a_low': ['وصلت حد إعادة الطلب: {n}', 'At the reorder level: {n}'],
  'a_expired': ['تشغيلات منتهية: {n}', 'Expired batches: {n}'],
  'a_near': ['تنتهي خلال 30 يوماً: {n}', 'Expiring within 30 days: {n}'],
  'a_approvals': ['بانتظار قرارك: {n}', 'Waiting for your decision: {n}'],
  'a_overdue': ['مستحق للموردين ومتأخر: {n}', 'Overdue to suppliers: {n}'],
  'customers': ['العملاء', 'Customers'],
  'boughtN': ['اشتروا اليوم', 'Bought that day'],
  'newN': ['عملاء جدد', 'New customers'],
  'debts': ['المديونيات', 'Balances'],
  'weOwe': ['مستحق للموردين', 'Owed to suppliers'],
  'theyOwe': ['مستحق على العملاء', 'Owed by customers'],
  'profitDay': ['ربح اليوم في الدفاتر', 'The day’s profit in the books'],
  'revenue': ['الإيرادات', 'Revenue'],
  'costs': ['التكاليف والمصروفات', 'Costs and expenses'],
  'netProfit': ['صافي الربح', 'Net profit'],
  'suppliersOwed': ['أرصدة الموردين', 'Supplier balances'],
  'overdueN': ['متأخر {n}', '{n} overdue'],
  'm_cash': ['نقدي', 'Cash'],
  'm_knet': ['كي نت', 'KNET'],
  'm_transfer': ['تحويل', 'Transfer'],
  'm_online': ['أونلاين', 'Online'],
  'm_deposit': ['عربون', 'Deposit'],
  'm_store': ['رصيد العميل', 'Store credit'],
  'm_gift': ['كارت هدية', 'Gift card'],
  // workspaces
  'workspace': ['مساحة العمل', 'Workspace'],
  'ws_owner': ['المالك', 'Owner'],
  'ws_manager': ['إدارة اليوم', 'Daily management'],
  'ws_accounting': ['الحسابات', 'Accounting'],
  'ws_inventory': ['المخزن', 'Stock'],
  'ws_all': ['كل الأقسام', 'Everything'],
  'suppliers_owed': ['الموردون', 'Suppliers'],
  'shiftsTab': ['الورديات', 'Shifts'],
  // the day
  'days7': ['آخر 7 أيام', 'Last 7 days'],
  'days30': ['آخر 30 يوماً', 'Last 30 days'],
  'vsPeriod': ['عن الفترة السابقة بنفس الطول', 'against the period before it'],
  'boughtPeriod': ['اشتروا في الفترة', 'Bought in this period'],
  'profitPeriod': ['ربح الفترة في الدفاتر', 'The period’s profit in the books'],
  'updatedAt': ['آخر تحديث {d}', 'Updated {d}'],
  // notifications
  'notices': ['الإشعارات', 'Notifications'],
  'noNotices': ['لا توجد إشعارات', 'No notifications'],
  'readAll': ['تعليم الكل كمقروء', 'Mark all as read'],
  'settledTag': ['انتهى', 'Settled'],
  'noticeKinds': ['ما الذي تريد أن يصلك؟', 'What do you want to be told?'],
  'pushOff': ['تظهر الإشعارات داخل التطبيق فقط حالياً.', 'Notifications show only inside the app for now.'],
  'n_approval.request': ['طلب شراء ينتظر الموافقة', 'A purchase request waits for approval'],
  'n_approval.order': ['أمر شراء ينتظر الموافقة', 'A purchase order waits for approval'],
  'n_approval.transfer': ['تحويل مخزون ينتظر الموافقة', 'A stock transfer waits for approval'],
  'n_approval.count': ['جرد ينتظر الموافقة', 'A stock count waits for approval'],
  'n_approval.drawer': ['وردية أُغلقت بفرق', 'A shift closed with a difference'],
  'n_task.mine': ['مهمة جديدة لك', 'A new task for you'],
  'n_stock.low': ['منتجات وصلت إلى حد إعادة الطلب', 'Products at their reorder level'],
  'n_day.summary': ['ملخص اليوم السابق جاهز', 'The day’s summary is ready'],
  // devices, look, version
  'devices': ['الأجهزة المسجَّلة بحسابك', 'Devices signed in to your account'],
  'devicesNote': ['هنا أجهزة التطبيق فقط. لإنهاء الدخول من المتصفحات أيضاً غيّر كلمة المرور.', 'Only devices with the app are here. To sign browsers out too, change your password.'],
  'thisDevice': ['هذا الجهاز', 'This device'],
  'signedOutTag': ['خرج', 'Signed out'],
  'lastSeen': ['آخر استخدام {d}', 'Last used {d}'],
  'signOutThere': ['تسجيل خروجه', 'Sign it out'],
  'signOutAsk': ['يخرج هذا الجهاز من حسابك فوراً. ما لم يُرسل منه يبقى محفوظاً عليه.', 'That device is signed out at once. What it has not sent stays on it.'],
  'signOutOthers': ['خروج كل الأجهزة الأخرى', 'Sign out all the others'],
  'phone': ['جهاز', 'Device'],
  'look': ['المظهر', 'Appearance'],
  'look_system': ['حسب الجهاز', 'As the device'],
  'look_light': ['فاتح', 'Light'],
  'look_dark': ['داكن', 'Dark'],
  'oldVersion': ['هذه النسخة من التطبيق لم تعد مدعومة. حدّث التطبيق لتكمل. ما لم يُرسل يبقى محفوظاً على الجهاز.', 'This version of the app is no longer supported. Update it to go on. What was not sent stays on the device.'],
  // approvals
  'ap_request': ['طلب شراء', 'Purchase request'],
  'ap_order': ['أمر شراء', 'Purchase order'],
  'ap_transfer': ['تحويل مخزون', 'Stock transfer'],
  'ap_count': ['فروق جرد', 'Count differences'],
  'ap_drawer': ['فرق درج', 'Drawer difference'],
  'itemsN': ['عدد الأصناف: {n}', 'Items: {n}'],
  'approve': ['موافقة', 'Approve'],
  'reject': ['رفض', 'Reject'],
  'sendBack': ['إعادة للتعديل', 'Send back'],
  'recount': ['إعادة عد الفروق', 'Recount the differences'],
  'approveAsk': ['موافقة على {n}؟', 'Approve {n}?'],
  'approveCountAsk': ['تُعدَّل أرصدة المخزون وقيوده حسب العد. الأصناف التي لم تُعد تبقى كما هي. موافقة؟', 'Stock and ledger are corrected to the count. Lines nobody counted stay as they are. Approve?'],
  'ownDoc': ['أنت من كتب هذا المستند', 'You wrote this one yourself'],
  'nothingWaits': ['لا يوجد ما ينتظر قرارك', 'Nothing waits for your decision'],
  'expectedQ': ['المسجل {n}', '{n} on record'],
  'countedQ': ['المعدود {n}', '{n} counted'],
};

String tr(String key, [Map<String, Object?> v = const {}]) {
  var s = (_t[key] ?? [key, key])[isAr ? 0 : 1];
  v.forEach((k, x) => s = s.replaceAll('{$k}', '$x'));
  return s;
}

bool known(String key) => _t.containsKey(key);

const _errors = <String, List<String>>{
  'network': ['تعذّر الاتصال بالخادم. تحقق من الإنترنت.', 'Cannot reach the server. Check the connection.'],
  'offline_unknown_code': ['لا يوجد اتصال، وهذا الرمز ليس في النسخة المحفوظة على الجهاز.', 'No connection, and this code is not in the copy on this device.'],
  'invalid_credentials': ['البريد/الجوال أو كلمة المرور غير صحيحة', 'Wrong email/mobile or password'],
  'forbidden': ['ليست لديك صلاحية لهذا', 'You do not have permission for this'],
  'permission_denied': ['ليست لديك صلاحية لهذا', 'You do not have permission for this'],
  'not_authenticated': ['انتهت الجلسة. سجّل الدخول من جديد.', 'Your session ended. Sign in again.'],
  'invalid_mfa_token': ['الرمز غير صحيح', 'Wrong code'],
  'throttled': ['محاولات كثيرة. انتظر قليلاً ثم حاول.', 'Too many attempts. Wait a little and try again.'],
  'device_full': ['تعذّر الحفظ على الجهاز: لا توجد مساحة كافية. لم تُسجّل الحركة.', 'Could not save on this device: it is full. The movement was not recorded.'],
  'printer_unreachable': ['تعذّر الوصول إلى الطابعة. تأكد أنها تعمل وعلى نفس الشبكة.', 'The printer did not answer. Check that it is on and on the same network.'],
};

/// A server error in the user's language; never a bare code.
String errText(Object e) {
  final code = '$e';
  final m = _errors[code] ?? serverErrors[code];
  if (m != null) {
    var s = m[isAr ? 0 : 1];
    if (e is ApiError) e.details.forEach((k, v) => s = s.replaceAll('{{$k}}', '$v'));
    return s.replaceAll(RegExp(r'\{\{\w+\}\}'), '').trim();
  }
  return isAr ? 'تعذّرت العملية. حاول مرة أخرى.' : 'That did not work. Please try again.';
}
