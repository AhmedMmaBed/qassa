# KUW1: handheld and management app

This page is about the stock work. Workspaces, notifications, devices and the look are in [docs/mobile](../mobile/KUW1_MOBILE_ARCHITECTURE.md).

Flutter app in `pda/` (Android and iOS, `com.qassa.qassa_retail`), separate from the salon customer app (`mobile/`) and the salon till
(`pos_tablet/`), neither of which was changed. It talks to the same API as the dashboard, with the same session, permissions and checks.

## Who sees what
| Part | Company feature | Permission |
|---|---|---|
| Stock work | `pda` | `inventory.view`, then per task: `inventory.purchase` receive, `inventory.count` count, `inventory.transfer` transfer and move, `inventory.adjust` damaged and missing |
| Day summary | `management_app` | `pos.invoices.view`; profit, shifts, customers, debts and stock alerts each need their own permission |
| Approvals | `management_app` | the approve permission of each kind |

Both features are off by default and must be in the plan (or granted). A member can also be tied to **places** (Users → goods places): chosen
warehouses or the shop floor. The server applies this to every list and movement, so hiding a button in the app is never the protection.

## What it does
Sign in (with two-step verification), company, branch and place; product, price and stock lookup; receiving on an order or without one;
counting; transfer request, sending and receiving; moving inside the branch; damaged, expired, missing and used goods; expiry and batch lookup;
serial numbers with their history; labels; tasks; the person's own movements. For managers: the day against the day before and the same weekday, branches,
open shifts and cash, payments, best sellers, stock alerts, supplier and customer balances, and approval of purchase requests, orders, transfers,
count differences and drawer differences.

Tasks are given in the dashboard (Stock → Tasks) to one person or to anyone who may work in that place, and may point at a count, an order or a transfer.

## Scanning
1. A scanner that types (USB, Bluetooth, most built-in engines): recognised by its speed on any screen, or typed into the scan field.
2. A built-in engine that sends an Android broadcast: chosen in Settings. Presets for Zebra DataWedge, Honeywell, Sunmi, Urovo, Newland and iData come from
   the makers' documentation; "another device" takes any action and field name. For Zebra and Honeywell the device profile must be set to send
   `com.qassa.retail.SCAN`.
3. The camera.

Every code is cleaned (printable characters, at most 64) and treated as something a person typed. Any app on the device can send such a broadcast, which is
no more than typing a code: it can never confirm a movement.

## Without a connection
- Every stock movement is written to the device first and sent with one Idempotency-Key, so a lost answer or a closed app neither loses it nor books it
  twice. It waits also when the session has ended.
- What the server refuses later stays in History, with the reason, until the person tries again or deletes it. Nothing is dropped in silence. A document
  whose step is waiting cannot be done a second time on that device.
- Movements belong to the person and company that made them; another person signing in on the device cannot send them. Signing out with work waiting warns first.
- Counting scans wait in their own queue with their own ids; a count can be handed in only when all of them have arrived.
- Products, prices and lists opened before stay readable. Approvals, the day summary, and anything about money need a connection.

## On the device
The session is in the system's encrypted storage. Purchase costs, totals and supplier contacts are removed before a list is kept, and lists and products are
deleted at sign-out. Waiting movements are kept in the app's private storage, not encrypted; they hold products, amounts, and the unit costs typed for a receipt
without an order. Android backup is off. Only https addresses are accepted (http for a local test server).

## Labels
Sent to the printer's address on the shop's network, port 9100, in TSPL or ZPL. Name and price are drawn as a picture, so Arabic is right; the printer draws the barcode.

## State
- **Tested**: `flutter test` (scanner, quantities, waiting movements, count queue, lines, labels, a network printer stand-in, permissions, both
  languages); `backend/tests/test_retail_handheld.py`; a run of a web build of this app in a browser against a local server: receiving with a batch and serial
  number while the server was out of reach and its sending afterwards, sending a transfer, counting batches with a break in the connection, a write-off,
  approving an order, the day summary, Arabic and English.
- **Trial APK**: `.github/workflows/build-pda.yml` builds one on each change of `pda/` (debug key, no secrets, 14 days) and starts it on an Android 11 emulator: it opens on the
  address screen. Nothing further was clicked on Android.
- **Not run**: an iOS build, the Android broadcast adapter, camera scanning, a real label printer, any handheld. Not
  clicked: receiving without an order, a transfer request, taking a transfer in, moving inside the branch, handing a count in.
- **Needs an outside account**: push notifications (Firebase and Apple). Until then alerts are shown inside the app when it is open.
- **Left out**: approval of expenses, as there is no approval step for expenses in the system yet and that area is being changed on another branch.
- "Stock adjustment approval" is the approval of count differences; a direct adjustment needs `inventory.adjust` and is booked at once, with its reason.
