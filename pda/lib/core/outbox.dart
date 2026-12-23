// Every stock movement leaves through here. It is written down on the device first and sent after, always with the same
// Idempotency-Key, so a lost answer or a closed app neither loses it nor books it twice. What the server refuses later is kept
// and shown until a person decides; nothing is dropped in silence.
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';

enum JobState { waiting, failed, done }

class Job {
  Job({required this.key, required this.path, required this.body, required this.title, required this.user, required this.tenant, required this.at, this.state = JobState.waiting, this.error, this.details = const {}, this.result});
  final String key, path, title;
  final J body;
  final int user, tenant;
  final DateTime at;
  JobState state;
  String? error;
  J details;
  String? result; // the document's number, once booked

  J toJson() => {'key': key, 'path': path, 'title': title, 'body': body, 'user': user, 'tenant': tenant, 'at': at.toIso8601String(), 'state': state.name, 'error': error, 'details': details, 'result': result};
  static Job fromJson(J j) => Job(
      key: j['key'] as String, path: j['path'] as String, body: asJ(j['body']), title: j['title'] as String, user: j['user'] as int, tenant: j['tenant'] as int,
      at: DateTime.parse(j['at'] as String), state: JobState.values.byName(j['state'] as String), error: j['error'] as String?, details: asJ(j['details'] ?? {}), result: j['result'] as String?);
}

/// What became of a movement just handed over: booked now (with the server's answer), or kept until there is a connection.
class Sent {
  Sent.now(this.answer) : queued = false;
  Sent.later()
      : queued = true,
        answer = null;
  final bool queued;
  final dynamic answer;
}

class Outbox extends ChangeNotifier {
  Outbox(this.api);
  final Api api;
  static const doneKept = 60;
  List<Job> jobs = [];
  int? user;
  bool _busy = false;
  void Function(bool reached)? onNet;

  /// A movement for this very document is still on the device: doing it again would book it twice.
  bool holds(String path) => mine.any((j) => j.path == path && j.state != JobState.done);

  String get _store => 'outbox:${api.host}';

  Future<void> load() async {
    final raw = (await SharedPreferences.getInstance()).getString(_store);
    jobs = raw == null ? [] : asList(jsonDecode(raw)).map(Job.fromJson).toList();
    notifyListeners();
  }

  Future<void> _save() async {
    final done = jobs.where((j) => j.state == JobState.done).toList();
    if (done.length > doneKept) jobs.removeWhere(done.take(done.length - doneKept).contains);
    final ok = await (await SharedPreferences.getInstance()).setString(_store, jsonEncode(jobs.map((j) => j.toJson()).toList()));
    if (!ok) throw ApiError(0, 'device_full');
    notifyListeners();
  }

  /// Only the jobs of the person signed in, in the company they are in: nobody books in another's name.
  Iterable<Job> get mine => jobs.where((j) => j.user == user && j.tenant == api.tenantId);
  int get waiting => mine.where((j) => j.state == JobState.waiting).length;
  int get failed => mine.where((j) => j.state == JobState.failed).length;
  int get others => jobs.where((j) => j.state != JobState.done && !(j.user == user && j.tenant == api.tenantId)).length;

  /// Hands a movement over. A refusal while the person is still on the form comes back as an error and leaves nothing behind.
  Future<Sent> submit(String path, J body, String title, {String? key}) async {
    final job = Job(key: key ?? newKey(), path: path, body: body, title: title, user: user!, tenant: api.tenantId!, at: DateTime.now());
    jobs.add(job);
    await _save();
    try {
      final r = await api.post(path, body, job.key);
      onNet?.call(true);
      await _finish(job, r);
      return Sent.now(r);
    } on ApiError catch (e) {
      onNet?.call(!e.later);
      if (e.later || e.signedOut) return Sent.later();
      jobs.remove(job);
      await _save();
      rethrow;
    }
  }

  Future<void> _finish(Job job, dynamic r) async {
    job.state = JobState.done;
    job.error = null;
    job.result = r is Map ? r['number'] as String? : null;
    job.body.clear();
    await _save();
  }

  /// Sends what waits, oldest first. Stops at the first sign of no connection; a refused job steps aside and the rest go on.
  Future<void> flush() async {
    if (_busy || user == null) return;
    _busy = true;
    try {
      for (final job in mine.where((j) => j.state == JobState.waiting).toList()) {
        try {
          await _finish(job, await api.post(job.path, job.body, job.key));
          onNet?.call(true);
        } on ApiError catch (e) {
          onNet?.call(!e.later);
          if (e.later || e.signedOut) return;
          job.state = JobState.failed;
          job.error = e.code;
          job.details = e.details;
          await _save();
        }
      }
    } finally {
      _busy = false;
    }
  }

  Future<void> retry(Job job) async {
    job.state = JobState.waiting;
    await _save();
    await flush();
  }

  /// Given up on by the person, after being asked.
  Future<void> discard(Job job) async {
    jobs.remove(job);
    await _save();
  }
}
