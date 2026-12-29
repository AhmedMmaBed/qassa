# Treasury and the cashier's float

Decisions 02 and 07 of the owner's brief. Code: `apps/accounting/services/treasury.py`, on top of the drawer the till already kept
(`pos.CashSession`). Tested on synthetic data; not approved by an accountant.

## Places

| Place | Account (role) | Kept by |
|---|---|---|
| Drawer | 1101 `CASH_DRAWER` | branch, and register when the branch has several |
| Safe | 1106 `CASH_SAFE` | branch; the main safe is the balance without a branch |
| Petty cash | 1107 `PETTY_CASH` | branch |
| On its way to the bank | 1108 `CASH_IN_TRANSIT` | company |
| Bank | 1102 `BANK`, or one bank under it (CHART_OF_ACCOUNTS.md) | company |
| Owner | 3301 `OWNER_CURRENT` | company |

The three new accounts are added to a company the first time one is used. KNET and gateway clearing stay as they were (settlements).

## Events (`source_type`: `cash_transfer`, `pos.cash_session`)

| Event | When | Debit | Credit | Date |
|---|---|---|---|---|
| `moved` | A move is recorded, or approved if it had to wait | Destination, or cash in transit for a deposit without its slip | Source | Day of the move |
| `banked` | The bank slip is recorded | Bank | Cash in transit | Slip date |
| `cash.opening_variance` | A manager approves an opening difference nobody can explain | Drawer or cash over/short | The other one | Day the shift opened |
| `reversed` | A move is cancelled | as posted, reversed | | Day of the cancellation |

No event touches revenue, expenses (other than cash over/short) or a customer. One event is posted once (`uniq_je_source_event`).

## Rules

- **Expected cash** = opening cash + cash received − refunds − tips − suppliers − expenses + moved in − moved out
  (`sales.drawer_movements`; each movement is in one kind only). The shift report prints the same lines.
- A move cannot exceed what its place holds. Moves of one company are taken one after the other, so the same cash is not moved twice.
- **Approval.** Permission `cash.variance.approve`; the main safe and the bank also need access to every branch. Without a limit
  (Settings → `transfer_limit` empty): a cashier's move waits, a manager's does not. With a limit: up to it a cashier moves cash alone,
  above it everyone needs a second person. Nobody approves their own. The approver must have access to the branch the money leaves.
- Recording the bank slip needs `cash.variance.approve` or `accounting.journal.post`. A slip entered by anyone else is kept as the
  reference, and the deposit stays in transit until it is confirmed.
- A member without `cash.variance.approve`, `accounting.view` or `accounting.journal.post` sees the drawer's moves and their own requests only.
- **Several registers in a branch.** Each is a drawer of its own: its count, its opening difference, its moves and what waits for approval.
  The ledger keeps one drawer account per branch, checked against all of them together (`drawer_in_books`). A move between two drawers of a
  branch is allowed and leaves that account as it was. Without the approval permission it always waits, and so does a move of a drawer
  whose open shift belongs to someone else, whatever the limit. With several drawers and none named the move is refused (`register_required`).
- **Before the treasury** a shop's till recorded cash to and from the safe without an entry (`pos.CashMovement`). Those rows are kept and still
  counted; new moves are transfers.
- A shift cannot be closed while a move of its drawer waits.
- **Cancelling** reverses the entries. Refused once the drawer was counted, or the money has left its destination: record a move back.
  Cancelling a posted move needs access to both places (a deposit in transit: the one it left), and above the limit also `org.manage`.
- The same slip number, amount and date is refused twice for a company.
- Moves of a drawer are dated today. Cash is not moved between two legal entities here.
- The database keeps amount, places, dates and people as recorded, and a status never goes back (`accounting/0012`).

## Opening a shift

Opening cash is compared with the last count and with what moved since. Before a branch's first shift it is compared with the drawer's
balance in the books, so an opening balance is not entered again. A difference names its other side (safe, main safe, petty cash, bank,
owner) and becomes a transfer: at once for someone who may approve it, otherwise when a manager does. The manager may correct what the
cashier said. "Not known" always waits, and becomes cash over/short.

A till from before this rule sends no source: it still opens, and its difference waits as "not known".

## Existing companies

No old row or entry is changed. Floats used before this version were never in the books, so `check_books` and the closing checklist will
show the drawer differing by them. The accountant decides on the correcting entry; `CASH_DRAWER` takes manual entries. A manual entry on
the drawer during a shift does not change what the cashier is expected to count: use a move instead.

## Not built

Several bank accounts and moves between them, attached files (only a reference and a note), a deposit credited for another amount than
sent, cash between branches shown as on its way (it arrives at once), and the tablet screens for moving cash and naming the source.
