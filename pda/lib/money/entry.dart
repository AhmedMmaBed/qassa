// Recording money: one form, one key, one entry. What is posted, where and on which day is the server's to decide and to refuse.
// Nothing here is kept for later: without a connection it is not recorded, and the person is told so.
import 'package:flutter/material.dart';

import '../core/api.dart';
import '../core/app.dart';
import '../core/l10n.dart';
import '../core/qty.dart';
import '../manage/common.dart';
import '../ui/kit.dart';

/// "12.5" → "12.500"; null for anything that is not an amount above zero with at most three decimals.
String? money(String text) {
  final v = milli(text);
  return v == null || v <= 0 ? null : fils(v);
}

/// 12500 → "12.500"
String fils(int v) => '${v < 0 ? '-' : ''}${v.abs() ~/ 1000}.${(v.abs() % 1000).toString().padLeft(3, '0')}';

/// The calendar's day in Kuwait: the books and the bank go by it, not by the shop's long day.
DateTime calendarToday() {
  final d = DateTime.now().toUtc().add(const Duration(hours: 3));
  return DateTime(d.year, d.month, d.day);
}

/// The legal entity whose books are open: the chosen branch's, or that of the branch in use.
int entityOf(App a, [int? branch]) => (a.branches.where((b) => b['id'] == branch).firstOrNull ?? a.branch!)['legal_entity'] as int;
bool allBranches(App a) => a.membership?['all_branches'] != false;

/// The request itself was looked at and refused, so nothing was recorded. Being signed out, sent away at the door or answered by a
/// broken server says nothing about a copy that was sent before.
bool refused(ApiError e) => const {400, 404, 409, 422}.contains(e.status) && !e.code.startsWith('idempotency_');

/// The server may have recorded it and nobody heard the answer.
bool unanswered(ApiError e) => e.status == 0 || e.status == 408 || e.status >= 500 || e.code == 'idempotency_in_progress';

/// A form for one entry. Its key never changes, so sending it again cannot record it twice. After a request without an answer the
/// fields stay as they were sent, until there is one.
class MoneyForm extends StatefulWidget {
  const MoneyForm({super.key, required this.app, required this.title, required this.path, required this.body, required this.fields, this.help, this.sure, this.button});
  final App app;
  final String title, path;
  final String? help, button;

  /// What is asked before it is sent; null: nothing is.
  final String Function()? sure;

  /// What is sent; null while something is missing.
  final J? Function() body;
  final List<Widget> Function(BuildContext, void Function(VoidCallback) set) fields;
  @override
  State<MoneyForm> createState() => _MoneyFormState();
}

class _MoneyFormState extends State<MoneyForm> {
  final key = newKey();
  J? sent; // went out, and nobody knows what became of it
  bool leaving = false;

  Future<void> _send() async {
    final body = sent ?? widget.body()!, sure = widget.sure;
    if (sent == null && sure != null && !await ask(context, sure(), yes: widget.button ?? tr('saveIt'))) return;
    try {
      final r = await widget.app.api.post(widget.path, body, key);
      if (!mounted) return;
      toast(context, tr('saved'));
      setState(() => leaving = true);
      Navigator.pop(context, r ?? true);
    } on ApiError catch (e) {
      if (mounted) setState(() => sent = unanswered(e) || (sent != null && !refused(e)) ? body : null);
      rethrow;
    }
  }

