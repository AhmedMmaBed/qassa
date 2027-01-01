# Inventory rules

How stock behaves once the stock features are on. A company without them (every salon today) has one place per branch and none of the screens below.

## Places
* The **shop floor** is the branch's own stock and exists without any set-up. The till sells from it only.
* A **warehouse** belongs to a branch: `storage`, `central`, `damaged` or `quarantine`. Damaged and quarantine stock has value but is not available,
  and does not count towards the reorder level.
* Each branch gets a hidden **transit** warehouse when it first sends goods. What has left and not yet arrived is there, so the stock on record always
  adds up to the inventory account.
* Shelves (`StockLocation`) say where a product lives. They hold no quantity.
* A warehouse that holds stock, or is used by an open transfer or count, cannot be switched off.

## Quantities
* Every change is a `StockMove`. No screen, import or API sets a quantity directly, and moves cannot be edited or deleted.
* `available = on hand − reserved`. Only an approved transfer reserves.
* Stock never goes below zero. The rule holds for sales, transfers, adjustments and counts, and is also a database constraint.
* Valuation is the weighted average cost per product and place. Each place keeps its value to the fils (`StockLevel.value`), and every move changes it by exactly what is posted: see `docs/accounting/INVENTORY_COSTING.md`. Which batch is picked has no effect on it.

## Transfers
`requested → approved → sent → done`, or `sent → review → done` when something is missing.

| Step | Effect |
|---|---|
| approve | reserves at the sender; the quantity may be lowered |
| send | sender → transit at the sender's average cost |
| receive | transit → receiver; more than was sent is refused; anything less goes to review |
| settle | each missing unit is named: arrived after all, back at the sender, or lost (written off); a reason is required |
| cancel | possible until the goods are sent; frees the reservation |

A move between two places of one branch is immediate. A transfer between branches of different legal entities is refused: that is a sale.

## Counts
* Scope: everything, categories, shelves, chosen products, or the products counted longest ago (cycle count).
* Entries are added up, so two people can count one product. Each entry carries an id made on the device, so an entry sent twice counts once.
  Scans made without a connection wait on the device.
* In a blind count the people counting do not see the recorded quantity.
* A recount starts a new round for the chosen lines; the first round stays on record.
* The recorded quantity is taken when a line was last counted. Approval applies `counted − recorded` to today's stock, so sales made between
  counting and approval are not undone. The approver decides whether uncounted products are left alone or taken as zero.
* Approval needs its own permission (`inventory.count.approve`) and posts ordinary stock adjustments.

## Buying by the carton
* `POST /inventory/purchases` takes `unit_id` on a line (a packing of that product, active and for buying). `qty` and `unit_cost` are then of the packing;
  batches and serial numbers stay in base units. Without `unit_id` nothing changes.
* Stock grows by `qty × factor`. The line's value is `qty × unit_cost` to the fils, and the unit cost kept is that value ÷ base quantity (6 decimals),
  so receipt, bill and ledger agree even when a carton's price does not divide.
* `new_product.barcode` is saved on the product it creates (needs the `barcode` feature). It is never linked to a product that already exists: `name_exists`.
* A scanned packing code means one packing on every screen where goods are chosen. A code of a switched-off packing is refused.

## Batches and expiry
* A tracked product cannot be received without a batch number, nor without a date when expiry is tracked.
* Sales take the batch that expires first (FEFO). Expired, blocked and recalled batches are never picked and cannot be sold.
* Blocking works in every branch at once. A batch shows the invoices it was sold on, for a recall.
* Stock that was there before tracking began can be given a batch later without changing the balance.

## Serial numbers and warranty
* One row per piece, unique per company. A piece can be in stock in one place only and is sold once; the row is locked during the sale.
* A piece the shop sold can be bought again from the customer: a purchase line marked "bought from a customer". The sold row stays with the old invoice and can no
  longer be returned on it or claimed under warranty; the piece goes on in a new row, also under another product (sold as new, bought as used). Not while a warranty claim on it is open.
  Sending that purchase back before the piece is sold again cancels it: the customer has the old sale again, with its return and warranty. A return on the old invoice shows which
  pieces were bought back, so that money is not given for them twice.
* The till cannot take payment until every tracked piece is named. A return names the pieces that came back.
* With the IMEI feature on, a 15-digit number with a wrong check digit is refused.
* The warranty runs from the sale date. A claim is `open → repair → done` with an outcome. A replacement leaves stock as a loss and keeps the
  original end date. From then on it stands in the place of the sold piece: it is the one that can be returned.

## Limits today
* A manual adjustment with the reason "count", made while a stocktake of the same product waits for approval, is not merged with it. Two stocktakes are.
* Products tracked by serial number are not offered by the offline till; they need a connection.
* Batch cost is information only.

## Who works where
A member tied to places sees and moves stock only there. A transfer is approved and sent by someone of the sending place, received by someone of the receiving place;
a request needs one of the two. The owner is never limited.

## Settings of buying and stock
`BuyingSettings` (one row a company, `GET/PATCH /stock/settings`) holds the shop's choices. No row means the defaults, which are what the system did before there was a choice. `inventory.view` reads, `org.manage` changes, and each change is in the audit log with the value before and after.
- `ref_required` is checked by the server for a quick purchase (web and tablet). A purchase order can still be received before its invoice arrives.
- `pay_first`, `count_blind` and `Warehouse.receives` only decide what a web screen starts with; the person can choose otherwise. At most one storage or central warehouse of a branch receives.
- `base_unit` and `reorder_level` are what a new product starts with, on the product form and when it is added during a purchase. Imports and existing products are not touched.
- `expiry_days` is used when the caller sends no `days`. The handheld and the reports send or use 30.
