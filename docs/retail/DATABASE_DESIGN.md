# Database design

Rules for every new table: a `tenant` column, unique `(tenant, id)`, composite foreign keys `(tenant, ref_id)` so a row cannot
point at another company's row, and an entry in the training-mode list (`ERASED` or `KEPT`).

## Phase 1: features
`Industry`, `Activity`, `Feature` are platform tables. Plans, companies and branches carry their feature grants and limits.
Resolution: active in the catalogue → granted by plan or agreement → its requirements usable → switched on.

## Phase 2: catalogue
| Table | Purpose | Notable rules |
|---|---|---|
| `inventory_product` (extended) | product, variant (`parent`), bundle | SKU unique per company; variants are ordinary products, so stock, sales and reports need no special case |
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
