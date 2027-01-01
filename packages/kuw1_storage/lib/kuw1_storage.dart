/// Large copies kept on a device, each in a file of its own: the app's settings are one file that is rewritten whole on every change,
/// so a shop's goods do not belong there. Nothing secret goes here; that is for the system's encrypted storage.
library;

export 'src/none.dart' if (dart.library.io) 'src/files.dart';
