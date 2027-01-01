# What was tested, and how

| Kind | KUW1 (`pda`) | Shared look | Server | KUW1 POS | KUW1 Customer |
|---|---|---|---|---|---|
| Automated | 74 tests | 6 tests; scanners 1; files 5 | whole suite, PostgreSQL | 91 tests | 24 tests |
| Every screen each person is offered, by the app's own code against a local server (`pda/test/live_screens_test.dart`, 2 January 2027) | Owner 15, accountant 11, cashier 9, stock keeper 4: nothing refused, nothing left loading | — | Yes | — | — |
| Arabic and English, light and dark, 320 and 800 wide, text at 130 % | Yes, automated | contrast, direction, less motion | — | No | Yes, automated: both languages in KUW1's look and a company's, dark, 320 wide, text at 160 %. No tablet size |
| In a browser against a local server with made-up data | Owner, stock keeper and cashier; Arabic, light and dark; the first screens in English | — | Yes | No | A kids' salon and a shop; light and dark; both languages; KUW1's look and a company's. Placing a booking was not repeated there |
| The shop till in Arabic and English on 360×640, 412×915, 800×360, 1280×800 and 800×1280 | — | — | — | Yes, automated: a whole sale on each; light only | — |
| Against a local server, by the app's own code | — | — | — | Salon: sale, return, installment, offline, PIN, permissions. Shop: two payments, repeated request, held cart, return, exchange, offline sale. `check_books` agreed for the six made-up companies afterwards | — |
| Android emulator | Version 1.3.0 starts without errors (2 January 2027, Android 11); nothing beyond the first screen was tried | — | — | Version 1.10.0, the same day and the same limit | No |
| Android phone, tablet, handheld | **Not done** | — | — | **Not done** | **Not done** |
| iPhone, iPad | **Not done**; 1.3.0 builds for iOS, unsigned, on GitHub (2 January 2027) | — | — | **Not done** | **Not done** |
| Printer, scanner, drawer | **Not done** | — | — | **Not done** | — |
| Real Firebase | **Not done**; the sender is tested against a pretend service | — | — | — | — |

## Old and new together (2 January 2027)
Made-up companies in a local PostgreSQL. "Live" is the server as it runs now (`78c53a6`); "next" is `main` (`fcb9dce`).

| Till | Live server | Next server |
|---|---|---|
| 1.8.0, the version on the salons' tablets | Sale, return, instalments, purchase, offline and PIN: passed | The same: passed |
| 1.11.0 | The same and the shop's day: passed | The same: passed |

- So the server and the tablets need not be updated on the same day, in either order.
- **The upgrade itself:** a database filled by both tills on the live version was brought to `main`: 26 migrations in 21 seconds. Every old table had the same rows, the same totals of invoices, payments and journal, and every trigger; only the list of features grew by one. `check_books` agreed for the six companies before, after, and after selling again. A rehearsal on a copy of the real database (`scripts/rehearse_upgrade.sh`) is still needed: it is far larger.
- The training test was skipped: the made-up companies are not in training.

## Speed with 20,000 products (2 January 2027)
On the development machine, not on a phone, which is several times slower.

| KUW1 | Before | Now |
|---|---|---|
| One letter typed in the search, worst case | 43 ms | 12 ms |
| The saved goods, 9 MB | Inside the app's settings, written again with every stock movement | A file of its own, read and written beside the screen |

The server's own figures, with 100,000 products, are in the [performance report](../retail/PERFORMANCE_REPORT.md).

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
