import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:kuw1_storage/kuw1_storage.dart';

void main() {
  late Directory dir;
  setUp(() => JsonFiles.root = dir = Directory.systemTemp.createTempSync());
  tearDown(() => dir.deleteSync(recursive: true));

  test('kept, replaced, and read back; another name is another copy', () async {
    final f = JsonFiles('goods');
    expect(await f.read('a'), isNull);
    expect(await f.write('a', {'n': 1, 'ar': 'صنف'}), isTrue);
    expect(await f.write('a', {'n': 2, 'ar': 'صنف'}), isTrue);
    expect(await JsonFiles('goods').read('a'), {'n': 2, 'ar': 'صنف'});
    expect(await f.read('b'), isNull);
    expect(dir.listSync(recursive: true).whereType<File>().length, 1); // no half-written file left behind
  });

  test('a broken file is no copy, and is replaced by the next one', () async {
    final f = JsonFiles('goods');
    await f.write('a', 1);
    File('${dir.path}/goods/a.json').writeAsStringSync('{"half');
    expect(await f.read('a'), isNull);
    await f.write('a', 3);
    expect(await f.read('a'), 3);
  });

  test('cleared by the start of the name, or all', () async {
    final f = JsonFiles('goods');
    for (final n in ['x-1', 'x-2', 'y-1']) {
      await f.write(n, n);
    }
    await f.clear('x-');
    expect([await f.read('x-1'), await f.read('x-2'), await f.read('y-1')], [null, null, 'y-1']);
    await f.clear();
    expect(await f.read('y-1'), isNull);
    await JsonFiles('never').clear();
  });

  test('clearing waits for a copy that is being written', () async {
    final f = JsonFiles('goods');
    final writing = f.write('a', List.filled(200000, 'goods')), clearing = f.clear();
    expect(await writing, isTrue);
    await clearing;
    expect(dir.listSync(recursive: true).whereType<File>(), isEmpty);
  });

  test('no place for files: says so and does not throw', () async {
    JsonFiles.root = Directory('${dir.path}/file');
    File('${dir.path}/file').writeAsStringSync('');
    expect(await JsonFiles('goods').write('a', 1), isFalse);
    expect(await JsonFiles('goods').read('a'), isNull);
  });
}
