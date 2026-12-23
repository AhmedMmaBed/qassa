# Promotions engine

Code: `apps/loyalty/services/promotions.py`. The quote and the sale use the same code, so the till shows exactly what is charged.
Feature flag: `promotions`. Permission to edit: see `permissions_catalog.py`.

## Kinds of offer
| Kind | Gives |
|---|---|
| `percent`, `amount`, `price` | a percentage off, an amount off, or a fixed price for each matching piece |
| `buy_get` | buy X get Y, free or at a percentage off; the gift may be other goods, otherwise the cheapest pieces are the gift |
| `mix` | any N matching pieces for one price |
| `bundle` | named products together for one price |
| `basket_percent`, `basket_amount` | off the matching part of the cart, optionally above a minimum total |

An offer covers products, categories (with their subcategories) and brands, minus any exclusions. It can be limited by date, weekday, hours
(past midnight too), branch, customer group, minimum quantity or total, times per invoice, number of uses, uses per customer and total budget.

## Order
1. The cashier's own discount.
2. Offers on pieces, by priority; at equal priority the one worth most to the customer.
3. Offers on the whole basket.
4. The coupon, then points.

A piece used by an offer that does not combine takes part in no other. Combining offers may share a piece, each working on what is left.
A coupon that belongs to an offer switches that offer on; it carries no discount of its own.

## What offers never touch
Services, packages, gift cards, quotation lines, lines whose price was typed over, and offline receipts.
No offer goes under a product's minimum price unless its `below_minimum` is on.

## Returns
A saving is spread over every piece that earned it. With "buy 2 get 1" each piece carries a third of the saving, so returning one gives back
its share. A return gives the offer its share of the budget back; the use comes back when the whole invoice does.

## Two tills at once
Offers with a limit or a budget are locked, in id order, before the sale counts their uses. Two tills cannot both take the last use.

## Gift cards
* Sold on an invoice that is paid in full, without discount or points, and not with another gift card.
* Spent within the same legal entity, never offline. Only a hash, an encrypted copy and the last four characters of the code are stored;
  the code can be shown on the day of issue only. Balance checks are limited to 30 a minute.
* What a card paid goes back to that card, or to the card that replaced it.
* A card can be blocked, reopened or replaced, always with a reason. It can be returned only if nobody has used it.
* The balance of an expired card stays a liability. Taking it to income needs the accountant and a legal opinion.

## Credit
* The limit comes from the customer or the customer's group. No limit set means no limit. A sale over the limit is always refused.
* A payment on account settles the oldest invoices first.
* Merging two customers moves balances, points and addresses. Issued documents keep the old name. There is no undo.

Tests: `backend/tests/test_retail_promotions.py`.
