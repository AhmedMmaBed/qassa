# Security of the apps

What the apps rely on. Findings and their state are kept with the security review, not here.

| Subject | How |
|---|---|
| Session | On the server, 12 hours, ended by signing out, by a password change, or from the list of devices |
| On the phone | The session is in the system's encrypted storage. No password is kept. Android backup is off |
| Company and branch | Chosen by the app, checked by the server on every request |
| Screens | Hiding is for order only. A notification opens a screen only if the person is offered it, and the screen's own address checks again |
| Devices | A person sees and ends only their own. The app makes up the device's id; no hardware number is read. The list shows model, version and last use |
| Old versions | `QASSA_APP_MIN_VERSIONS` (empty by default) stops versions below a number. Waiting work stays |
| Notifications on a locked screen | The company's name and a general sentence. No amount, number or person |
| Records | Registering, signing out a device and approvals are in the audit log |
| Links and web pages | No page of the dashboard is opened inside the app, and no session is ever part of an address |

## Tests
`backend/tests/test_management_app.py`: another company's notifications, another branch, a permission taken away, a feature switched off, someone else's device, a till's PIN session, a signed-out device, a device that changes hands, limits on what a device may send. `pda/test/management_test.dart`: a notification that leads nowhere for this person, a workspace taken away, a refused version.

## Not built
Unlocking with fingerprint or face; asking for the password again before a sensitive step; a warning on rooted phones. None of them replaces a check on the server.
