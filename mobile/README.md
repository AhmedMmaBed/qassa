# Qassa customer app

Booking app for salon customers (Android, iPhone, iPad, and the web app on each salon's address).

- One app for all salons: the customer enters the salon's code or link once. `--dart-define=SALON_SLUG=…` locks a build to one salon (`salons/`, `tool/salon_app.py`).
- Run: `flutter run --dart-define=API_URL=http://localhost:8000`
- Check: `flutter analyze --no-fatal-infos && flutter test`
- Store files: the **Store build** workflow. Everything about the stores: [docs/store](../docs/store/README.md).
