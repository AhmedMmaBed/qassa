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
| Product history | `/retail/products/<id>/history` (`group`, `branch_id`, `from`, `to`) | `inventory.view`; sales papers and prices also `pos.invoices.view`; `costs`, `avg_after` and value changes only for whoever orders goods or sees profit; price changes also `catalog.price.change` | — |
| Prices | `/retail/price-lists`, `/retail/prices/bulk` | `inventory.view` | `catalog.price.change` |
| Import | `/imports`, `…/check`, `…/commit`, `…/errors` | `inventory.adjust` and the kind's own permission | same |

* 409 `busy_try_again`: too many people changed the same rows at once. Nothing was saved; send the same request again with the same key.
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

## Stock control (phase 4), all under `/stock`
| Area | Path | Feature | Permission |
|---|---|---|---|
| Balances, alerts | `/levels`, `/alerts` | `product_catalogue` | `inventory.view` |
| Warehouses, shelves | `/warehouses[/{id}]`, `/places`, `/locations[/{id}]` | `warehouses` | read `inventory.view`, write `org.manage` or `inventory.adjust` |
| Move inside a branch | `/relocate` | `warehouses` | `inventory.transfer` |
| Transfers | `/transfers[/{id}[/approve, send, receive, settle, cancel]]` | `stock_transfers` | `inventory.transfer`, approval `inventory.transfer.approve` |
| Counts | `/counts[/{id}[/entries, submit, recount, approve, cancel]]` | `stocktaking` | `inventory.count`, approval `inventory.count.approve` |
| Batches | `/batches[/{id}]`, `/batches/assign` | `batches` | read `inventory.view`, write `inventory.adjust` |
| Serial numbers | `/serials[/{id}]` | `serials` | same |
| Warranty | `/warranty[/{id}]` | `warranty` | read `inventory.view`, open `pos.sell`, update `pos.return` |

* Receiving, adjusting and opening stock take `batches: [{number, expires_on, qty}]` and `serials` per line. Sale and return lines take `serials`.
* `/pos/scan` recognises a serial number and answers with `serial` and `serial_status`.
* `/counts/{id}/entries` takes a list and answers per entry; one refused entry does not lose the others.

## Purchasing (phase 5), all under `/purchasing`
| Area | Path | Feature | Permission |
|---|---|---|---|
| Requests | `/requests[/{id}/approve, reject, cancel]` | `purchase_orders` | read `inventory.view`, write `inventory.order`, approve `inventory.order.approve` |
| Quotations | `/rfqs[/{id}[/answer, award, cancel]]` | `purchase_orders` | read `inventory.view`, write `inventory.order` |
| Orders | `/orders[/{id}[/submit, approve, send-back, close]]` | `purchase_orders` | same as requests |
| Receiving | `/orders/{id}/receive`, `/receipts/{id}` | `purchase_orders` | `inventory.purchase`, read `inventory.view` |
| Returns to suppliers | `/returns[/{id}/apply, refund]` | `purchase_orders` | read `inventory.view`, write `inventory.purchase` |
| Landed costs | `/landed-costs` | `landed_cost` | read `inventory.view`, write `inventory.purchase` |
| Suppliers | `/suppliers/{id}[/statement]`, `/performance`, `/history` | `purchase_orders` | read `inventory.view`, write `inventory.order` |

* The writer or submitter of a request or order cannot approve it (`needs_second_person`) unless nobody else in the company holds the permission.
* An order's quantities are in the unit it was written in; received quantities are in the product's own unit. More than was ordered is refused.
* An order shows `match`: `waiting` (invoice missing), `different`, or `ok`.
* A return without named batches takes those its own receipt brought; serial numbers must come from that receipt.

