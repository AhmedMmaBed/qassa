# Devices

**No physical device has been tested.** Nothing below promises that a model works. The protocols are in [Hardware integration](../retail/HARDWARE_INTEGRATION.md).

| Device | Connection | KUW1 (`pda`) | KUW1 POS (`pos_tablet`) | Needs from the maker | Tested model |
|---|---|---|---|---|---|
| Scanner that types | USB, Bluetooth | In code, Android and iOS | In code, the same package | — | none |
| Built-in scanner | Android broadcast | In code; settings for Zebra, Honeywell, Sunmi, Urovo, Newland, iData from their documents | In code, the same package; chosen and tried in Settings | A profile on Zebra and Honeywell | none |
| Camera | — | In code | In code | — | none |
| Label printer | Network, 9100 | TSPL, ZPL | No | — | none |
| Receipt printer | Bluetooth, network | No | In code, Android | — | none in this work |
| Receipt printer | USB | No | No | — | — |
| Cash drawer | Through the receipt printer, by the standard `ESC p` command | No | In code; off until switched on in Settings | — | none in this work |
| Customer's screen | Web page | No | No; the web till has it | — | none |

Printing and the drawer start after the sale is saved. If they fail the sale stays, and the receipt can be printed again.

Before a model is promised: the test at the end of the hardware document, with its result written there.
