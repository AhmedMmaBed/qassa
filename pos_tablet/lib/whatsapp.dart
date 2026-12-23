// Send the receipt by WhatsApp. First choice: the salon's connected WhatsApp number sends it from the server
// (POST /pos/invoices/<id>/whatsapp). If that number is not connected, or the sale is still waiting offline,
// WhatsApp opens on this tablet with the text ready and the cashier presses Send.
import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import 'api.dart';

import 'l10n.dart';
import 'receipts.dart';
import 'state.dart';
import 'numpad.dart';

String receiptText(AppState s, J inv) {
  final en = s.lang == 'en';
  final b = StringBuffer()
    ..writeln(s.training ? '${s.salonName}\n${tr('trainingReceipt')}' : s.salonName)
    ..writeln('${en ? 'Invoice' : 'فاتورة'} ${inv['number']}')
    ..writeln(when(inv['issued_at'] as String?))
    ..writeln('');
  for (final l in asList(inv['lines'])) {
    final qty = (l['qty'] as num?) ?? 1;
    final n = en && '${l['name_en'] ?? ''}'.isNotEmpty ? l['name_en'] : l['name_ar'];
    b.writeln('${qty > 1 ? '$qty× ' : ''}$n: ${kwd(l['line_total'])}');
  }
  b
    ..writeln('')
    ..writeln('${tr('total')}: ${kwd(inv['total'])}')
    ..writeln(en ? 'Thank you for your visit' : 'شكرًا لزيارتكم');
  return b.toString();
}

/// A local number gets the salon's country code in front; a number typed with its code (or 00…) is kept.
String fullNumber(String cc, String raw) {
  var d = raw.replaceAll(RegExp(r'[^0-9]'), '');
  if (d.isEmpty) return '';
  if (d.startsWith('00')) return d.substring(2);
  if (d.startsWith(cc) && d.length > cc.length + 7) return d;
  return '$cc$d';
}

/// The local part of a stored number, for showing next to the fixed +code.
String localPart(String cc, String full) => full.startsWith(cc) ? full.substring(cc.length) : full;

/// Send the receipt from the salon's number to [phone] (full, with country code). Returns the masked number, or throws.
Future<String> sendFromSalon(AppState s, J inv, String phone) async {
  final r = await s.api.post('/pos/invoices/${inv['id']}/whatsapp', {'phone': phone}) as Map;
  return '${r['to'] ?? ''}';
}

Future<void> sendWhatsApp(BuildContext context, AppState s, J inv) async {
  final cc = s.countryCode;
  final c = TextEditingController(text: localPart(cc, '${inv['customer_phone'] ?? ''}'));
  final phone = await showDialog<String>(context: context, builder: (d) => AlertDialog(
    title: Text(tr('whatsapp')),
    content: NumField(controller: c, autofocus: true, keyboardType: TextInputType.phone, textDirection: TextDirection.ltr,
        decoration: InputDecoration(labelText: tr('mobile'), hintText: '9XXXXXXX', prefixText: '+$cc ')),
    actions: [
      TextButton(onPressed: () => Navigator.pop(d), child: Text(tr('cancel'))),
      FilledButton.icon(onPressed: () => Navigator.pop(d, c.text), icon: const Icon(Icons.send), label: Text(tr('send'))),
    ],
  ));
  final full = phone == null ? '' : fullNumber(cc, phone);
  if (full.length < cc.length + 7) return;
  void toast(String t) { if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t))); }
  if (inv['id'] != null && inv['offline'] != true) {
    try {
      toast('${tr('whatsappSent')} ${await sendFromSalon(s, inv, full)}');
      return;
    } on ApiError catch (e) {
      if (e.code != 'whatsapp_unavailable' && e.status != 0) { toast(errText(e)); return; }
      // salon number not connected / no internet: fall back to WhatsApp on this tablet
    }
  }
  final url = Uri.parse('https://wa.me/$full?text=${Uri.encodeComponent(receiptText(s, inv))}');
  final ok = await launchUrl(url, mode: LaunchMode.externalApplication);
  if (!ok) toast(tr('whatsappMissing'));
}
