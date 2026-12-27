// Product labels in the two languages label printers speak: ZPL (Zebra) and TSPL (TSC, Xprinter, Gprinter…), the same layout as the
// dashboard's. The words go as a picture, so Arabic is right; the printer draws the barcode itself, so it is sharp.
import 'dart:convert';
import 'dart:math';
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/painting.dart';

class LabelSetup {
  const LabelSetup({this.zpl = false, this.dpi = 203, this.width = 40, this.height = 25, this.gap = 2, this.ip = ''});
  final bool zpl;
  final int dpi, width, height, gap; // millimetres
  final String ip;
  Map<String, dynamic> toJson() => {'zpl': zpl, 'dpi': dpi, 'width': width, 'height': height, 'gap': gap, 'ip': ip};
  static LabelSetup fromJson(Map<String, dynamic> j) => LabelSetup(zpl: j['zpl'] == true, dpi: j['dpi'] as int, width: j['width'] as int, height: j['height'] as int, gap: j['gap'] as int, ip: j['ip'] as String);
}

bool validGs1(String c) {
  if (!RegExp(r'^(\d{8}|\d{12}|\d{13})$').hasMatch(c)) return false;
  final d = c.split('').map(int.parse).toList(), check = d.removeLast();
  var sum = 0;
  for (var i = 0; i < d.length; i++) {
    sum += d[d.length - 1 - i] * (i.isEven ? 3 : 1);
  }
  return (10 - sum % 10) % 10 == check;
}

String? symbology(String c) => validGs1(c) ? (c.length == 8 ? 'ean8' : 'ean13') : RegExp(r'^[\x20-\x7e]{1,40}$').hasMatch(c) ? 'code128' : null;

int dots(int mm, int dpi) => (mm * dpi / 25.4).round();

class Plan {
  Plan(LabelSetup s, String code) {
    w = dots(s.width, s.dpi) & ~7;
    h = dots(s.height, s.dpi);
    kind = symbology(code);
    words = kind == null ? h : (h * .52).round();
    final pairs = RegExp(r'^(\d\d)+$').hasMatch(code);
    final modules = kind == 'ean13' ? 95 : kind == 'ean8' ? 67 : pairs ? 11 * (code.length ~/ 2 + 2) + 13 : 11 * (code.length + 2) + 13;
    module = kind == null ? 1 : ((w - 16) ~/ modules).clamp(1, 4);
    x = max(0, ((w - modules * module) / 2).round());
    bar = max(20, h - words - dots(4, s.dpi));
  }
  late final int w, h, words, module, x, bar;
  late final String? kind;
}

/// One bit a dot, 1 is black, rows padded to whole bytes.
Future<Uint8List> drawWords(String name, String price, int w, int h) async {
  final rec = ui.PictureRecorder(), c = Canvas(rec);
  c.drawRect(Rect.fromLTWH(0, 0, w.toDouble(), h.toDouble()), Paint()..color = const Color(0xFFFFFFFF));
  void put(String text, double size, FontWeight weight, double top, double room) {
    TextPainter p;
    var n = size;
    do {
      p = TextPainter(
          text: TextSpan(text: text, style: TextStyle(fontFamily: 'Alexandria', fontSize: n, fontWeight: weight, color: const Color(0xFF000000), height: 1.1)),
          textDirection: RegExp('[\u0600-\u06ff]').hasMatch(text) ? TextDirection.rtl : TextDirection.ltr, maxLines: 1, ellipsis: '…')
        ..layout(maxWidth: double.infinity);
      n -= 1;
    } while (n > 9 && p.width > w - 8);
    p.layout(maxWidth: w - 8);
    p.paint(c, Offset((w - p.width) / 2, top + (room - p.height) / 2));
  }

  put(name, h * .27, FontWeight.w400, 0, h * .42);
  if (price.isNotEmpty) put(price, h * .42, FontWeight.w700, h * .4, h * .58);
  final img = await rec.endRecording().toImage(w, h);
  final px = (await img.toByteData(format: ui.ImageByteFormat.rawRgba))!;
  final row = (w + 7) >> 3, out = Uint8List(row * h);
  for (var y = 0; y < h; y++) {
    for (var x = 0; x < w; x++) {
      final i = (y * w + x) * 4;
      if (px.getUint8(i) * .3 + px.getUint8(i + 1) * .59 + px.getUint8(i + 2) * .11 < 150) out[y * row + (x >> 3)] |= 0x80 >> (x & 7);
    }
  }
  return out;
}

String _clean(String v) => v.replaceAll(RegExp(r'[\^~\\"\r\n]'), ''); // these are commands to one printer or the other

Uint8List zpl(Uint8List words, String code, int copies, LabelSetup s) {
  final p = Plan(s, code), row = (p.w + 7) >> 3;
  final hex = words.map((b) => b.toRadixString(16).padLeft(2, '0')).join().toUpperCase();
  final bar = p.kind == null
      ? ''
      : '^FO${p.x},${p.words}^BY${p.module}${p.kind == 'code128' ? '^BCN,${p.bar},Y,N,N,A' : p.kind == 'ean8' ? '^B8N,${p.bar},Y,N' : '^BEN,${p.bar},Y,N'}'
          '^FD${p.kind == 'ean13' ? code.padLeft(13, '0').substring(0, 12) : p.kind == 'ean8' ? code.substring(0, 7) : _clean(code)}^FS';
  return ascii.encode('^XA^PW${p.w}^LL${p.h}^LH0,0^FO0,0^GFA,${words.length},${words.length},$row,$hex^FS$bar^PQ$copies^XZ\n');
}

Uint8List tspl(Uint8List words, String code, int copies, LabelSetup s) {
  final p = Plan(s, code), row = (p.w + 7) >> 3;
  final kind = p.kind == 'code128' ? '128' : p.kind == 'ean8' ? 'EAN8' : 'EAN13';
  final bar = p.kind == null ? '' : 'BARCODE ${p.x},${p.words},"$kind",${p.bar},1,0,${p.module},${p.module},"${p.kind == 'ean13' ? code.padLeft(13, '0') : _clean(code)}"\r\n';
  return (BytesBuilder()
        ..add(ascii.encode('SIZE ${s.width} mm,${s.height} mm\r\nGAP ${s.gap} mm,0 mm\r\nDIRECTION 1\r\nCLS\r\nBITMAP 0,0,$row,${words.length ~/ row},0,'))
        ..add(words.map((b) => ~b & 255).toList()) // here a dot that is on stays white
        ..add(ascii.encode('\r\n${bar}PRINT 1,$copies\r\n')))
      .toBytes();
}

Future<Uint8List> labelBytes(String name, String price, String code, int copies, LabelSetup s) async {
  final p = Plan(s, code);
  return (s.zpl ? zpl : tspl)(await drawWords(name, price, p.w, p.words), code, copies.clamp(1, 999), s);
}
