// Direct receipt printing for the till tablet: the web till sends the receipt as rows, the app draws them as an image
// (so Arabic always prints correctly, whatever code pages the printer has) and sends ESC/POS raster bytes to the printer
// over the network (TCP 9100), Bluetooth (Android classic / iPad BLE) or USB (Android).
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/painting.dart';
import 'package:flutter/services.dart';
import 'package:print_bluetooth_thermal/print_bluetooth_thermal.dart';
import 'package:qr/qr.dart';
import 'package:shared_preferences/shared_preferences.dart';

enum Link { none, network, bluetooth, usb }

class PrinterSettings {
  PrinterSettings({this.link = Link.none, this.address = '', this.name = '', this.paperMm = 80, this.cut = true});
  Link link;
  String address; // network: IP or IP:port · bluetooth: MAC (Android) / id (iPad) · usb: vendorId:productId
  String name;
  int paperMm; // 58 or 80
  bool cut;

  int get dots => paperMm == 58 ? 384 : 576;

  static Future<PrinterSettings> load() async {
    final p = await SharedPreferences.getInstance();
    return PrinterSettings(
      link: Link.values.firstWhere((l) => l.name == p.getString('printer.link'), orElse: () => Link.none),
      address: p.getString('printer.address') ?? '',
      name: p.getString('printer.name') ?? '',
      paperMm: p.getInt('printer.paper') ?? 80,
      cut: p.getBool('printer.cut') ?? true,
    );
  }

  Future<void> save() async {
    final p = await SharedPreferences.getInstance();
    await p.setString('printer.link', link.name);
    await p.setString('printer.address', address);
    await p.setString('printer.name', name);
    await p.setInt('printer.paper', paperMm);
    await p.setBool('printer.cut', cut);
  }
}

/// One line of the receipt, as the web till describes it:
/// {"k":"c","t":"text","b":true} centred · {"k":"r","l":"label","r":"amount","b":false} two columns · {"k":"hr"} rule.
class PRow {
  PRow(this.kind, {this.text = '', this.left = '', this.right = '', this.bold = false, this.small = false});
  final String kind;
  final String text, left, right;
  final bool bold, small;

  factory PRow.fromJson(Map<String, dynamic> j) => PRow(j['k'] as String? ?? 'c',
      text: j['t'] as String? ?? '', left: j['l'] as String? ?? '', right: j['r'] as String? ?? '',
      bold: j['b'] == true, small: j['s'] == true);
}

List<PRow> parseRows(String json) {
  final d = jsonDecode(json);
  final rows = (d is Map ? d['rows'] : d) as List;
  return rows.map((r) => PRow.fromJson(Map<String, dynamic>.from(r as Map))).toList();
}

TextPainter _tp(String s, double size, bool bold, TextDirection dir, double maxW, TextAlign align) {
  final tp = TextPainter(
    text: TextSpan(text: s, style: TextStyle(fontFamily: 'Alexandria', fontSize: size, color: const Color(0xFF000000),
        fontWeight: bold ? FontWeight.w700 : FontWeight.w400, height: 1.25)),
    textDirection: dir, textAlign: align);
  tp.layout(maxWidth: maxW);
  return tp;
}

bool _rtl(String s) => RegExp(r'[؀-ۿ]').hasMatch(s);

/// Draw the rows as a black-on-white image exactly [width] dots wide.
Future<ui.Image> renderRows(List<PRow> rows, int width) async {
  final w = width.toDouble();
  const pad = 6.0;
  final base = width <= 384 ? 20.0 : 26.0;
  final rec = ui.PictureRecorder();
  final c = Canvas(rec);
  c.drawRect(Rect.fromLTWH(0, 0, w, 20000), Paint()..color = const Color(0xFFFFFFFF));
  var y = pad;
  for (final r in rows) {
    final size = r.small ? base * 0.8 : base;
    if (r.kind == 'hr') {
      final p = Paint()..color = const Color(0xFF000000)..strokeWidth = 2;
      for (var x = pad; x < w - pad; x += 10) { c.drawLine(Offset(x, y + 8), Offset(x + 5, y + 8), p); }
      y += 18;
    } else if (r.kind == 'r') {
      // label on the reading side (right for Arabic), amount on the other side
      final amount = _tp(r.right, size, r.bold, TextDirection.ltr, w / 2, TextAlign.left);
      final labelW = w - 2 * pad - amount.width - 12;
      final label = _tp(r.left, size, r.bold, _rtl(r.left) ? TextDirection.rtl : TextDirection.ltr, labelW, TextAlign.right);
      label.paint(c, Offset(w - pad - label.width, y));
      amount.paint(c, Offset(pad, y));
      y += (label.height > amount.height ? label.height : amount.height) + 2;
    } else if (r.kind == 'qr') {
      // whole dots for each square, and a white edge around: a scanner needs both
      final q = QrImage(QrCode(payload: QrPayload.fromString(r.text), errorCorrectLevel: QrErrorCorrectLevel.medium)), n = q.moduleCount;
      final dot = (width * 0.5 / (n + 8)).floorToDouble().clamp(3.0, 10.0), left = ((w - n * dot) / 2).floorToDouble(), top = (y + 4 * dot).ceilToDouble();
      final p = Paint()..color = const Color(0xFF000000)..isAntiAlias = false;
      for (var row = 0; row < n; row++) {
        for (var col = 0; col < n; col++) {
          if (q.isDark(row, col)) c.drawRect(Rect.fromLTWH(left + col * dot, top + row * dot, dot, dot), p);
        }
      }
      y = top + (n + 4) * dot;
    } else {
      final t = _tp(r.text, r.bold && !r.small ? size * 1.1 : size, r.bold, _rtl(r.text) ? TextDirection.rtl : TextDirection.ltr,
          w - 2 * pad, TextAlign.center);
      t.paint(c, Offset((w - t.width) / 2, y));
      y += t.height + 2;
    }
  }
  y += pad;
  return rec.endRecording().toImage(width, y.ceil());
}

