# API

The full, generated contract is `docs/openapi.yaml`. This page holds what the contract cannot say.
All paths are under `/api/v1`. Errors are `{"error": {"code", "details"}}`; codes are translated by the client.
A feature that is off answers 403 `feature_disabled` whatever the screens show.

| Area | Endpoints | Read | Write |
|---|---|---|---|
| Features | `/features`, `/features/settings` | member | `org.manage` |
| Lists | `/retail/categories`, `brands`, `units`, `scale-formats` | `inventory.view` | `inventory.adjust` |
| Customer groups | `/retail/customer-groups` | `customers.view` | `customers.manage` |
| Products | `/retail/products`, `…/variants`, `…/barcodes`, `…/image` | `inventory.view` | `inventory.adjust`; prices also `catalog.price.change` |
| Scan and price check | `/retail/scan`, `/retail/prices/check` | see contract | — |
| Prices | `/retail/price-lists`, `/retail/prices/bulk` | `inventory.view` | `catalog.price.change` |
| Import | `/imports`, `…/check`, `…/commit`, `…/errors` | `inventory.adjust` and the kind's own permission | same |

* Costs are only present for `report.view.cost_profit`.
* Quantities are JSON numbers in `qty` (old clients) and exact text in `quantity`.
* A bulk price change without `apply: true` is a preview and writes nothing.
* An import has three steps: upload → check (writes nothing) → commit. Up to 500 rows run at once, more run in the background; poll the job.
  Opening stock is all or nothing and needs `accounting.journal.post`.
* Writes with a money or stock effect take an `Idempotency-Key` header.

## Retail till (phase 3)
| Area | Path | Feature | Permission |
|---|---|---|---|
| Registers | `/pos/registers`, `…/{id}` | `registers` | read `pos.sell`, write `org.manage` |
| Drawer ↔ safe | `/pos/sessions/{id}/cash` | `retail_pos` | `cash.session.open` |
| Held sales | `/pos/held`, `…/{id}/{resume or cancel}` | `held_sales` | `pos.sell` |
| Quotations | `/pos/quotations`, `…/{id}` | `quotations` | `pos.sell` |
| Exchange | `/pos/invoices/{id}/exchange` | `exchanges` | `pos.return` |
| Manager approval | `/pos/approvals` | `retail_pos` | the manager's own permission |
| Emptied carts | `/pos/voids` | `retail_pos` | `pos.sell` |
| Store credit | `/customers/{id}/store-credit` | `store_credit` | `customers.view` |

* The till sends the chosen register in the `X-Register` header. With several open drawers and no register the answer is `register_required`.
* An approval is made with the manager's PIN on an enrolled device. It is signed, valid for five minutes, for one permission, one branch and one
  cashier, and is used up by the sale it allows. A sale that fails gives it back.
* `cash-sessions/…/report` returns `kind: "X"` while the shift is open and `"Z"` with a number once closed.
