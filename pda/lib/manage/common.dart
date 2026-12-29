// Small parts shared by the day-to-day screens: days as the business counts them, the branch in view, rows of figures.
import 'package:flutter/material.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/l10n.dart';
import '../ui/kit.dart';

/// Today for the business: Kuwait's date, and the day ends at four in the morning.
DateTime shopToday() {
  final d = DateTime.now().toUtc().subtract(const Duration(hours: 1));
  return DateTime(d.year, d.month, d.day);
}

String iso(DateTime d) => '${d.year}-${'${d.month}'.padLeft(2, '0')}-${'${d.day}'.padLeft(2, '0')}';
DateTime addDays(DateTime d, int n) => DateTime(d.year, d.month, d.day + n);
DateTime kuwait(dynamic at) => DateTime.parse('$at').toUtc().add(const Duration(hours: 3));

/// 14:05 in Kuwait, wherever the device's own clock is set.
String clock(dynamic at) {
  final d = kuwait(at);
  return '${'${d.hour}'.padLeft(2, '0')}:${'${d.minute}'.padLeft(2, '0')}';
}

/// A day and an hour in Kuwait as the server reads them.
String kuwaitTime(DateTime day, TimeOfDay t) => '${iso(day)}T${'${t.hour}'.padLeft(2, '0')}:${'${t.minute}'.padLeft(2, '0')}:00+03:00';

String method(J m) => known('m_${m['method']}') && m['method'] != 'custom' ? tr('m_${m['method']}') : nameOf(m).isNotEmpty ? nameOf(m) : tr('m_custom');

/// One branch, or all the person may see. Nothing to choose, nothing shown.
class BranchPick extends StatelessWidget {
  const BranchPick(this.app, this.value, this.onChanged, {super.key});
  final App app;
  final int? value;
  final void Function(int?) onChanged;
  @override
  Widget build(BuildContext context) => app.branches.length < 2
      ? const SizedBox.shrink()
      : PopupMenuButton<int>(
          onSelected: (v) => onChanged(v == 0 ? null : v),
          itemBuilder: (_) => [PopupMenuItem(value: 0, child: Text(tr('allBranches'))), for (final b in app.branches) PopupMenuItem(value: b['id'] as int, child: Text(nameOf(b)))],
          child: Chip(avatar: const Icon(Icons.store, size: 16), label: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 220), child: Text(value == null ? tr('allBranches') : nameOf(app.branches.where((b) => b['id'] == value).firstOrNull), overflow: TextOverflow.ellipsis))));
}

/// Yesterday, the day itself, tomorrow.
class DayBar extends StatelessWidget {
  const DayBar(this.day, this.onChanged, {super.key, this.last, this.first});
  final DateTime day;
  final DateTime? first, last;
  final void Function(DateTime) onChanged;
  @override
  Widget build(BuildContext context) {
    final from = first ?? DateTime(2020), to = last ?? addDays(shopToday(), 365);
    return Row(mainAxisSize: MainAxisSize.min, children: [
      IconButton(tooltip: iso(addDays(day, -1)), onPressed: day.isAfter(from) ? () => onChanged(addDays(day, -1)) : null, icon: const Icon(Icons.chevron_left)),
      Flexible(
          child: ActionChip(
          avatar: const Icon(Icons.calendar_today, size: 16), label: Text(day == shopToday() ? '${tr('today')} · \u2066${iso(day)}\u2069' : '\u2066${iso(day)}\u2069'),
          onPressed: () async {
            final v = await showDatePicker(context: context, initialDate: day, firstDate: from, lastDate: to);
            if (v != null) onChanged(DateTime(v.year, v.month, v.day));
          })),
      IconButton(tooltip: iso(addDays(day, 1)), onPressed: day.isBefore(to) ? () => onChanged(addDays(day, 1)) : null, icon: const Icon(Icons.chevron_right)),
    ]);
  }
}

/// Labels on one side, figures on the other. A row with nothing in it is left out by whoever builds the list.
class Figures extends StatelessWidget {
  const Figures(this.rows, {super.key, this.title, this.note});
  final String? title, note;
  final List<(String, String)> rows;
  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (title != null) Title2(title!),
        Card(
            child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
                child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  if (rows.isEmpty) const Empty(),
                  for (final (a, b) in rows)
                    Padding(
                        padding: const EdgeInsets.symmetric(vertical: 5),
                        child: Row(children: [Expanded(child: Text(a)), const SizedBox(width: 12), Flexible(child: Align(alignment: AlignmentDirectional.centerEnd, heightFactor: 1, child: Ltr(b, style: const TextStyle(fontWeight: FontWeight.w700))))])),
                  if (note != null) Padding(padding: const EdgeInsets.symmetric(vertical: 4), child: Text(note!, style: TextStyle(color: muted, fontSize: 12))),
                ]))),
      ]);
}

/// A search that waits for the typing to stop.
class SearchBox extends StatefulWidget {
  const SearchBox({super.key, required this.hint, required this.onChanged});
  final String hint;
  final void Function(String) onChanged;
  @override
  State<SearchBox> createState() => _SearchBoxState();
}

class _SearchBoxState extends State<SearchBox> {
  int _turn = 0;
  @override
  Widget build(BuildContext context) => TextField(
      textInputAction: TextInputAction.search,
      decoration: InputDecoration(hintText: widget.hint, prefixIcon: const Icon(Icons.search)),
      onSubmitted: (v) { _turn++; widget.onChanged(latin(v).trim()); },
      onChanged: (v) async {
        final turn = ++_turn;
        await Future<void>.delayed(const Duration(milliseconds: 350));
        if (mounted && turn == _turn) widget.onChanged(latin(v).trim());
      });
}
