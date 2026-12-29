import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:qassa_pos/printer.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUpAll(() async {
    final font = FontLoader('Alexandria')..addFont(rootBundle.load('assets/fonts/Alexandria.ttf'));
    await font.load();
  });

  test('receipt rows become an ESC/POS raster job the width of the paper', () async {
    final rows = parseRows('{"rows":[{"k":"c","t":"My Kids","b":true},{"k":"c","t":"حولي","s":true},{"k":"hr"},'
        '{"k":"r","l":"قص شعر أطفال · منى","r":"4.500 د.ك"},{"k":"r","l":"قصة + غسيل","r":"6.000 د.ك"},{"k":"hr"},'
        '{"k":"r","l":"المطلوب","r":"10.500 د.ك","b":true},{"k":"c","t":"نورتونا يا أبطال","s":true}]}');
    for (final dots in [576, 384]) {
      final img = await renderRows(rows, dots);
      expect(img.width, dots);
      final bytes = await escposFromImage(img);
      expect(bytes.sublist(0, 2), [0x1B, 0x40]);
      expect(bytes.sublist(2, 6), [0x1D, 0x76, 0x30, 0x00]);
      expect(bytes[6] | bytes[7] << 8, dots ~/ 8);
      expect(bytes.sublist(bytes.length - 4), [0x1D, 0x56, 0x42, 0x00]);
      final png = await img.toByteData(format: ui.ImageByteFormat.png);
      final out = Platform.environment['RECEIPT_PNG_DIR'];
      if (out != null) File('$out/receipt-$dots.png').writeAsBytesSync(png!.buffer.asUint8List());
    }
  });

  test('a gift card\'s square code is drawn in whole dots on both papers', () async {
    for (final dots in [576, 384]) {
      final img = await renderRows([PRow('qr', text: 'ABCD-EFGH-JKLM-WXYZ')], dots), d = (await img.toByteData())!;
      var dark = 0, grey = 0;
      for (var i = 0; i < d.lengthInBytes; i += 4) { final v = d.getUint8(i); if (v == 0) { dark++; } else if (v < 255) { grey++; } }
      expect([dark > 3000, grey], [true, 0]);
    }
  });
}
