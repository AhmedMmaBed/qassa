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
