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
* The answer is computed on the server for each request. `/api/v1/features` gives the same answer to the screens.
* `TenantAPIView.required_features` refuses with `403 feature_disabled` before any view code runs.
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
