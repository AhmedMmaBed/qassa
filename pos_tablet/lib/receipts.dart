// Receipts and shift reports as printer rows (the same layout as the web till's printed receipt).
import 'package:intl/intl.dart';

import 'l10n.dart';
import 'printer.dart';
import 'state.dart';
import 'retail/money.dart' show fromFils;
import 'retail/rounding.dart';

String kwd(dynamic v) => '${NumberFormat('#,##0.000').format(double.tryParse('$v') ?? 0)} ${isAr ? 'د.ك' : 'KWD'}';

String when(String? iso) {
  if (iso == null) return '—';
  final d = DateTime.parse(iso).toUtc().add(const Duration(hours: 3)); // Kuwait
  return DateFormat('dd/MM/yyyy HH:mm').format(d);
}

String method(String m) => tr('m_$m');

/// A payment / report row's method name: the salon's own methods by their name, built-ins translated.
String methodOf(AppState s, J p) => s.ownMethodName(p) ?? method('${p['method']}');

/// {salon} {branch} {customer} {number} {date} {total} {cr} in the salon's receipt text; unknown words stay as typed.
String fillReceipt(String text, Map<String, String> v) =>
    text.replaceAllMapped(RegExp(r'\{(\w+)\}'), (m) => v.containsKey(m[1]) ? v[m[1]]! : m[0]!).trim();

/// "3× " before a line, "0.750 كجم × " for what is sold by weight or in a packing; nothing for one piece.
String times(J l) {
  final exact = '${l['quantity'] ?? l['qty'] ?? 1}', q = exact.contains('.') ? exact.replaceFirst(RegExp(r'\.?0+$'), '') : exact, unit = '${l['unit_name'] ?? ''}';
  if (q == '1' && l['unit_id'] == null) return '';
  return q.contains('.') && unit.isNotEmpty ? '$q $unit × ' : '$q× ';
}

