// The lines of a movement being made by scanning: what, how much, which batches, which pieces.
import 'package:flutter/material.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/catalog.dart';
import '../core/l10n.dart';
import '../core/qty.dart';
import '../ui/kit.dart';

class BatchRow {
  String number = '', expires = '';
  int qty = 0;
}

class Line {
  Line(this.product, {this.id, this.max, this.qty = 0, this.info = ''});
  final J product; // id, names, sku, track_batch, track_serial
  final int? id; // the document's line
  final int? max; // what the document allows
  final String info;
  int qty;
  String cost = '';
  final List<BatchRow> batches = [];
  final List<String> serials = [];
  bool get pieces => product['track_serial'] == true;
  int get productId => (product['product_id'] ?? product['id']) as int;
}

enum Added { ok, needSerial, notHere, twice }

/// [document]: the lines are given and nothing else may be added. [incoming]: goods arrive, so new batches are written down.
class Basket extends ChangeNotifier {
  Basket({this.document = false, this.incoming = false, List<Line>? lines}) : lines = lines ?? [];
  final bool document, incoming;
  final List<Line> lines;
  Line? active;

  bool asksBatches(Line l) => incoming && l.product['track_batch'] == true;
  bool get touched => lines.any((l) => l.qty > 0);
  Iterable<Line> get used => lines.where((l) => l.qty > 0);

  Added add(Hit h) {
    final id = h.product['id'] as int;
    final same = lines.where((l) => l.productId == id).toList();
    // the same product twice on an order (two prices): fill the first one that still has room
    var line = same.where((l) => l.max == null || l.qty < l.max!).firstOrNull ?? same.firstOrNull;
    if (line == null) {
      if (document) return Added.notHere;
      line = Line(h.product);
      lines.insert(0, line);
    }
    active = line;
    if (line.pieces) {
      if (h.serial != null) return addSerial(h.serial!) ? Added.ok : Added.twice;
      notifyListeners();
      return Added.needSerial;
    }
    if (asksBatches(line)) {
      if (line.batches.isEmpty) line.batches.add(BatchRow());
      line.batches.last.qty += h.qty;
      _sum(line);
    } else {
      line.qty += h.qty;
    }
    notifyListeners();
    return Added.ok;
  }

  void _sum(Line l) => l.qty = l.batches.fold(0, (a, b) => a + b.qty);

  /// A piece's own number, for the serial-tracked line last scanned. False when it is there already.
  bool addSerial(String serial) {
    final s = serial.trim().toUpperCase(), l = active;
    if (l == null || !l.pieces || lines.any((x) => x.serials.contains(s))) return false;
    l.serials.add(s);
    l.qty = l.serials.length * 1000;
    notifyListeners();
    return true;
  }

  void setQty(Line l, int q) {
    l.qty = q;
    active = l;
    notifyListeners();
  }

  void setBatch(Line l, BatchRow b, {String? number, String? expires, int? qty}) {
    b.number = number ?? b.number;
    b.expires = expires ?? b.expires;
    b.qty = qty ?? b.qty;
    _sum(l);
    active = l;
    notifyListeners();
  }

  void moreBatches(Line l) {
    l.batches.add(BatchRow());
    notifyListeners();
  }

  void dropSerial(Line l, String s) {
    l.serials.remove(s);
    l.qty = l.serials.length * 1000;
    notifyListeners();
  }

  void remove(Line l) {
    if (document) {
      l.qty = 0;
      l.batches.clear();
      l.serials.clear();
    } else {
      lines.remove(l);
    }
    if (active == l) active = null;
    notifyListeners();
  }

  void changed() => notifyListeners();

  bool get over => lines.any((l) => l.max != null && l.qty > l.max!);
  bool ready(Line l) => !asksBatches(l) || l.batches.every((b) => b.qty == 0 || (b.number.trim().isNotEmpty && (l.product['track_expiry'] != true || b.expires.isNotEmpty)));
  bool get batchesReady => lines.every(ready);

  J body(Line l, {bool cost = false}) => {
        if (l.id != null) 'line_id': l.id else 'product_id': l.productId,
        'qty': qtyText(l.qty),
        if (cost) 'unit_cost': l.cost,
        if (asksBatches(l)) 'batches': [for (final b in l.batches.where((b) => b.qty > 0)) {'number': b.number.trim(), 'expires_on': b.expires.isEmpty ? null : b.expires, 'qty': qtyText(b.qty)}],
        if (l.pieces) 'serials': [...l.serials],
      };
}

/// The scan field on top, the lines under it, the last one touched marked.
class BasketView extends StatelessWidget {
  const BasketView({super.key, required this.app, required this.basket, this.cost = false});
  final App app;
  final Basket basket;
  final bool cost;

  void _hit(BuildContext c, Hit h) {
    switch (basket.add(h)) {
      case Added.ok:
        break;
      case Added.needSerial:
        toast(c, '${nameOf(h.product)}: ${tr('scanSerial')}');
      case Added.notHere:
        toast(c, '${nameOf(h.product)}: ${tr('notInList')}', bad: true);
      case Added.twice:
        toast(c, tr('serialTwice'), bad: true);
    }
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
      listenable: basket,
      builder: (context, _) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            ProductFinder(
                app: app,
                onHit: (h) => _hit(context, h),
                onUnknown: (code) {
                  if (basket.active?.pieces != true) return false;
                  if (!basket.addSerial(code)) toast(context, tr('serialTwice'), bad: true);
                  return true;
                }),
            const SizedBox(height: 6),
            for (final l in basket.lines) _LineCard(key: ObjectKey(l), basket: basket, line: l, cost: cost),
          ]));
}