/// ESC/POS: initialise, the image as raster bands (GS v 0), feed, and cut.
Future<Uint8List> escposFromImage(ui.Image img, {bool cut = true}) async {
  final data = (await img.toByteData(format: ui.ImageByteFormat.rawRgba))!;
  final w = img.width, h = img.height, bytesPerRow = (w + 7) >> 3;
  final out = BytesBuilder()..add([0x1B, 0x40]); // ESC @
  const band = 128;
  for (var top = 0; top < h; top += band) {
    final rows = (h - top) < band ? (h - top) : band;
    out.add([0x1D, 0x76, 0x30, 0x00, bytesPerRow & 0xFF, bytesPerRow >> 8, rows & 0xFF, rows >> 8]);
    final buf = Uint8List(bytesPerRow * rows);
    for (var yy = 0; yy < rows; yy++) {
      for (var x = 0; x < w; x++) {
        final i = ((top + yy) * w + x) * 4;
        final lum = (data.getUint8(i) * 299 + data.getUint8(i + 1) * 587 + data.getUint8(i + 2) * 114) ~/ 1000;
        if (lum < 150) buf[yy * bytesPerRow + (x >> 3)] |= 0x80 >> (x & 7);
      }
    }
    out.add(buf);
  }
  out.add([0x1B, 0x64, 0x04]); // feed 4 lines
  if (cut) out.add([0x1D, 0x56, 0x42, 0x00]); // partial cut (ignored by printers without a cutter)
  return out.toBytes();
}

const _native = MethodChannel('qassa/escpos');   // Android: DantSu ESCPOS-ThermalPrinter-Android

class PrinterError implements Exception {
  PrinterError(this.message);
  final String message;
  @override
  String toString() => message;
}

/// Send raw bytes to the configured printer.
Future<void> sendBytes(PrinterSettings s, Uint8List bytes) async {
  if (s.link == Link.none) throw PrinterError('no_printer');
  if (Platform.isAndroid) {
    try {
      await _native.invokeMethod('print', {'link': s.link.name, 'address': s.address, 'bytes': bytes});
    } on PlatformException catch (e) {
      throw PrinterError(e.message ?? e.code);
    }
    return;
  }
  // iPad: network over a socket, Bluetooth LE through print_bluetooth_thermal (USB is Android only)
  switch (s.link) {
    case Link.none:
      throw PrinterError('no_printer');
    case Link.network:
      final parts = s.address.split(':');
      final port = parts.length > 1 ? int.tryParse(parts[1]) ?? 9100 : 9100;
      final sock = await Socket.connect(parts[0], port, timeout: const Duration(seconds: 5));
      sock.add(bytes);
      await sock.flush();
      await sock.close();
    case Link.bluetooth:
      if (!await PrintBluetoothThermal.connectionStatus) {
        if (!await PrintBluetoothThermal.connect(macPrinterAddress: s.address)) throw PrinterError('bluetooth_connect_failed');
      }
      if (!await PrintBluetoothThermal.writeBytes(bytes)) throw PrinterError('bluetooth_write_failed');
    case Link.usb:
      throw PrinterError('usb_android_only');
  }
}

Future<void> printRows(PrinterSettings s, List<PRow> rows) async {
  final img = await renderRows(rows, s.dots);
  await sendBytes(s, await escposFromImage(img, cut: s.cut));
}

Future<List<Map<String, dynamic>>> usbPrinters() async {
  if (!Platform.isAndroid) return [];
  final r = await _native.invokeMethod<List>('list', {'link': 'usb'}) ?? [];
  return r.map((e) => Map<String, dynamic>.from(e as Map)).toList();
}

List<PRow> testRows() => [
      PRow('c', text: 'KUW1 POS', bold: true),
      PRow('c', text: 'صفحة تجريبية · Test page', small: true),
      PRow('hr'),
      PRow('r', left: 'قص شعر أطفال', right: '4.500 د.ك'),
      PRow('r', left: 'قصة + غسيل', right: '6.000 د.ك'),
      PRow('hr'),
      PRow('r', left: 'الإجمالي', right: '10.500 د.ك', bold: true),
      PRow('c', text: 'شكراً لزيارتكم · Thank you', small: true),
    ];

Future<List<(String, String)>> bluetoothPrinters() async {
  if (Platform.isAndroid) {
    final r = await _native.invokeMethod<List>('list', {'link': 'bluetooth'}) ?? [];
    return r.map((e) => Map<String, dynamic>.from(e as Map)).map((d) => ('${d['name']}', '${d['address']}')).toList();
  }
  final l = await PrintBluetoothThermal.pairedBluetooths;
  return l.map((d) => (d.name, d.macAdress)).toList();
}

/// Opens the cash drawer plugged into the receipt printer (ESC p, the usual command; whether it opens depends on the printer).
Future<void> openDrawer() async {
  final s = await PrinterSettings.load();
  if (s.link != Link.none) await sendBytes(s, Uint8List.fromList([0x1B, 0x70, 0x00, 0x19, 0xFA]));
}
