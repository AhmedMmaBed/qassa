# Qassa bridge

A small program for the shop's computer. The till's page uses it to print on network printers and on printers shared by the
computer, which a browser cannot reach. Printers on USB or a serial cable do not need it (Chrome and Edge reach them).

1. Build: `go build -o qassa-bridge .` (for Windows: `GOOS=windows go build -o qassa-bridge.exe .`). No other packages are needed.
2. Start it once. It writes `bridge.json` beside itself, with a new key.
3. In `bridge.json` put your dashboard's address in `origins` (`https://shop.example.com`, no path) and name the printers:
   `"receipt": "tcp://192.168.1.50:9100"`, `"label": "/dev/usb/lp0"`, or on Windows a shared printer `"\\\\localhost\\Receipt"`.
4. Start it again, and let it start with the computer. On the Devices page paste the key and press Check.

It listens on `127.0.0.1:17777` only, answers only the addresses in `origins` and only with the key, and prints only on the
printers in the file. Keep the file private. Tests: `go test ./...`. See `docs/retail/HARDWARE_INTEGRATION.md`.
