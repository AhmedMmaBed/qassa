import 'dart:io';

/// Straight to the printer on the shop's network (port 9100). Throws when it does not answer.
Future<void> sendTo(String ip, List<int> bytes) async {
  final s = await Socket.connect(ip, 9100, timeout: const Duration(seconds: 6));
  s.add(bytes);
  await s.flush().timeout(const Duration(seconds: 10));
  await s.close();
}