  @override
  Widget build(BuildContext context) => PopScope(
      canPop: leaving || sent == null,
      onPopInvokedWithResult: (done, _) async {
        if (done || !await ask(context, tr('leaveUnsure'), yes: tr('leave'), danger: true) || !context.mounted) return;
        setState(() => leaving = true);
        WidgetsBinding.instance.addPostFrameCallback((_) { if (context.mounted) Navigator.pop(context, true); });
      },
      child: Scaffold(
          appBar: AppBar(title: Text(widget.title)),
          body: ListView(padding: const EdgeInsets.all(16), children: [
            if (widget.help != null) Padding(padding: const EdgeInsets.only(bottom: 12), child: Text(widget.help!, style: TextStyle(color: muted))),
            if (sent != null)
              Card(child: Padding(padding: const EdgeInsets.all(14), child: Row(children: [Icon(Icons.sync_problem, color: amber), const SizedBox(width: 12), Expanded(child: Text(tr('unsure')))]))),
            AbsorbPointer(
                absorbing: sent != null,
                child: Opacity(
                    opacity: sent != null ? .6 : 1,
                    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                      for (final f in widget.fields(context, setState)) Padding(padding: const EdgeInsets.only(bottom: 12), child: f),
                    ]))),
            const SizedBox(height: 4),
            Act(label: sent != null ? tr('sendAgain') : widget.button ?? tr('saveIt'), enabled: sent != null || widget.body() != null, run: _send),
          ])));
}

class AmountField extends StatelessWidget {
  const AmountField(this.at, this.changed, {super.key, this.label});
  final TextEditingController at;
  final VoidCallback changed;
  final String? label;
  @override
  Widget build(BuildContext context) => TextField(
      controller: at, textDirection: TextDirection.ltr, keyboardType: const TextInputType.numberWithOptions(decimal: true), onChanged: (_) => changed(),
      decoration: InputDecoration(labelText: '${label ?? tr('amount')} (${tr('kwd')})', errorText: at.text.trim().isEmpty || (milli(at.text) ?? -1) >= 0 ? null : tr('badAmount')));
}

class WordField extends StatelessWidget {
  const WordField(this.at, this.label, this.changed, {super.key, this.max = 80, this.ltr = false, this.must = true});
  final TextEditingController at;
  final String label;
  final VoidCallback changed;
  final int max;
  final bool ltr, must;
  @override
  Widget build(BuildContext context) => TextField(
      controller: at, maxLength: max, textDirection: ltr ? TextDirection.ltr : null, onChanged: (_) => changed(),
      decoration: InputDecoration(labelText: must ? label : '$label (${tr('optional')})', counterText: ''));
}

class DayField extends StatelessWidget {
  const DayField(this.label, this.value, this.onChanged, {super.key, this.future = false});
  final String label;
  final DateTime? value;
  final bool future;
  final void Function(DateTime) onChanged;
  @override
  Widget build(BuildContext context) => InkWell(
      onTap: () async {
        final t = calendarToday();
        final v = await showDatePicker(context: context, initialDate: value ?? t, firstDate: DateTime(2020), lastDate: future ? addDays(t, 730) : t);
        if (v != null) onChanged(DateUtils.dateOnly(v));
      },
      child: InputDecorator(
          isEmpty: value == null, decoration: InputDecoration(labelText: label, suffixIcon: const Icon(Icons.calendar_today, size: 18)), child: value == null ? null : Ltr(iso(value!))));
}

class Choice<T> extends StatelessWidget {
  const Choice(this.label, this.value, this.options, this.onChanged, {super.key});
  final String label;
  final T? value;
  final List<(T, String)> options;
  final void Function(T) onChanged;
  @override
  Widget build(BuildContext context) => DropdownButtonFormField<T>(
      initialValue: value, isExpanded: true, decoration: InputDecoration(labelText: label),
      items: [for (final (v, name) in options) DropdownMenuItem(value: v, child: Text(name, overflow: TextOverflow.ellipsis))],
      onChanged: (v) { if (v != null) onChanged(v); });
}

/// Takes back a document entered by mistake: the server reverses it, today, and keeps it as cancelled.
Future<bool> takeBack(BuildContext c, App app, String path, String what) async {
  final why = TextEditingController();
  final r = await go<dynamic>(c, MoneyForm(
      app: app, title: tr('takeBack'), path: path, help: '$what\n${tr('takeBackHelp')}', button: tr('takeBack'), body: () => why.text.trim().length < 3 ? null : {'reason': why.text.trim()},
      fields: (_, set) => [WordField(why, tr('reason'), () => set(() {}), max: 200)]));
  return r != null;
}
