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

## Still to do
A screen that shows the state of all queues together (sync centre) with the last successful time; growing pauses between tries (today a fixed interval and every return of the connection); encryption of the waiting movements on the phone; the same queue for the shop till in Phase 3.