List<PRow> invoiceRows(AppState s, J inv) {
  final set = s.salonSettings ?? {};
  final showStaff = set['show_staff_on_receipt'] != false;
  final en = s.lang == 'en';
  final who0 = '${inv['beneficiary_name'] ?? ''}'.isNotEmpty ? inv['beneficiary_name'] : inv['customer_name'];
  final v = {'salon': s.salonName, 'branch': s.name(s.branch ?? {}), 'customer': '${who0 ?? ''}', 'number': '${inv['number']}',
      'date': when(inv['issued_at'] as String?), 'total': kwd(inv['total']), 'cr': '${set['commercial_registration'] ?? ''}'};
  final top = fillReceipt('${(en && '${set['receipt_header_en'] ?? ''}'.isNotEmpty ? set['receipt_header_en'] : set['receipt_header_ar']) ?? ''}', v);
  final rows = <PRow>[
    PRow('c', text: s.salonName, bold: true),
    if (s.training) PRow('c', text: tr('trainingReceipt'), bold: true),
    PRow('c', text: s.name(s.branch ?? {})),
    for (final l in top.split('\n').where((x) => x.trim().isNotEmpty)) PRow('c', text: l, small: true),
    PRow('c', text: '${inv['number']} · ${when(inv['issued_at'] as String?)}', small: true),
    PRow('hr'),
  ];
  for (final l in asList(inv['lines'])) {
    var label = '${times(l)}${s.lang == 'en' && '${l['name_en']}'.isNotEmpty ? l['name_en'] : l['name_ar']}';
    if (showStaff && '${l['staff_name_ar'] ?? ''}'.isNotEmpty) label += ' · ${s.lang == 'en' ? l['staff_name_en'] : l['staff_name_ar']}';
    rows.add(PRow('r', left: label, right: kwd(l['line_total'])));
    for (final x in l['serials'] is List ? l['serials'] as List : const []) { rows.add(PRow('c', text: '${x is Map ? x['serial'] : x}', small: true)); }
  }
  rows.add(PRow('hr'));
  if (inv['discount_total'] != null && inv['discount_total'] != '0.000') rows.add(PRow('r', left: tr('discount'), right: '-${kwd(inv['discount_total'])}'));
  rows.add(PRow('r', left: tr('total'), right: kwd(inv['total']), bold: true));
  if (inv['tax_total'] != null && inv['tax_total'] != '0.000') rows.add(PRow('r', left: tr('taxIncluded'), right: kwd(inv['tax_total']), small: true));
  if (inv['tip'] != null && inv['tip'] != '0.000') rows.add(PRow('r', left: tr('tip'), right: kwd(inv['tip'])));
  for (final p in set['show_payments_on_receipt'] == false ? <J>[] : asList(inv['payments'])) {
    if (p['direction'] == 'out') { rows.addAll(_refund(s, p)); continue; }
    final ref = '${p['reference'] ?? ''}'.isEmpty ? '' : ' (${p['reference']})';
    rows.add(PRow('r', left: '${methodOf(s, p)}$ref', right: kwd(p['amount'])));
  }
  if (roundingOf(asList(inv['payments'])) != BigInt.zero) rows.add(PRow('r', left: tr('rounding'), right: kwd(fromFils(roundingOf(asList(inv['payments'])))), small: true));
  for (final c in asList(inv['credit_notes'])) {
    rows.add(PRow('r', left: '${tr('returnWord')} ${c['number']}', right: '-${kwd(c['total'])}'));
  }
  final bal = asJ(inv['state'] ?? {})['balance'];
  if (bal != null && bal != '0.000') rows.add(PRow('r', left: tr('balance'), right: kwd(bal), bold: true));
  rows.add(PRow('hr'));
  final who = '${inv['beneficiary_name'] ?? ''}'.isNotEmpty ? inv['beneficiary_name'] : inv['customer_name'];
  if (set['show_customer_on_receipt'] != false && '${who ?? ''}'.isNotEmpty) rows.add(PRow('c', text: '$who${'${inv['customer_phone'] ?? ''}'.isNotEmpty ? ' · +${inv['customer_phone']}' : ''}', small: true));
  if ('${set['commercial_registration'] ?? ''}'.isNotEmpty) rows.add(PRow('c', text: '${tr('cr')} ${set['commercial_registration']}', small: true));
  if ('${inv['tax_number'] ?? ''}'.isNotEmpty) rows.add(PRow('c', text: '${tr('taxNumber')} ${inv['tax_number']}', small: true));
  final footer = fillReceipt('${(en ? set['receipt_footer_en'] : set['receipt_footer_ar']) ?? ''}', v);
  for (final l in (footer.isEmpty ? tr('thanks') : footer).split('\n').where((x) => x.trim().isNotEmpty)) {
    rows.add(PRow('c', text: l, small: true));
  }
  return rows;
}

List<PRow> shiftRows(AppState s, J r) => [
      PRow('c', text: s.salonName, bold: true),
    if (s.training) PRow('c', text: tr('trainingReceipt'), bold: true),
      PRow('c', text: '${s.lang == 'en' ? r['branch_en'] : r['branch']}'),
      PRow('c', text: tr('shiftReport'), bold: true),
      PRow('c', text: '${when(r['opened_at'] as String?)} → ${when(r['closed_at'] as String?)}', small: true),
      PRow('hr'),
      PRow('r', left: tr('sales'), right: kwd(r['sales_total']), bold: true),
      PRow('r', left: tr('invoicesN'), right: '${r['invoices']}'),
      PRow('r', left: tr('transactions'), right: '${r['transactions']}'),
      if (r['discounts'] != '0.000') PRow('r', left: tr('discount'), right: kwd(r['discounts'])),
      if (r['tips'] != '0.000') PRow('r', left: tr('tip'), right: kwd(r['tips'])),
      if ((r['returns_count'] as int? ?? 0) > 0) PRow('r', left: '${tr('returns')} (${r['returns_count']})', right: '-${kwd(r['returns_total'])}'),
      PRow('hr'),
      PRow('c', text: tr('byMethod'), bold: true, small: true),
      for (final p in asList(r['payments'])) PRow('r', left: '${methodOf(s, p)} (${p['count']})', right: kwd(p['net'])),
      if (r['cash_rounding'] != null && r['cash_rounding'] != '0.000') PRow('r', left: tr('rounding'), right: kwd(r['cash_rounding'])),
      PRow('hr'),
      PRow('r', left: tr('float'), right: kwd(r['opening_float'])),
      if (r['expected_cash'] != null) PRow('r', left: tr('expected'), right: kwd(r['expected_cash'])),
      if (r['counted_cash'] != null) PRow('r', left: tr('counted'), right: kwd(r['counted_cash'])),
      if (r['variance'] != null && r['variance'] != '0.000') PRow('r', left: tr('variance'), right: kwd(r['variance']), bold: true),
      PRow('hr'),
      PRow('c', text: tr('staffSales'), bold: true, small: true),
      for (final st in asList(r['staff_detail'])) ...[
        PRow('r', left: '${s.lang == 'en' ? st['name_en'] : st['name_ar']}', right: '${st['count']} ${tr('salesN')}', bold: true),
        for (final x in asList(st['sales']))
          PRow('r', left: '${when(x['at'] as String?).split(' ').last} · ${'${x['invoice']}'.replaceFirst(RegExp(r'^INV-\d{4}-0*'), '#')} · ${x['method'] == 'split' ? tr('split') : x['method'] == 'credit' ? tr('credit') : method(x['method'] as String)}',
              right: kwd(x['amount']), small: true),
        PRow('r', left: tr('total'), right: kwd(st['total'])),
      ],
      PRow('hr'),
      PRow('c', text: '${tr('printedAt')} ${when(DateTime.now().toUtc().toIso8601String())}', small: true),
    ];

