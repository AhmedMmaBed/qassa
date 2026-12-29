import 'package:flutter/material.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import 'scan.dart';

/// Reads one barcode with the camera and closes with it.
class CameraScan extends StatefulWidget {
  const CameraScan({super.key, required this.title, required this.torch, required this.failed});
  final String title, torch, failed;
  @override
  State<CameraScan> createState() => _CameraScanState();
}

class _CameraScanState extends State<CameraScan> {
  final cam = MobileScannerController(detectionSpeed: DetectionSpeed.noDuplicates);
  bool done = false;
  @override
  void dispose() {
    cam.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(widget.title), actions: [IconButton(icon: const Icon(Icons.flashlight_on), tooltip: widget.torch, onPressed: cam.toggleTorch)]),
      body: MobileScanner(
          controller: cam,
          errorBuilder: (_, _) => Center(child: Padding(padding: const EdgeInsets.all(24), child: Text(widget.failed, textAlign: TextAlign.center))),
          onDetect: (c) {
            final code = c.barcodes.map((b) => cleanCode(b.rawValue)).nonNulls.firstOrNull;
            if (code == null || done) return;
            done = true;
            Navigator.pop(context, code);
          }));
}
