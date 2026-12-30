# FIFO costing: design

Status: **proposal, nothing is built.** Costing stays weighted average for everybody (`INVENTORY_COSTING.md`).
Points marked **(A)** need a licensed accountant. The finance review comes before any code.

## 1. Scope of the first version
- A legal entity chooses average or FIFO **before its first stock movement**, then the choice is locked. Average is the default.
- One method for the whole legal entity: all branches, places and products.
- Hidden behind a feature switch, `fifo_costing`, off everywhere until purchases, sales, returns, transfers, supplier returns, late costs,
  write-downs, reports and the books check all pass. The settings page keeps showing average, for information, until then.
- Not in this version: changing the method later, and actual cost per piece. Section 10 says how the design leaves room for them.
- LIFO and last purchase price are not offered.

## 2. The idea
Each receipt makes a **layer**: how many pieces are left of it, and what they are worth. Whatever leaves takes the oldest layer first.
FIFO decides cost only. Which box is handed over is still decided by batches (nearest expiry first) and serial numbers. **(A)**

`services/stock.py` stays the only way in or out, and `post_entry` stays the only writer of the ledger. Companies on average cost write no
layers, and their figures do not change by a fils.

## 3. Data (additive)
**`LegalEntity.stock_method`**: `average` (database default) or `fifo`.

**`StockLevel.layered`**: copied from the entity when the level is made. A sale reads it from the row it has already locked.

**`StockLayer`**: one row for some pieces in one place.

| Field | Meaning |
|---|---|
| `level` | the place and product |
| `root` | the movement that first brought the goods in. It stays the same through transfers and returns, and gives the age |
| `entered` | the movement that made this row (the receipt, a transfer in, a return) |
| `restored` | for a customer's return: the `LayerUse` it undoes |
| `qty`, `value` | what is left, `value` in fils |
| `unit_cost` | 6 decimals; changes only when the value is changed, not when pieces leave |
| `written_down`, `floor` | the write-down still inside `value`, and what a piece was written down to |

Order of use: `root`, then `id`. Partial index on (`level`, `root`, `id`) where `qty > 0`. Row checks: nothing below zero, and an empty layer is worth zero.

**`LayerUse`**: movement out, layer, `qty`, `value`, `written_down`. Append-only by a database trigger, like the audit log.

**`GoodsReceiptLine.move`** (nullable): the receipt line's movement. Two lines of one product in a receipt are told apart by it.

All three references carry the composite tenant key. Both tables are **erased** by going live, so practice does not lock the choice.

## 4. What must always be true
1. The layers of a place add up to its quantity and to its value, exactly. Checked inside the same transaction on every movement and value
   change; a difference refuses the movement (`stock_layers_differ`).
2. The movement's `value` is the sum of its uses, and is what is posted.
3. What leaves a layer is its value minus `money(pieces left × unit_cost)`. The last piece takes all that is left.
4. Goods bought + late costs − supplier credits = stock + cost of sales + losses.
5. The lock on the level covers its layers. There is no second lock to order.

`StockLevel.avg_cost` becomes the average of **what is left**. It is for display and price lists, never for posting.
`StockMove.unit_cost` is `value ÷ qty`, so invoice margins follow the layers really used.

## 5. Each event

| Event | Rule |
|---|---|
| Purchase, opening stock | one new layer, worth exactly the line total. Free goods: a layer worth zero |
| Sale, consumption, damage, expiry, shortage | oldest layers of that place **(A)** |
| Transfer, move, transit | the layers used arrive as layers, with the same `root`, value and write-down. Nothing is blended |
| Arrival from transit, loss on the road | only the layers that this transfer put in transit, not the oldest there |
| Customer's return | undoes the sale's uses, **last taken first**. Parts are rounded on running totals, so they add up to exactly the cost of the sale **(A)** |
| Count surplus | a new layer dated today, at the place's average of what is left, or its last known cost. Never stocked: zero, as today **(A)** |
| Late offline sale | the layers there when it is posted. Earlier sales are never worked out again |

A returned layer keeps its old age, so it is the next to be sold.

**Back to the supplier.** The receipt's own layers in that place go first. If FIFO already gave them to earlier sales, the rest comes from the
oldest layers there. With `o` the value taken, `w` the write-down inside it and `c` the supplier's credit: stock −`o`, losses −`w`, cost of
sales +(`o` + `w` − `c`). That difference is lost freight, a price difference, or a correction of the assumption that those pieces were sold (example 3).

**Late freight or bill difference.** Divided by the pieces of the receipt line not sent back. The part of layers with that `root`, in any place
or in transit, changes their value. The rest goes to cost of sales. This replaces the estimate in `_places`, `_came_later` and `carrying.reach`,
which are kept for average only. A discount never takes a layer below zero.