/// What was given back, as the server recorded it: the cash that really moved, and its rounding.
List<PRow> _refund(AppState s, J p) => [
      PRow('r', left: '${tr('refund')} · ${methodOf(s, p)}${'${p['reference'] ?? ''}'.isEmpty ? '' : ' (${p['reference']})'}', right: kwd(p['amount'])),
      if (p['rounding'] != null && p['rounding'] != '0.000') PRow('r', left: tr('rounding'), right: kwd(p['rounding']), small: true),
    ];

/// The paper slip for a return (credit note): same top and bottom text as the salon's receipt.
List<PRow> returnRows(AppState s, J inv, J cn, List<(String, String)> lines) {
  final set = s.salonSettings ?? {};
  final en = s.lang == 'en';
  final v = {'salon': s.salonName, 'branch': s.name(s.branch ?? {}), 'customer': '${inv['beneficiary_name'] ?? inv['customer_name'] ?? ''}',
      'number': '${cn['number']}', 'date': when(cn['issued_at'] as String?), 'total': kwd(cn['total']), 'cr': '${set['commercial_registration'] ?? ''}'};
  final top = fillReceipt('${(en && '${set['receipt_header_en'] ?? ''}'.isNotEmpty ? set['receipt_header_en'] : set['receipt_header_ar']) ?? ''}', v);
  final footer = fillReceipt('${(en ? set['receipt_footer_en'] : set['receipt_footer_ar']) ?? ''}', v);
  return [
    PRow('c', text: s.salonName, bold: true),
    if (s.training) PRow('c', text: tr('trainingReceipt'), bold: true),
    PRow('c', text: s.name(s.branch ?? {})),
    for (final l in top.split('\n').where((x) => x.trim().isNotEmpty)) PRow('c', text: l, small: true),
    PRow('c', text: tr('returnSlip'), bold: true),
    PRow('c', text: '${cn['number']} · ${when(cn['issued_at'] as String?)}', small: true),
    PRow('c', text: '${tr('forInvoice')} ${inv['number']}', small: true),
    PRow('hr'),
    for (final l in lines) PRow('r', left: l.$1, right: '-${kwd(l.$2)}'),
    PRow('hr'),
    PRow('r', left: tr('returnTotal'), right: '-${kwd(cn['total'])}', bold: true),
    for (final p in asList(inv['payments'])) if (p['direction'] == 'out' && p['credit_note_id'] == cn['id']) ..._refund(s, p),
    PRow('c', text: '${tr('reason')}: ${cn['reason']}', small: true),
    if ('${set['commercial_registration'] ?? ''}'.isNotEmpty) PRow('c', text: '${tr('cr')} ${set['commercial_registration']}', small: true),
    for (final l in footer.split('\n').where((x) => x.trim().isNotEmpty)) PRow('c', text: l, small: true),
  ];
}
