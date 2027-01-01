/// Where there are no files (a browser): nothing is kept, and everything is read from the server again.
class JsonFiles {
  JsonFiles(this.folder);
  final String folder;
  static Object? root;
  static Map<String, String>? memory;
  Future<Object?> read(String name) async => null;
  Future<bool> write(String name, Object? value) async => false;
  Future<void> clear([String prefix = '']) async {}
}
