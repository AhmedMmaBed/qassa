import 'package:url_launcher/url_launcher.dart';

const privacyUrl = 'https://kuw1.com/privacy';

/// Both stores ask for the privacy policy inside the app as well as on the listing. Opens in the browser, never inside the app.
Future<void> openPrivacy([String url = privacyUrl]) => launchUrl(Uri.parse(url), mode: LaunchMode.externalApplication);
