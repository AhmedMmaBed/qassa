# Printers, drawers, scales, scanners and customer screens

Features `hardware` and `customer_display`, both off by default. Screens: Devices, Print labels, and the customer's screen.
**No real device was available while building this. Nothing here has been run on a physical printer, drawer or scale.** The bytes were
checked by tests, and receipts and labels were sent through the bridge to a pretend printer and turned back into pictures.

## Ways to connect
| Way | Reaches | Needs |
|---|---|---|
| Browser print window | any printer of the computer | nothing |
| Tablet app | the printers the app supports | the Qassa tablet app |
| USB (WebUSB) | receipt and label printers | Chrome or Edge. On Windows usually the WinUSB driver |
| Serial (Web Serial) | scales, serial printers | Chrome or Edge on a computer |
| Bridge program | network printers, shared printers | `bridge/` running on the shop's computer |
| Keyboard | barcode scanners | a scanner that ends with Enter |

A page may open a USB or serial device only after a person picks it once in the browser's own list. The settings of a device are on the server, for one
register or the whole branch; which physical device it is stays on that computer.

## What is sent
* **Receipts:** ESC/POS. The receipt is drawn as a picture (`GS v 0`), so Arabic does not depend on the printer's letters. 80 mm (576 dots)
  and 58 mm (384). Cut `GS V 66 0`, drawer pulse `ESC p 0 25 250` on cash sales.
* **Labels:** ZPL or TSPL at 203 or 300 dpi. Words as a picture, barcode drawn by the printer: EAN-13, EAN-8, UPC-A (as EAN-13) or Code 128.
* **Scales:** a line of text such as `ST,GS,+  1.250kg` or `S S  1.250 kg`, sent by itself or after `W`, `S`, `SI` or `ENQ`. Only a settled weight is
  taken. Overload, negative weight or a line without a unit is refused. Binary protocols are not supported.
* **Scale labels** (price or weight inside the barcode) are read by the till since phase 3.

If a printer fails, the till says why and opens the browser's print window. The sale is already saved. The result of each test and each failure is kept for 90 days in the device's log.

## Bridge program
A small Go program without other packages; see `bridge/README.md`. Its limits are its protection:
* it listens on `127.0.0.1` only, and refuses any other host name (another site cannot point its name at it);
* it answers only the dashboard addresses in its file, and only with its key;
* it prints only on printers named in its file. A page can never give it an address;
* at most 4 MB a job; it never creates files.

Chrome asks the person once whether the site may reach programs on this computer. The program is not signed, so Windows will warn about it. There is no installer yet.

## Customer's screen
Shows items, quantities, prices, offers and the total, then a thank-you with the change. Never a customer's or cashier's name, phone, points or cost: the server accepts no other fields.
* **Second window** on the till's computer: works without internet, needs no key.
* **Separate device:** a link with a random key, shown once and stored only as a hash. Removing the screen ends it at once. It asks the server every 1.5 seconds. The server keeps what is shown for ten minutes, in memory only.

## Before promising a model to a shop
Test on the real device: a long Arabic receipt, the cut, the drawer, 20 receipts in a row, a label of the shop's size scanned by its scanner, and ten weights compared
with the scale's own display. Write the model, firmware and connection here.

| Device | Connection | Result |
|---|---|---|
| — | — | none tested yet |
