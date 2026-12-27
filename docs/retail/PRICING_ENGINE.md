# Pricing engine

One place decides a price: `Pricer` in `apps/inventory/services/pricing.py`. The till, the price check and the quote all call it.
The client never sends a price that is trusted: a typed price is only accepted for open-price products.

## Order (the first that applies wins)
1. **A price list** that matches the branch, the customer's group and the date. Among several rules:
   higher list priority → list made for the customer's group → list made for the branch → rule for the product, then its
   nearest category, then everything → rule for the exact unit → larger quantity step → newest rule.
2. **Wholesale price**, when the customer's group buys wholesale.
3. **Price typed on the unit** (for example the carton).
4. **Product price × unit factor.**

| Method | Result |
|---|---|
| `fixed` | the value (× factor, unless the rule names a unit) |
| `percent` | normal price × (100 − v) / 100 |
| `markup` | cost × (100 + v) / 100; skipped when no cost is known |
| `margin` | cost × 100 / (100 − v); skipped when no cost is known |

Cost is the branch's average cost, or the purchase price when nothing was received yet.

## Floors
- A computed list price is raised to the product's `min_price`. A `fixed` rule is the owner's explicit decision and is kept.
- A discount that takes a line under `min_price` or over `max_discount_percent` needs `pos.discount.override`, else `price_below_minimum`.
- Offline sales are never refused for this afterwards: they are flagged for review.

## Rounding and trace
Decimal only, three places, half up. A line is `round(qty × unit_price, 3) − discount`, and the database checks it.
The rule used is stored on the invoice line (`price_rule`). Issued invoices never change when prices change.
Every change of sale, wholesale, minimum, purchase, unit or list price writes an immutable `PriceChange` row.

## Scale labels
A scale barcode carries the weight or the price. With a price label, the printed total is what the customer pays;
the weight is worked out from it, so shelf label and receipt agree.

## Offers
Offers are worked out after the unit price and the cashier's discount: see PROMOTIONS_ENGINE. A price list may belong to one customer.
