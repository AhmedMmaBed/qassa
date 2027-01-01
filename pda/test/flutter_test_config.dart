import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:kuw1_storage/kuw1_storage.dart';

/// Tests of screens cannot wait for files: the goods are kept in memory, a new one for each test.
Future<void> testExecutable(FutureOr<void> Function() main) async {
  setUp(() => JsonFiles.memory = {});
  await main();
}
