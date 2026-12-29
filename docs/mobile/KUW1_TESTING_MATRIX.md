# What was tested, and how

| Kind | KUW1 (`pda`) | Shared look | Server | KUW1 POS | KUW1 Customer |
|---|---|---|---|---|---|
| Automated | 57 tests | 6 tests; scanners 1 | whole suite, PostgreSQL | 47 tests | 24 tests |
| Arabic and English, light and dark, 320 and 800 wide, text at 130 % | Yes, automated | contrast, direction, less motion | — | No | Yes, automated: both languages in KUW1's look and a company's, dark, 320 wide, text at 160 %. No tablet size |
| In a browser against a local server with made-up data | Owner, stock keeper and cashier; Arabic, light and dark; the first screens in English | — | Yes | No | A kids' salon and a shop; light and dark; both languages; KUW1's look and a company's. Placing a booking was not repeated there |
| The shop till in Arabic and English on 360×640, 412×915, 800×360, 1280×800 and 800×1280 | — | — | — | Yes, automated: a whole sale on each; light only | — |
| Against a local server, by the app's own code | — | — | — | Salon: sale, return, installment, offline, PIN, permissions. Shop: two payments, repeated request, held cart, return, exchange, offline sale. `check_books` agreed for the six made-up companies afterwards | — |
| Android emulator | Version 1.2.0 starts without errors (29 December 2026, Android 11); nothing beyond the first screen was tried | — | — | Version 1.10.0, the same day and the same limit | No |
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

## By hand on the first real till
1. A shop's tablet and a phone: sell by scanner and by camera; print; the drawer opens for cash only.
2. Turn the connection off in the middle of "Complete the sale". The till must show that one sale and nothing else. Turn it on and send again: one invoice.
3. Sell three times without internet, close the app, open it, connect: three invoices in order.
4. Return one of two pieces, then exchange the other. Compare the drawer, the stock and the day's report with the dashboard.
5. A salon's tablet: the same sale, return and closing as before the update.

| Device | System | Date | Result |
|---|---|---|---|
| — | — | — | none yet |
