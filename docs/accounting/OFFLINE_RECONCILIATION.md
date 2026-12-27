# Offline sales that arrive after the drawer was counted

Decision 03 of the owner's brief. Code: `apps/pos/services/late_cash.py`, table `pos_latecash`. Tested on synthetic data; not approved by an accountant.

## The problem
A cash sale of 10 is made without internet. The shift is counted: 0 expected, 10 found, and the overage of 10 is approved. Then the sale
arrives and puts 10 in the drawer account again: 20 in the books, 10 in the drawer.

## What happens now
The count always stands. The sale posts as it happened, and its cash is taken off the drawer once:

| Event | Debit | Credit | Date |
|---|---|---|---|
| `cash.late_sale` (source `pos.late_cash`) | Cash over/short | Cash drawer | Day the shift was counted; if that month is closed, the day of approval |

The shift, its expected and counted cash, its difference and that difference's entry are never changed. The shift report shows the late
receipts and what is left of the difference.

## By itself, or by a person
It is settled by itself only when **all** of these hold. The amount alone is never enough.
- The signed receipt was made while that shift was open, and its time agrees with the numbers of the device's other receipts and with
  the day the device was registered.
- The drawer is known: the device names its counter, or only one drawer of the branch was open then.
- The shift has an overage, approved or waiting, that covers all of the sale after what earlier late sales used.
- The month in which the shift was counted is open.

Everything else waits on the "Offline receipts" screen for someone with `cash.variance.approve` who did not open or close the shift or
send the receipt. What no overage covers becomes a shortage of the shift. Closing the month is blocked meanwhile (`late_cash_waiting`).

## Safety
- One settlement per receipt (one-to-one) and one entry per settlement (`uniq_je_source_event`). The shift row is locked, so two devices
  cannot use the same overage.
- The sale, its settlement and both entries are one transaction: a crash leaves nothing, and the device sends the receipt again.
- Resending, and receipts out of order, change nothing.
- The database refuses to change or delete a settlement, or to undo one.
- A sale of a closed month stays in conflict until an authorised person reopens the month; the sale's date never changes.
- `check_books` counts what is waiting, and reports a settlement without its entry.

A cash sale made when no drawer was open (another till had just closed it) used to stay in conflict for good. It now belongs to the last
shift counted before it, and always waits for a person.

## Limits
- The time of a sale is the device's clock. A receipt is accepted up to 7 days old and 5 minutes ahead.
- The user kept on a receipt is whoever was signed in when it was sent. The till does not yet write the cashier or the shift inside the
  signed receipt.
- What was settled, by itself or by a person, is listed under "Late cash" on the offline receipts screen.
- A match says the money was counted, not who put it there: an overage with another cause would be used the same way.
- Late sales received before this version are not touched. `check_books` still shows them as a drawer difference.
