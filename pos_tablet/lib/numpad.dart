// On-screen number pad for the till: numeric fields (amounts, quantities, phone numbers, codes) open this pop-up
// instead of the tablet's system keyboard, which would cover half the screen.
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'l10n.dart';

/// Opens the pad for [c]. Returns true when the user confirmed; the controller is only changed on confirm.
Future<bool> showNumPad(BuildContext context, TextEditingController c,
    {String? title, bool decimal = false, int? maxLength}) async {
  final v = await showDialog<String>(
    context: context,
    builder: (_) => _NumPad(initial: c.text, title: title, decimal: decimal, maxLength: maxLength),
  );
  if (v == null) return false;
  c.value = TextEditingValue(text: v, selection: TextSelection.collapsed(offset: v.length));
  return true;
}

/// A drop-in replacement for a numeric [TextField]: same look, but tapping it opens the number pad and the
/// system keyboard never shows. [keyboardType] only decides whether a decimal point key is offered.
class NumField extends StatelessWidget {
  const NumField({
    super.key,
    required this.controller,
    this.decoration,
    this.keyboardType = TextInputType.number,
    this.onChanged,
    this.textDirection = TextDirection.ltr,
    this.textAlign = TextAlign.start,
    this.style,
    this.maxLength,
    this.enabled,
    this.autofocus = false,
  });

  final TextEditingController? controller;
  final InputDecoration? decoration;
  final TextInputType keyboardType;
  final ValueChanged<String>? onChanged;
  final TextDirection textDirection;
  final TextAlign textAlign;
  final TextStyle? style;
  final int? maxLength;
  final bool? enabled;
  final bool autofocus; // kept for call-site compatibility; the pad opens on tap

  Future<void> _open(BuildContext context) async {
    final c = controller;
    if (c == null) return;
    final ok = await showNumPad(context, c,
        title: decoration?.labelText ?? decoration?.hintText,
        decimal: keyboardType.decimal == true,
        maxLength: maxLength);
    if (ok) onChanged?.call(c.text);
  }

  @override
  Widget build(BuildContext context) => TextField(
        controller: controller,
        decoration: decoration,
        readOnly: true,
        showCursor: true,
        keyboardType: TextInputType.none,
        enableInteractiveSelection: false,
        textDirection: textDirection,
        textAlign: textAlign,
        style: style,
        maxLength: maxLength,
        enabled: enabled,
        onTap: () => _open(context),
      );
}

class _NumPad extends StatefulWidget {
  const _NumPad({required this.initial, this.title, required this.decimal, this.maxLength});
  final String initial;
  final String? title;
  final bool decimal;
  final int? maxLength;

  @override
  State<_NumPad> createState() => _NumPadState();
}

class _NumPadState extends State<_NumPad> {
  late String v = widget.initial;

  void _key(String k) {
    HapticFeedback.selectionClick();
    setState(() {
      if (k == '⌫') {
        if (v.isNotEmpty) v = v.substring(0, v.length - 1);
        return;
      }
      if (widget.maxLength != null && v.length >= widget.maxLength!) return;
      if (k == '.') {
        if (v.contains('.')) return;
        if (v.isEmpty) v = '0';
      }
      v += k;
    });
  }

  Widget _btn(String k, {Color? bg, Color? fg, VoidCallback? onTap}) => Padding(
        padding: const EdgeInsets.all(4),
        child: SizedBox(
          height: ((MediaQuery.sizeOf(context).height - 210) / 5).clamp(44, 62), // a phone on its side is short

          child: FilledButton.tonal(
            style: FilledButton.styleFrom(
              backgroundColor: bg,
              foregroundColor: fg,
              shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
              textStyle: const TextStyle(fontSize: 24, fontWeight: FontWeight.w700),
            ),
            onPressed: onTap ?? () => _key(k),
            child: k == '⌫' ? const Icon(Icons.backspace_outlined, size: 26) : Text(k),
          ),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final rows = [
      ['1', '2', '3'],
      ['4', '5', '6'],
      ['7', '8', '9'],
      [widget.decimal ? '.' : '', '0', '⌫'],
    ];
    return Dialog(
      insetPadding: const EdgeInsets.all(16),
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 340),
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (widget.title != null)
              Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: Text(widget.title!, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600)),
              ),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
              decoration: BoxDecoration(border: Border.all(color: Colors.black26), borderRadius: BorderRadius.circular(10)),
              child: Text(v.isEmpty ? ' ' : v,
                  textDirection: TextDirection.ltr,
                  textAlign: TextAlign.end,
                  style: const TextStyle(fontSize: 30, fontWeight: FontWeight.w700)),
            ),
            const SizedBox(height: 8),
            Directionality(
              textDirection: TextDirection.ltr, // keypad layout is the same in Arabic and English
              child: Column(children: [
                for (final r in rows)
                  Row(children: [
                    for (final k in r) Expanded(child: k.isEmpty ? const SizedBox(height: 70) : _btn(k)),
                  ]),
              ]),
            ),
            const SizedBox(height: 6),
            Row(children: [
              Expanded(child: _btn(tr('clear'), onTap: () => setState(() => v = ''))),
              Expanded(
                flex: 2,
                child: _btn(tr('done'),
                    bg: Theme.of(context).colorScheme.primary,
                    fg: Theme.of(context).colorScheme.onPrimary,
                    onTap: () => Navigator.pop(context, v)),
              ),
            ]),
          ])),
        ),
      ),
    );
  }
}
