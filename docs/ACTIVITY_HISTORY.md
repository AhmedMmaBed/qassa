# Activity history (السجل)

Who did what, and when, on each record. Everything is read from the one audit log (`backend/apps/audit`): append-only, chained per company. There is no second history table, and no screen can change or delete a row.

## How it works
- `GET /api/v1/history/<kind>/<id>` returns the history of one record with what belongs to it, newest first. Needs `audit.view`, the permission of the record's own screen, and its branch.
- `apps/audit/services/history.py` decides what leaves the log:
  - `ACTIONS`: the values of each action that may be shown. Anything not named there is not returned. An action that is not listed comes back as "other": someone, some time, no values.
  - `KINDS`: which records have a history, how the record is opened, which other records belong to it, and what the record says itself when the log has no row (marked "from the record").
- `GET /api/v1/history` is the company's whole log, newest first, for the page "Activity" (`/activity`); `GET /api/v1/history/choices` gives the people and kinds it can be narrowed to. `apps/audit/services/company.py` decides what each person sees:
  - `AREAS`: every action belongs to one area and asks for the permission of its own screen. An action in no area is "other", for whoever runs the whole company (`org.manage`, all branches).
  - `RECORDS`: where the branch of each record is, and its number or name. A row whose branch is unknown is not shown to someone limited to branches, and stock rows are not shown to someone limited to some stores.
  - The automatic entries of invoices and purchases are left out: the invoice or purchase is there itself. Manual entries are shown.
  - Days are calendar days in Kuwait, like the times shown.
  - Measured on 1,000,000 made-up rows of one company: first page 9 ms, slowest filter 0.25 s. No new index.
- IP addresses, the platform's own actions and the names of platform staff are never returned. Platform staff appear as "platform support".
- The web has one component: `<HistoryButton kind="invoice" id={id} />` (`frontend/src/history/History.tsx`). Words are in `hist` of `ar.json` and `en.json`.

A new action: its name in `ACTIONS` and in an area of `AREAS`, and its words in both languages; tests fail when one of them is missing.

To add a record: an entry in `KINDS`, its actions in `ACTIONS`, their words in both languages, the component on its page, and tests like those of `tests/test_activity_history.py`.

## What is logged today
"Edited" says whether the log holds the value before the change as well as after.

| Page | Record (`object_type`) | Logged | Missing |
|---|---|---|---|
| Invoices | `Invoice`, `CreditNote`, `BadDebt`, `InstallmentPlan`, `OnlinePayment`, `OnlineRefund`, `GiftCard`, `OfflineSale`, `LateCash` | issue, collect, return, refund, exchange, write-off, instalments, online payment, offline receipt, manager's card | a discount approved with a PIN is not tied to its invoice in the log (the invoice knows who); receipt sent on WhatsApp; link failed |
| Cash and shifts | `CashSession`, `CashTransfer` | open, close, difference, transfer with its steps | – |
| Quotations, held sales | `Quotation`, `HeldSale` | quotation made and cancelled, held sale cancelled | held sale saved |
| Products | `Product` | created, changed, barcodes, variants, bulk prices, write-down, stock adjusted (`StockMove`) | **which fields changed** (old and new prices are kept in `PriceChange`, to be shown from there); pictures |
| Product lists | `ProductCategory`, `Brand`, `Unit` … | – | everything |
| Services | `ServicePrice` | price set | service or category created or edited (the old price is the earlier `ServicePrice`) |
| Stock | `StockCount`, `StockTransfer`, `Batch`, `Warehouse` | counts, transfers, batches, serials, warranty, warehouses | shelf locations |
| Purchasing | `PurchaseRequest`, `PurchaseOrder`, `GoodsReceipt`, `PurchaseInvoice`, `SupplierBill` | every step and its approval, sending back, debit notes, landed cost | **payment of a supplier** (only its journal entry) |
| Suppliers | `Supplier` | names of the edited fields | created; old and new values |
| Customers | `Customer` | credit terms (before and after), merge, points | **created, edited**; addresses, children, segments |
| Offers | `Promotion`, `PriceList` | saved, deleted, codes made | **coupons, packages, loyalty settings and programs**; what changed |
| Staff | `StaffMember` | pay (before and after), sign-in, commission, tips | created and edited; schedule, time off |
| Users and roles | `Membership`, `Role` | invited, joined, changed, role permissions (before and after) | what a member had before the change |
| Accounts | `JournalEntry`, `Expense`, `FixedAsset`, `ClearingSettlement`, `FiscalPeriod`, `Account`, tax | entries, reversals, documents, closing and reopening, chart of accounts, policies | paying an expense later and depreciation (only their journal entries) |
| Settings | `SalonSettings`, `Branch` (till, features), `Register`, `HardwareDevice` | saved values | **branch or company details edited**; old values |
| Bookings | `Appointment` | created, moved, every status | – |

Found by following the code of each write endpoint to `record()`; a row is checked again when its page is done.

## Sensitive values, for the next pages
| Value | Where | Who |
|---|---|---|
| Salary and commission rate | `staff.pay_changed` | `staff.manage` or `accounting.view` |
| Cost, loss, purchase totals | `inventory.*`, journal entries | `report.view.cost_profit` |
| What the drawer should hold, and its difference | `cash.*`, `cash.late_sale.*` | as the shift's own screen (`till_blind_count`) |
| Customers' phones and emails, gift card digits, KYC, keys, IP | anywhere in `data` | never in the history |

## Order of the work
1. The endpoint, the component and invoices.
2. The company's whole log, with filters. Most actions have a name only; their values come with the page of each, below.
3. Cash and shifts, products and prices, purchasing.
4. Customers, staff, users, accounts, settings. The missing rows in bold come first.
