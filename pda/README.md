# Qassa Retail

Stock work on Android handhelds and phones (and iPhone where it suits), and the manager's day: sales, shifts, alerts and approvals.
One app; each person sees the part their company switched on (`pda`, `management_app`) and their permissions allow.

    flutter pub get && flutter analyze && flutter test
    flutter run                       # address of a test server: http://10.0.2.2:8000 from the Android emulator
    flutter build apk --release       # android/key.properties needed for a build that is handed out

`lib/core/errors_gen.dart` is written by `python3 ../scripts/gen_pos_errors.py pda` from the dashboard's texts. How it works, what stays on the
device and what still needs a real device: `docs/retail/PDA_APPLICATION.md`.