## 6. Write-downs
The loss is worked out as today, for the product in that place: value − quantity × what one can be sold for. **(A)** It is shared between the
layers that cost more than that, in proportion to the excess. Every layer there then gets the `floor`.

- **A later cost** on such a layer is a loss as far as it lifts the layers with a floor above it, together.
- **A later discount** first gives back the write-down inside the layer, then lowers its value.
- Pieces that leave take their share of the write-down with them, so no history has to be replayed as `carrying.written_down` does now.
- **Customer's return after a write-down:** the goods come back at the cost of the sale, as today. The screen says that the place holds
  written-down goods, and a person decides. Nothing is posted by itself. **(A)**

## 7. Worked examples
Receipt A: 10 pieces at 1.000. Then receipt B: 10 pieces at 2.000. Checked with a prototype.

| # | What happens | Result |
|---|---|---|
| 1 | Sell 12 | cost 14.000 (10 × 1 + 2 × 2); 8 left, 16.000. On average cost it would be 18.000 |
| 2 | From 1: return 3, then the other 9 | 5.000 (2 × 2 + 1 × 1), then 9.000. Stock is 30.000 again, cost of sales zero |
| 3 | Sell 10, then send 4 of A back for 4.000 | 4 of B leave (8.000), cost of sales +4.000. 6 left, 12.000; cost of sales 14.000, the cost of 6 A and 4 B |
| 4 | Sell 4 of A, receive B, then freight of 5.000 on A | 3.000 to the 6 left, 2.000 to cost of sales |
| 5 | Move 12 to the shop floor, buy 5 at 3.000 there, sell 13 | arrives as 10 × 1 and 2 × 2; cost of the sale 17.000 |
| 6 | Write down to 1.200 | loss 6.000, all on B (14.000 left). Freight of 3.000 on B: all a loss. Return B for its full 20.000: losses back to zero, cost of sales 3.000 (the freight) |
| 7 | 3 pieces for 0.100, sold one by one | 0.033 + 0.034 + 0.033 |

The prototype also ran 3,000 random sequences of 60 purchases, sales, returns, moves, supplier returns, late costs and write-downs. Rule 4 held after
each step, and returning everything gave back exactly the cost of each sale. It is a check of the rules, not of the system's code.

## 8. Choosing the method
- Company settings, for `org.manage` over the whole company; the owner confirms that their accountant agreed. Audited with the person and the time.
- The choice locks the entity and its existing levels, then checks that no movement exists. Making a level locks the entity too, so a first
  receipt and a choice cannot cross.
- A branch cannot change its legal entity once it has stock movements, whatever the method. To be checked and closed separately.

## 9. Who reads costs today

| Reader | Under FIFO |
|---|---|
| Invoice lines, margins, sales reports | the movement's cost; no change needed |
| Price lists "cost + %" (till and offline bundle) | average of what is left. The next piece may cost more or less; the screen says so |
| Batch reports (`qty × avg_cost`) | their total still equals the place's value; the split between batches is an average, and is labelled so |
| Stock value, history, product card | "average of what is left", with the list of layers |
| Closing check and `integrity.py` | also: layers against levels, uses against movements |
| Handheld and tablet | no calculation there; only labels to check |

## 10. Later
- **Actual cost per piece:** a property of the product, for goods that are not interchangeable. It uses the same tables: one layer per serial
  number, and the serial picks the layer.
- **Changing the method:** from the first day of a financial year. Layers are rebuilt from the receipts, the difference is shown per product
  and place, and the accountant decides on it. Two people. Nothing is posted by itself.

## 11. Build order
1. Tables, the layer functions and the checks, with the examples above as tests. No screen, switch off.
2. Purchases, opening stock, sales, customer returns, adjustments, counts.
3. Transfers and transit; supplier returns; late costs; write-downs.
4. Reports, books check, labels, and the choice on the settings page.

Every pull request also runs the average-cost tests unchanged. Tests to add: two sales of the last piece at once, a choice and a first receipt at
once, a repeated request, a random run compared with the prototype, and the time of a 30-line sale before and after (limit: 20% slower).

## 12. Questions
For the finance review:
1. Supplier return when the receipt's pieces are already "sold": is taking the oldest others, with the difference in cost of sales, right?
2. Write-down worked out for the whole product in a place, or layer by layer? In example 6, 20 pieces worth 30.000 written down to 1.500 give no
   loss together, but 5.000 layer by layer.
3. Return after a write-down: only a message, or a write-down at once?

For the accountant **(A)**: cost by receipt date even when a batch is known; the return order (last taken, first back); the cost of a count surplus;
damage and shortage taken from the oldest layers.
