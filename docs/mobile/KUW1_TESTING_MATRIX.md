# What was tested, and how

| Kind | KUW1 (`pda`) | Shared look | Server | KUW1 POS | KUW1 Customer |
|---|---|---|---|---|---|
| Automated | 57 tests | 6 tests | whole suite, PostgreSQL | baseline only | baseline only |
| Arabic and English, light and dark, 320 and 800 wide, text at 130 % | Yes, automated | contrast, direction, less motion | — | No | No |
| In a browser against a local server with made-up data | Owner, stock keeper and cashier; Arabic, light and dark; the first screens in English | — | Yes | No | No |
| Android emulator | Version 1.2.0 starts without errors (29 December 2026, Android 11); nothing beyond the first screen was tried | — | — | No | No |
| Android phone, tablet, handheld | **Not done** | — | — | **Not done** | **Not done** |
| iPhone, iPad | **Not done**; no iOS build was run | — | — | **Not done** | **Not done** |
| Printer, scanner, drawer | **Not done** | — | — | **Not done** | — |
| Real Firebase | **Not done**; the sender is tested against a pretend service | — | — | — | — |

The browser is not Android: storage, scanner, camera and notifications behave differently there.

## By hand on the first real phone
1. Start it: blue screen, bars, falcon, sign-in. It must not feel like waiting.
2. Sign in as an owner. Compare today's figures with the dashboard.
3. Ask for a purchase in the dashboard. Within three minutes the bell shows it; open it and decide.
4. Turn the connection off: the red strip, and work that waits. Turn it on: it is sent once.
5. Settings → devices: sign another phone out. It must ask for the password.
6. Change to dark and to English, and set the phone's text to large.

| Device | System | Date | Result |
|---|---|---|---|
| — | — | — | none yet |
