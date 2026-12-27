# Retail architecture

## Principle
One code base, one database, one ledger. A business type is **data** (an activity with default features), not a code path.

## Feature resolution
`apps/features` owns the catalogue and the decision:

```
usable(feature, tenant, branch) =
      feature.is_active                                   global kill switch
  and entitled:   baseline                                existing salon functionality, never taken from a plan
               or plan includes it
               or a live grant (add-on, trial, enterprise) exists
  and not blocked for the tenant by the platform
  and switched on: tenant setting, else the activity's default
  and branch setting is not "off"                         a branch can narrow, never widen
  and every feature it depends on is usable
  and not regulated, unless approved for this tenant
```

* A tenant with no activity is an existing salon: baseline features on, everything else off.
* The answer is computed on the server, once for each request and again after any change to the features inside it. `/api/v1/features` gives the same answer to the screens.
* `TenantAPIView.required_feature` refuses with `403 feature_disabled` before any view code runs.
* Limits (`branches`, `users`, `products`, `warehouses`, `pos_devices`) come from the plan and can be raised per tenant.

## Reuse decisions
| Need | Decision | Reason |
|---|---|---|
| Variants | each variant is a `Product` row with a `parent` | stock, invoices, offline and purchasing work unchanged |
| Damaged / quarantined stock | warehouses of that kind | state is a place; moves stay the single record |
| Units | a `ProductUnit` with a factor; stock is always in the base unit | one conversion point |
| Promotions | same step as coupons and points in checkout | one discount path, one rounding rule |
| Exchange | credit note + new invoice, settled through store credit | documents stay immutable |
| GL | `post_entry` with role mappings | no second engine |

## Boundaries
Inventory does not know about channels, hardware or promotions. Those call inventory services.

## Locks
Everything that sells, returns, receives or counts takes its row locks in this order, so that two of them never wait for each other:

1. the customer, the coupon, the offers and the gift card
2. the number of a credit note, then the number of an invoice
3. stock levels, ordered by product, branch and place
4. the fiscal period, then the number of the journal entry

A new service that needs two of these takes them in the same order. A deadlock that still happens rolls back and is tried again up to three times
(`again_after_deadlock`), then the caller gets 409 `busy_try_again`. Nothing is half saved.

## Slow answers
Reports read the live tables. Insights that took more than two seconds are kept for 15 minutes for the same company, branches and permissions, and say what time
they are from. Nothing that decides a sale, a price or a balance is ever taken from a cache.

## Online channels (designed, not built)
Not part of any phase of the plan. The features `ecommerce` and `delivery` exist in the catalogue and are switched off for everyone. This is the shape to build when a
first provider is chosen:

```
channel (one row per connection) ── adapter (code, one per provider)
        │ products to publish, price list, branches that supply it
        ▼
   channel order ──► existing services: reserve stock → checkout → credit note
```

* **Adapter:** one small class per provider with five calls: publish products, publish quantities, read new orders, confirm an order, verify a webhook. No provider name
  appears outside its adapter.
* **Quantities** go out through the outbox after a stock move commits: `available` of the chosen branches less a safety margin. Inventory does not know that channels exist.
* **Orders** come in through a verified webhook or a poll and are stored by the provider's own order number, so one that arrives twice is one order. Turning it
  into a sale is an ordinary checkout with an ordinary invoice; the channel is a field on it.
* **Money** already taken by the channel goes to a clearing account of its own payment method, settled like K-Net. An online price never overrides the shop's floor.
* **Reservation** for click and collect uses the reserved quantity that transfers use today, with an end time.
* Keys of the providers are secrets of the company: encrypted, never shown again, never in logs.

Needed before building: the provider, a test account, who pays for returns, and which branch supplies which area.
