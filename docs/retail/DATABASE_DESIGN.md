# Database design

Rules for every new table: a `tenant` column, unique `(tenant, id)`, composite foreign keys `(tenant, ref_id)` so a row cannot
point at another company's row, and an entry in the training-mode list (`ERASED` or `KEPT`).

## Phase 1: features
`Industry`, `Activity`, `Feature` are platform tables. Plans, companies and branches carry their feature grants and limits.
Resolution: active in the catalogue → granted by plan or agreement → its requirements usable → switched on.

## Phase 2: catalogue
| Table | Purpose | Notable rules |
|---|---|---|
| `inventory_product` (extended) | product, variant (`parent`), bundle | SKU unique per company, made of the supplier number and a serial of its own (`3003` + `0001`), `P0001` without a supplier; variants are ordinary products, so stock, sales and reports need no special case |
| `ProductCategory` | tree | name unique under its parent |
| `Brand`, `Unit` | lists | `Unit.decimals` 0–3 decides whether fractions can be sold |
| `ProductUnit` | carton, box | factor > 0, optional own price |
| `Barcode` | many per product | unique per company; may belong to a unit |
| `ScaleFormat` | layout of scale labels | prefix unique per company |
| `BundleItem` | content of a bundle | components are stocked products |
| `SupplierItem` | supplier's code and cost | one per supplier and product |
| `PriceList`, `PriceListItem` | see PRICING_ENGINE | |
| `PriceChange` | history | trigger forbids update and delete |
| `customers_customergroup` | group, wholesale flag | |
| `imports_importjob` | uploaded file, mapping, result | file rows are removed once imported |

`pos_invoiceline` gained `unit_name`, `unit_factor`, `price_rule`, `components`; `qty` became numeric(12,3).
`unit_cost` is per base unit: cost of a line = `unit_cost × qty × unit_factor`.

## Phase 3: retail till
| Table | Purpose | Notable rules |
|---|---|---|
| `Register` | a till in a branch | code unique in the branch; counted against the `registers` limit |
| `CashSession` (extended) | shift | `register`, `z_number`; one open shift per register, and one open shift without a register per branch (the salon rule, unchanged) |
| `CashMovement` | drawer to safe and back | trigger forbids update and delete; posts nothing to the ledger, only changes the cash expected in the drawer |
| `HeldSale` | parked cart | reserves no stock; prices are worked out again when resumed |
| `Quotation` | prices promised until a date | lines frozen; can be sold once |
| `StoreCreditEntry` | what the shop owes a customer | append only; balance = sum of entries; spending locks the customer row |

`Invoice.note`, `CreditNote.cash_session`, payment method `store`, `PosDevice.register` and `Product.is_favorite` were added.
All of them are empty for existing salons. Held carts, quotations, movements and credit are erased when training mode ends; registers are kept.

## Phase 4: stock
| Table | Purpose | Notable rules |
|---|---|---|
| `Warehouse` | place in a branch | one hidden transit place per branch; counted against the `warehouses` limit |
| `StockLocation`, `ProductLocation` | shelves | no quantity |
| `StockLevel` (extended) | `warehouse` (empty = shop floor), `reserved` | one row per branch, place and product; never below zero |
| `StockMove` (extended) | `warehouse`, new kinds transfer, damage, expiry | append only |
| `Batch`, `BatchLevel`, `StockMoveBatch` | batch, what is left of it per place, what a move took | number unique per product |
| `Serial`, `StockMoveSerial` | one piece and its history | number unique per company |
| `WarrantyClaim`, `WarrantyEvent` | claim and its steps | steps are append only |
| `StockTransfer`, `StockTransferLine` | requested, approved, sent, received, returned, lost | |
| `StockCount`, `…Member`, `…Line`, `…Entry` | count, who may count, one line per product or batch, each scan | entries are append only, `client_id` unique |

Existing stock keeps `warehouse = NULL`, so nothing moves when the migration runs.

## Phase 5: purchasing
| Table | Holds | Notes |
|---|---|---|
| `PurchaseRequest`, `PurchaseRequestLine` | what a branch asks for | requested → approved or rejected → ordered |
| `Rfq`, `RfqLine`, `SupplierQuote`, `SupplierQuoteLine` | prices asked and answered | one quote per invited supplier |
| `PurchaseOrder`, `PurchaseOrderLine` | orders | `net` is the line after every discount; `received` is in the product's own unit |
| `LandedCost`, `LandedCostLine` | freight, customs … and each receipt line's share | immutable; what is owed is an ordinary `SupplierBill` without a receipt |
| `SupplierReturn`, `SupplierReturnLine`, `SupplierRefund` | goods sent back, money given back | immutable |

`GoodsReceipt.order` and `GoodsReceiptLine.order_line` link deliveries to an order. `SupplierBill` belongs to a receipt, or to a supplier and a branch.
`SupplierPayment.method = debit` is a debit note used on a bill: it settles the bill and posts nothing.

## Phase 6: promotions and customers
| Table | Holds | Notes |
|---|---|---|
| `Promotion`, `PromotionItem` | an offer and what it covers | |
| `PromotionUse` | what an offer gave (+) and what a return took back (−) | immutable; limits and budgets are sums of it |
| `EarnRule` | points multiplier for a product, category or brand | |
| `GiftCard`, `GiftCardEntry` | a card and its movements | entries are immutable; the balance is their sum |
| `CustomerAddress`, `CustomerSegment` | addresses, saved filters | |
| `ConsentEvent` | each change of a customer's consent | immutable |

`CustomerGroup` and `Customer` carry credit limit and days. `Customer.merged_into` points to the customer that was kept.
`InvoiceLine.promotions` keeps the offers used, with their names and amounts at the time.

## Phase 7: accounting and tax (`apps/finance`)
| Table | Holds | Notes |
|---|---|---|
| `TaxSetup` | tax number, first and last day, main rate | one per legal entity |
| `TaxRate` | code, kind, percent, first day | a used rate cannot change |
| `TaxFiling`, `TaxPayment` | closed periods and their settlement | immutable; taken back by a reversing entry |
| `MethodSettlement` | money of an own payment method that reached the bank | immutable; same |

`Invoice.tax_total, tax_number`, `InvoiceLine.tax_code, tax_percent, tax`, `CreditNoteLine.tax`, `SupplierBill.tax`, `SupplierReturn.tax` are written once
with the document. Checks keep the tax inside its amount. Existing rows get zero and stay as they were.

## Phase 8: devices
| Table | Holds | Notes |
|---|---|---|
| `HardwareDevice` | a printer, scale or scanner of a branch or one register, and its settings | no address of a network printer: that is in the bridge's own file |
| `DeviceEvent` | tests and failures | 90 days |
| `PosDisplay` | a customer's screen | only a hash of its key; what it shows is never stored in the database |

## Phase 9: handheld
- `tenancy_membership.places`: integer array, empty = no limit.
- `inventory_stocktask`: kind, title, branch, place, person or anyone, due date, optional count, order or transfer (tenant-checked foreign keys), status, result, who closed it.
