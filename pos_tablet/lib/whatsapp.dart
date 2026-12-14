// Send the receipt by WhatsApp. First choice: the salon's connected WhatsApp number sends it from the server
// (POST /pos/invoices/<id>/whatsapp). If that number is not connected, or the sale is still waiting offline,
// WhatsApp opens on this tablet with the text ready and the cashier presses Send.
import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import 'api.dart';

import 'l10n.dart';
import 'receipts.dart';
import 'state.dart';

String receiptText(AppState s, J inv) {
  final en = s.lang == 'en';
  final b = StringBuffer()
    ..writeln(s.salonName)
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

/// Kuwait numbers: 8 digits get 965 in front; anything else is used as typed (digits only).
String waNumber(String raw) {
  var d = raw.replaceAll(RegExp(r'[^0-9]'), '');
  if (d.startsWith('00')) d = d.substring(2);
  if (d.length == 8) d = '965$d';
  return d;
}

Future<void> sendWhatsApp(BuildContext context, AppState s, J inv) async {
  final c = TextEditingController(text: '${inv['customer_phone'] ?? ''}');
  final phone = await showDialog<String>(context: context, builder: (d) => AlertDialog(
    title: Text(tr('whatsapp')),
    content: TextField(controller: c, autofocus: true, keyboardType: TextInputType.phone, textDirection: TextDirection.ltr,
        decoration: InputDecoration(labelText: tr('mobile'), hintText: '9XXXXXXX', prefixText: '+')),
    actions: [
      TextButton(onPressed: () => Navigator.pop(d), child: Text(tr('cancel'))),
      FilledButton.icon(onPressed: () => Navigator.pop(d, c.text), icon: const Icon(Icons.send), label: Text(tr('send'))),
    ],
  ));
  if (phone == null || waNumber(phone).length < 8) return;
  void toast(String t) { if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t))); }
  if (inv['id'] != null && inv['offline'] != true) {
    try {
      final r = await s.api.post('/pos/invoices/${inv['id']}/whatsapp', {'phone': phone}) as Map;
      toast('${tr('whatsappSent')} ${r['to'] ?? ''}');
      return;
    } on ApiError catch (e) {
      if (e.code != 'whatsapp_unavailable' && e.status != 0) { toast(errText(e)); return; }
      // salon number not connected / no internet: fall back to WhatsApp on this tablet
    }
  }
  final url = Uri.parse('https://wa.me/${waNumber(phone)}?text=${Uri.encodeComponent(receiptText(s, inv))}');
  final ok = await launchUrl(url, mode: LaunchMode.externalApplication);
  if (!ok) toast(tr('whatsappMissing'));
}