## Promotions and customers (phase 6)
| Area | Path | Feature |
|---|---|---|
| Offers | `/promotions[/{id}[/uses, codes]]` | `promotions` |
| Points rules | `/loyalty/earn-rules` | `promotions` |
| Gift cards | `/gift-cards[/{id}[/code, block, reopen, replace]]`, `/gift-cards/check`, `/pos/invoices/{id}/gift-cards` | `gift_cards` |
| Customer account | `/customers/{id}/account, statement, payments`, `/customers/debtors` | `credit_limits` |
| Customer file | `/customers/{id}/history, addresses, consents, merge`, `/customers/duplicates`, `/customers/segments` | `customer_groups` |

* Sale payments accept `method: gift` with the card's code as `reference`. A sale line may carry `gift_card` to sell one.
* A code is never part of an idempotent answer: those are stored. It is read with a separate call.
* `refund` on a credit note is explicit. The screen sends `method: gift` when a card paid and nothing was typed.

## Accounting (phase 7), all under `/accounting` with `?legal_entity_id=`
| Area | Path | Feature |
|---|---|---|
| Chart and posting rules | `/setup[/template, accounts[/{id}], roles]` | `retail_accounting` |
| Reports | `/account-ledger`, `/cash-flow`, `/cost-check`, `/books-check` | `retail_accounting` |
| Own payment methods | `/method-settlements[/{id}/cancel]` | `retail_accounting` |
| Tax | `/tax`, `/tax/rates[/{id}]`, `/tax/return`, `/tax/filings[/{id}/pay, cancel]`, `/tax/codes` (no entity) | `tax` |

* A member of some branches must pass `branch_id` to the reports; books check, settlements, chart and tax need the whole company.
* `tax` on a purchase or an order receipt is added to the goods. On a supplier bill or a landed cost it is part of the amount.

## Devices, customer's screen and offline (phase 8), under `/pos`
| Area | Path | Feature | Permission |
|---|---|---|---|
| Devices | `/hardware?branch_id=`, `/hardware/{id}`, `/hardware/{id}/events` | `hardware` | read and log `pos.sell`, write `org.manage` |
| Customer screens | `/displays[/{id}]` | `customer_display` | read `pos.sell`, write `org.manage` |
| What a screen shows | `POST /display-state` | `customer_display` | `pos.sell` |
| The screen itself | `GET /public/display/{key}` (outside `/pos`) | — | the key; 600 requests a minute |

* The key of a screen is in the answer that creates it and nowhere else.
* The offline bundle has a `retail` part for branches with the retail POS. An offline line may carry `offers`: `[{id, amount}]`.

## Handheld and management (phase 9)
- `GET/POST /stock/tasks` (feature `pda`): own and open-to-all tasks; `?all=1` for those who approve counts, who also create them. `POST /stock/tasks/{id}/done|cancel` `{result}`. `GET /stock/tasks/people?branch_id&warehouse_id`.
- `GET /stock/my-moves`: the caller's own stock movements.
- `GET /manage/summary?date&branch_id` (feature `management_app`): the day; each part only with its permission.
- `GET /manage/approvals`: what the caller may decide on. Decisions use the existing endpoints of each document.
- Members have `places` (warehouse ids, `0` = shop floor, empty = everywhere). A movement elsewhere answers 403; giving someone a place you do not have yourself answers 422 `place_not_yours`; lists leave the rest out.

## Reports and insights (phase 10)
- `GET /reports/retail` (feature `retail_reports`): the reports the caller may open, each with its group, names, note and the filters it knows.
- `GET /reports/retail/{code}?from&to&compare=previous|year&branch_id&warehouse_id&product_id&category_id&brand_id&supplier_id&days&sort&page`: `columns` (key, type, both names), `rows` (100 a page), `totals`, `facts`. A filter the report does not know is ignored and not listed in `filters`. Cost columns are left out without `report.view.cost_profit`.
- `GET /reports/retail/{code}/file?type=xlsx|csv&lang=ar|en`: the whole report, up to 50,000 rows. Needs `data.export` as well; written to the audit log.
- `GET /insights?branch_id&only` (feature `insights`): what deserves a look, with the figures behind it. `GET /insights/together/{product}`: up to five products often bought with one.