class _LineCard extends StatelessWidget {
  const _LineCard({super.key, required this.basket, required this.line, required this.cost});
  final Basket basket;
  final Line line;
  final bool cost;
  @override
  Widget build(BuildContext context) {
    final l = line, over = l.max != null && l.qty > l.max!, on = basket.active == l;
    return Card(
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12), side: BorderSide(color: over ? red : on ? green : const Color(0xFFDDE5E0), width: on || over ? 2 : 1)),
        child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Row(children: [
                Expanded(
                    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(nameOf(l.product), style: const TextStyle(fontWeight: FontWeight.w700)),
                  Ltr('${l.product['sku'] ?? ''}', style: const TextStyle(color: muted, fontSize: 12)),
                  if (l.info.isNotEmpty) Text(l.info, style: const TextStyle(color: muted, fontSize: 13)),
                  if (over) Text(tr('overOrdered'), style: const TextStyle(color: red, fontSize: 13)),
                ])),
                if (l.pieces || basket.asksBatches(l))
                  Text(qtyText(l.qty), style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800))
                else
                  QtyField(value: l.qty, onChanged: (q) => basket.setQty(l, q)),
                if (!basket.document || l.qty > 0) IconButton(icon: const Icon(Icons.close), tooltip: tr('cancel'), onPressed: () => basket.remove(l)),
              ]),
              if (cost) Padding(padding: const EdgeInsets.only(top: 8), child: TextFormField(initialValue: l.cost, textDirection: TextDirection.ltr, keyboardType: const TextInputType.numberWithOptions(decimal: true), decoration: InputDecoration(labelText: tr('unitCost')), onChanged: (v) { l.cost = latin(v).trim(); basket.changed(); })),
              if (l.pieces) ...[
                if (l.serials.isEmpty) Padding(padding: const EdgeInsets.only(top: 6), child: Text(tr('scanSerial'), style: const TextStyle(color: amber))),
                Wrap(spacing: 6, children: [for (final s in l.serials) InputChip(label: Ltr(s), onDeleted: () => basket.dropSerial(l, s))]),
              ],
              if (basket.asksBatches(l)) ...[
                for (final b in l.batches)
                  Padding(
                      padding: const EdgeInsets.only(top: 8),
                      child: Row(children: [
                        Expanded(child: TextFormField(key: ObjectKey(b), initialValue: b.number, textDirection: TextDirection.ltr, decoration: InputDecoration(labelText: tr('batchNo')), onChanged: (v) => basket.setBatch(l, b, number: v))),
                        const SizedBox(width: 6),
                        OutlinedButton(
                            style: OutlinedButton.styleFrom(padding: const EdgeInsets.symmetric(horizontal: 8)),
                            onPressed: () async {
                              final d = await showDatePicker(context: context, initialDate: DateTime.tryParse(b.expires) ?? DateTime.now().add(const Duration(days: 90)), firstDate: DateTime(2020), lastDate: DateTime(2060), helpText: tr('expiryDate'));
                              if (d != null) basket.setBatch(l, b, expires: d.toIso8601String().substring(0, 10));
                            },
                            child: Text(b.expires.isEmpty ? tr('expiryDate') : '\u2066${b.expires}\u2069', style: const TextStyle(fontSize: 12))),
                        const SizedBox(width: 6),
                        QtyField(value: b.qty, width: 72, onChanged: (q) => basket.setBatch(l, b, qty: q)),
                      ])),
                if (!basket.ready(l)) Padding(padding: const EdgeInsets.only(top: 6), child: Text(tr('batchMissing'), style: const TextStyle(color: amber))),
                Align(alignment: AlignmentDirectional.centerStart, child: TextButton.icon(onPressed: () => basket.moreBatches(l), icon: const Icon(Icons.add, size: 18), label: Text(tr('addBatch')))),
              ],
            ])));
  }
}

/// A form with the lines in the middle and its button at the bottom; leaving with something entered asks first.
class BasketPage extends StatelessWidget {
  const BasketPage({super.key, required this.title, required this.basket, required this.children, required this.action});
  final String title;
  final Basket basket;
  final List<Widget> Function() children; // built again with every change of the lines
  final Widget Function() action;
  @override
  Widget build(BuildContext context) => ListenableBuilder(
      listenable: basket,
      builder: (context, _) => PopScope(
          canPop: !basket.touched,
          onPopInvokedWithResult: (popped, _) async {
            if (!popped && await ask(context, tr('leaveForm'), yes: tr('yes')) && context.mounted) Navigator.of(context).pop();
          },
          child: Scaffold(
              appBar: AppBar(title: Text(title)),
              body: ListView(padding: const EdgeInsets.all(12), children: children()),
              bottomNavigationBar: SafeArea(child: Padding(padding: const EdgeInsets.all(12), child: action())))));
}
