# Working without a connection

| | KUW1 (`pda`) | KUW1 POS (`pos_tablet`) | Web till for shops |
|---|---|---|---|
| Kept and sent later | Stock movements and counting scans | Sales | Sales, counts |
| Protection against doubles | One `Idempotency-Key` for the life of the movement | A number per device and a signature, checked by the server | The same |
| Order | One at a time, oldest first | One at a time, oldest first | The same |
| Refused later | Stays, with the reason, until the person decides | Goes to the manager's review | The same |
| Belongs to | Person and company | Device, branch and company | The same |
| Another person signs in | Cannot see or send it | The device sends its own receipts | The same |
| Details | [PDA application](../retail/PDA_APPLICATION.md) | [decision D-013](../DECISIONS.md) | [Offline architecture](../retail/OFFLINE_ARCHITECTURE.md) |

Need a connection, always: approvals, the day, anything about money other than an offline sale, returns, gift cards, sales on account.

## Phase 1
Signing a device out, or refusing an old version, does not touch what waits on it. It is sent when the same person signs in again, or after the update. The strip above every screen says how many wait or failed and opens the list, also from another workspace.

## Phase 3: the till for shops
- **Prices** come from the saved copy of the branch's goods, by the same rules as the web till. Both must reach the server's totals on the same 60 carts (`frontend/src/offline/parity.json`).
- **A sale without an answer.** Before a sale is sent, its body and key are kept in the system's encrypted storage. If no answer comes, the till shows only that sale: send it again with the same key, or keep it on the device. Kept on the device, the receipt carries the first key as `attempt`, so the server never makes two invoices. It survives closing the app.
- **An answer that refuses** (a price changed, stock ran out) frees the cart; nothing was sold.
- **Refused receipts** stay whole on the device with the reason and can be sent again. The sync screen has no way to delete one.
- **The connection** is asked for every 30 seconds. Growing pauses are not used: one small question is sent, and receipts only when it is answered.
- **An unanswered sale is freed only by an answer about that sale:** being signed out, a lost permission, too many requests or a server error leave it waiting. If the device cannot read it, the till says so and sells nothing until it can, or until someone has checked the invoices. A cart keeps its request's key when the app is opened again.
- **A receipt joined to the first request's invoice is compared with it** (total, goods, payment, customer); any difference goes to a manager for review.
- **Signing out** removes the customer and the note from the cart on the counter; the goods, the waiting receipts and an unanswered sale stay.
- **Not encrypted by the app:** the waiting receipts and the saved goods and customers rely on the device's own encryption. The signing secret, the session and an unanswered sale are in the system's encrypted storage.
- Needs internet: returns, exchanges, gift cards, store credit, on account, serial numbers, changing a price. The rules are in the [offline document](../retail/OFFLINE_ARCHITECTURE.md).

## Still to do
A screen that shows the state of all queues together (sync centre) with the last successful time; growing pauses between tries (today a fixed interval and every return of the connection); encryption of the waiting movements on the phone; all in the KUW1 app.
