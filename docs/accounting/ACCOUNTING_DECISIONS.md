# Accounting decisions: where each one stands

From the owner's brief of December 2026. "Tested" means automated tests on synthetic data. Nothing here has been approved by an accountant.

| Decision | State | Done | Remaining |
|---|---|---|---|
| 01 Revenue and packages | Tested, in part | Profit from the ledger; deferred revenue report agreeing with the documents; value fixed at sale | Extension, partial refund, mixed packages |
| 02 Treasury | Tested, in part | `TREASURY_ARCHITECTURE.md`: safes, petty cash, bank deposits, cash in transit, approval, cancelling | Several bank accounts, attached documents, a deposit the bank credits for another amount |
| 03 Offline sales after closing | Tested | `OFFLINE_RECONCILIATION.md`: a certain match is settled by itself, the rest waits for a second person | Cashier and shift inside the signed receipt |
| 04 Fixed assets | Not started | An asset entered by mistake can be cancelled | Supplier credit and payments, sale, disposal, impairment |
| 05 Years and periods | Tested, in part | Next year opened ahead, no overlaps, no early closing | Soft close, approval of reopening |
| 06 Entries made by documents | Tested | Not reversible from the journal screen or by any service but the document's own | Reversals listed in O-14 |
| 07 Cashier float | Tested | Opening cash compared with the last count; each difference has a source or a manager's approval | Tablet screen for the source |
| 08 Closing checklist | Tested, in part | `FINANCIAL_CLOSING.md` | Quarter, second approver, bank |
| 09 Return of a package session | Not started | | Needs the answers below |
| Section 24, stock rounding | Tested | `INVENTORY_COSTING.md` | Clearing differences from before; checks with the retail branch |
| Sections 16–54 | Not started, except where the register says otherwise | `check_books` (32), one posting service (41) | In the brief's order of phases |

## For the accountant

Until each is answered the system keeps the behaviour in the middle column.

| Question | Today |
|---|---|
| When a package expires, may the unused part become revenue? When, and under which contract terms? | Stays owed to the customer, shown apart |
| A used package is cancelled: is the refund the unused sessions at their sale value, or at the full service price for those used? | Not possible in the system |
| A session is returned after its commission was paid: is it recovered from the employee, and how? | Not possible in the system |
| A deposit kept after a no-show: revenue or other income? | Other income |
| Loyalty points: a discount when used, or a liability when earned (IFRS 15 material right)? | Discount when used |
| Inventory costing: is weighted average confirmed? | Weighted average |
| Opening cash nobody can explain: cash over/short? | Cash over/short, after a second person approves |
| Do KNET and gateway fees belong to the month of the sale or of the settlement? | Settlement |
