# FIFO costing: design

Status: **accepted by the project's own finance review, which is not a licensed accountant; all steps of section 12 are built.** Weighted average stays the default (`INVENTORY_COSTING.md`). The platform can grant `fifo_costing` to a company; its owner then chooses, with the company's own accountant (product decision of 2027-01-01).
Points marked **(A)** need a licensed accountant.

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
**`LegalEntity.stock_method`**: `average` (database default) or `fifo`. A database trigger refuses a change once the entity has a movement.

**`StockLevel.layered`**: copied from the entity by the database when the level is made, when the entity
chooses, and when the branch goes to another entity (refused once it has movements and the methods differ). A sale reads it from the row it has already locked.

**`StockLayer`**: one row for some pieces in one place.

| Field | Meaning |
|---|---|
| `level` | the place and product |
| `root` | the movement that first brought the goods in. It stays the same through transfers and returns, and gives the age |
| `entered` | the movement that made this row (the receipt, a transfer in, a return) |
| `restored` | for a customer's return: the `LayerUse` it undoes |
| `stands_for` | for pieces an exchange put on a shelf: the layer they replace. A transfer finds its own pieces in transit by it |
| `came_qty`, `came_value`, `came_written_down` | the layer as it was made; frozen by the database. What has come back from a sale is read from them |
| `qty`, `value` | what is left, `value` in fils |
| `unit_cost` | 6 decimals; changes only when the value is changed, not when pieces leave |
| `written_down`, `floor` | the write-down still inside `value`, and what a piece was written down to |

Order of use: `root`, then `id`. Partial index on (`level`, `root`, `id`) where `qty > 0`. Row checks: nothing below zero, and an empty layer is worth zero.

**`LayerUse`**: movement out, layer, `qty`, `value`, `written_down`. Append-only by a database trigger, like the audit log. An exchange (section 5) adds
two rows to the old movement, one taking pieces out (negative, `undoes` naming the row it undoes) and one putting others in, with `exchange` naming the
supplier return's movement. The old rows stay. Exchange rows carry their own date, so a report for an earlier date leaves them out.

**`GoodsReceiptLine.move`** (nullable): the receipt line's movement. Two lines of one product in a receipt are told apart by it.

All references carry the composite tenant key. Both tables are **erased** by going live, so practice does not lock the choice.

## 4. What must always be true
1. The layers of a place add up to its quantity and to its value, exactly. Checked inside the same transaction on every movement and value
   change; a difference refuses the movement (`stock_layers_differ`).
2. The movement's `value` is the sum of its own uses, exchanges left out, and is what is posted.
3. What stays in a layer is `min(money(pieces left × unit_cost), its value)`, and the movement takes the rest. The last piece takes all that is left.
4. Goods bought + late costs − supplier credits = stock + cost of sales + losses.
5. **No receipt has more pieces in stock than it received less those sent back**, over all places.
6. If everything sold comes back, cost of sales holds only late costs and price differences, and stock is worth what the pieces there really cost.
7. A late cost puts between nothing and its whole amount into stock (the mirror for a discount).
8. The lock on the level covers its layers. An exchange between places locks both levels with `lock_levels`, before anything is posted.
9. What a use still holds is read only after locking its movement. Order for everybody: levels first, then movements by id. The sale may have been
   made in another place, so the level's lock alone does not cover it.

`StockLevel.avg_cost` becomes the average of **what is left**. It is for display and price lists, never for posting.
`StockMove.unit_cost` is `value ÷ qty`, so invoice margins follow the layers really used.

## 5. Each event

| Event | Rule |
|---|---|
| Purchase, opening stock | one new layer, worth exactly the line total. Free goods: a layer worth zero |
| Sale, consumption, damage, expiry, shortage | oldest layers of that place **(A)** |
| Transfer, move, transit | the layers used arrive as layers, with the same `root`, value and write-down. Nothing is blended |
| Arrival from transit, loss on the road | only the layers that this transfer put in transit, not the oldest there. When a part arrives, the oldest of them arrive first, so a loss is at the cost of the newest |
| Customer's return | undoes the sale's uses, **last taken first**. Parts are rounded on running totals, so they add up to exactly the cost of the sale **(A)** |
| Count surplus | a new layer dated today, at the place's average of what is left, or its last known cost. Never stocked: zero, as today **(A)** |
| Late offline sale | the layers there when it is posted. Earlier sales are never worked out again |

A returned layer keeps its old age, so it is the next to be sold.

**Back to the supplier.** The receipt's own layers in that place go first. When there are not enough, the pieces in the box are real, so FIFO's guess
about where they went was wrong. It is corrected by an **exchange** with whoever holds the receipt's pieces on paper:
1. **Another shelf** (or transit) holds them: the two shelves exchange as many pieces, with their age, value and write-down. No profit effect. Between
   branches, the inventory lines follow the branch.
2. **Otherwise a use holds them:** the latest sale not yet returned, or, without one, the latest damage, shortage or consumption. That use gives back
   the receipt's pieces and takes the oldest ones of this place. The difference goes, on its own line, to the account of that use.

So the pieces that leave are always the receipt's own. With `o` their value, `w` the write-down inside it and `c` the supplier's credit: losses −`w`,
cost of sales +(`o` + `w` − `c`), which is lost freight or a price difference. A later customer's return of that sale brings back what the sale holds
after the exchange: the original cost and the correction are both undone, on two lines.

- **Date:** the difference is posted on the day of the supplier return, in the open period. The old sale's entry, invoice cost and margin stay as
  reported, and margin reports show the difference on its own line.
- **Which sale:** the latest by movement id, always. In the finance review's model the totals are the same whichever sale is corrected.
- **Stopped account:** when the company has since stopped the account the old movement was charged to, the difference goes to inventory losses (damage, expiry) or cost of sales.
- **Company:** the holder must be in the same legal entity. The stock line goes to the branch of this place, the difference to the branch of the use.
- **Record:** the value of this place changes with no piece moving, so it is written as a `StockValueChange`. Movements and value changes still explain every value.
- **No holder:** rule 5 says there always is one. If none is found, the return is refused with a clear message, never taken from other pieces.

**Late freight or bill difference.** Divided by the pieces of the receipt line not sent back. The part of layers with that `root`, in any place
or in transit, changes their value. The rest goes to cost of sales. Rule 5 keeps that part within the pieces not sent back,
and rule 7 is checked before posting. This replaces the estimate in `_places`, `_came_later` and `carrying.reach`, which are kept for average only. A discount never takes a layer below zero.

## 6. Write-downs
The loss is worked out as today, for the product in that place: value − quantity × what one can be sold for. **(A)** It is shared between the
layers that cost more than that, in proportion to the excess. Every layer there then gets the `floor`.

- **A later cost** on such a layer is a loss as far as it lifts the layers with a floor above it, together.
- **A later discount** first gives back the write-down inside the layer, then lowers its value.
- Pieces that leave take their share of the write-down with them, so no history has to be replayed as `carrying.written_down` does now.
- **Period end:** FIFO sells the cheap layer first, so what stays can end above what it will bring. In example 6, once A is sold, B is worth 14.000
  against 12.000. The closing check lists products whose value is above their last `floor`, so the test is repeated. **(A)**
- **Customer's return after a write-down:** the goods come back at the cost of the sale, as today, and the screen says so. Nothing is posted by
  itself, but it stays in the closing check until someone writes the goods down or gives a reason. **(A)**

## 7. Worked examples
Receipt A: 10 pieces at 1.000. Then receipt B: 10 pieces at 2.000. Checked with a prototype.

| # | What happens | Result |
|---|---|---|
| 1 | Sell 12 | cost 14.000 (10 × 1 + 2 × 2); 8 left, 16.000. On average cost it would be 18.000 |
| 2 | From 1: return 3, then the other 9 | 5.000 (2 × 2 + 1 × 1), then 9.000. Stock is 30.000 again, cost of sales zero |
| 3 | Sell 10, then send 4 of A back for 4.000 | the sale exchanges 4 A for 4 B: cost of sales +4.000. 6 left, 12.000; cost of sales 14.000, the cost of 6 A and 4 B |
| 4 | Sell 4 of A, receive B, then freight of 5.000 on A | 3.000 to the 6 left, 2.000 to cost of sales |
| 5 | Move 12 to the shop floor, buy 5 at 3.000 there, sell 13 | arrives as 10 × 1 and 2 × 2; cost of the sale 17.000 |
| 6 | Write down to 1.200 | loss 6.000, all on B (14.000 left). Freight of 3.000 on B: all a loss. Return B for its full 20.000: losses back to zero, cost of sales 3.000 (the freight) |
| 7 | 3 pieces for 0.100, sold one by one | 0.033 + 0.034 + 0.033 |
| 8 | A at 2.000, B at 1.000. Sell 10, send 4 of A back for 8.000, then the customer returns all 10 | stock 22.000 (6 A + 10 B), cost of sales zero. With A at 1.000 and B at 2.000: 26.000 and zero |
| 9 | A at 2.000 moved to the shop, B at 1.000 received in the warehouse. 4 of A sent back from the warehouse | the shelves exchange 4: shop 6 A + 4 B, warehouse 6 B, together 22.000, cost of sales zero. Freight of 6.000 on A: all 6.000 to stock |

The prototype also ran 6,000 random sequences of 60 steps, half of them with prices that only fall, checking rules 1 to 5 and 7 after each step. In the
3,000 without late costs or write-downs, everything sold was then returned: rule 6 held, with at most 0.004 of rounding left in cost of sales and 0.002
in one receipt. It is a check of the rules, not of the system's code.

## 8. Choosing the method
- One choice in the accounting policies sheet (PR #94), not a second setting; the buying settings page only shows it. The sheet's fixed statement that
  goods are costed at the average must then follow `stock_method`. The method is named with the policies under the statements (IAS 2.36).
- The owner confirms that their accountant agreed. The screen says: if the company's earlier books used another method, this is a change of policy
  (IAS 8), refer to your accountant. Our lock only says that nothing was costed differently inside this system.
- The choice locks the entity and its existing levels, then checks that no movement exists. Making a level locks the entity too, so a first
  receipt and a choice cannot cross.
- This relies on a branch not being able to change its legal entity once it has movements. That fix comes in its own pull request, before step 4.

## 9. Who reads costs today

| Reader | Under FIFO |
|---|---|
| Invoice lines, margins, sales reports | the movement's cost; no change needed |
| Price lists "cost + %" (till and offline bundle) | average of what is left. The next piece may cost more or less; the screen says so |
| Batch reports (`qty × avg_cost`) | their total still equals the place's value; the split between batches is an average, and is labelled so |
| Stock value, history, product card | "average of what is left", with the list of layers |
| Closing check and `integrity.py` | also: layers against levels, uses against movements, rule 5, and the two write-down lists of section 6 |
| Stock valuation and closing report | name the method used |
| Handheld and tablet | no calculation there; only labels to check |

## 10. Later
- **Actual cost per piece:** a property of the product, for goods that are not interchangeable. It uses the same tables: one layer per serial
  number, and the serial picks the layer.
- **Changing the method:** from the first day of a financial year. Layers are rebuilt from the receipts, the difference is shown per product
  and place, and the accountant decides on it. Two people. Nothing is posted by itself.

## 11. Before FIFO is offered
From the accounting review:
- **Recovery of a write-down** (IAS 2.33). When selling prices recover, the loss is given back, never above the original write-down and only for pieces
  still there. `written_down` on the layer gives the limit. **Built in step 4b, for both methods** (`purchasing.write_back`): the new selling value and a reason;
  gain = min(quantity × new value − value, write-down still inside); Dr inventory, Cr inventory losses, today, also for a loss of an earlier year. The layers
  share it in proportion to what each lost, and every open layer gets the new floor. On average cost the limit and the floor are read from the movements
  (`carrying.py`). A write-down that was simply wrong is a correction, for the accountant. The entry has its own event (`stock.written_back`), so that the
  notes can show write-downs and recoveries apart. **(A)**
- **The closing list** (cost check, both methods, never blocking): goods still written down, and goods worth over 0.010 more than they were written down to.
  The program cannot know the selling value; somebody looks again. **(A)**
- **Known limits of write-downs on average cost** (found by the finance review; the books balance in all of them):
  - When written-down goods go back to the supplier, the split of the loss between the pieces that go and those that stay is an estimate. In random runs
    up to 2.655 of a place's loss could no longer be given back; in a few, a recovery could pass the cost by up to 0.142.
  - After a full recovery the value entered is not stored. 10 pieces at 2.000, down to 1.000, back up to 2.100, then freight of 2.000: FIFO keeps 21.000
    and books 1.000 as a loss, average carries 22.000 and the closing list is empty. Storing the entered value with the change would settle it.
  - Pieces a customer brings back do not raise what can be given back. On FIFO they do. **(A)**
- **Freight and supplier returns depend on their order.** 10 pieces, freight 5.000, 4 sent back: freight first leaves 3.000 on the 6 pieces, return first
  leaves 5.000. Proposed for both methods: the share of the returned pieces is a cost in both orders. Question 8 below.
- **The choice** needs owner-level permission over the whole company, an audit record, and a security review of its screen.
- **Opening stock** bought at several costs needs several rows for one product, oldest first. Today the import refuses a second row unless the product has
  batches or serial numbers (`stock_already_moved`). It has to accept them for a FIFO company, and its screen has to say that the rows go oldest first.
  **Built in step 4a.**

## 12. Build order
1. **Built.** Tables, the layer functions and the checks. No screen.
2. **Built.** Purchases, opening stock, sales, customer returns, adjustments, counts, and moves inside a company that do not pass through transit.
3. **Built.** Transfers and transit; supplier returns; late costs; write-downs. `check_books` also lists receipt lines that break rule 5.
4. a. **Built.** The time of a sale, what the reports and the product card say, and several rows of opening stock for one product.
   b. **Built.** The write-down lists of section 6 and the recovery of a write-down.
   c. **Built.** The choice, in the policies sheet (`policies.set_stock_method`), behind the feature `fifo_costing`, which is in no plan: the platform
      grants it company by company. The rules open to judgement are shown
      with an example before choosing, and stay on the sheet the accountant approves (`policy_text.FIFO_RULES`).

Every pull request also runs the average-cost tests unchanged. Tests to add: two sales of the last piece at once, a choice and a first receipt at
once, a repeated request, random runs that check every rule of section 4, also with falling prices, and the time of a 30-line sale before and after (limit: 20% slower). For step 3, also: a customer's return and
a supplier return at once, and two supplier returns at once, over the same sale from different places.

**Speed** of a 30-line sale on the development machine, 8 receipts per product, median of 20, two rounds: average cost 0.29 and 0.31 s, FIFO 0.32 and 0.32 s,
so 5 to 9% slower. It was about 30% slower before step 4: an invoice now reads the oldest layers of all its products in one question and writes what it
took in one statement (`layers.Held`). Every line still checks that the layers add up to the level.

## 13. Questions for the accountant (A)
1. Cost by receipt date, even when the batch taken is known.
2. Customer's return: the last pieces taken come back first.
3. Cost of a count surplus: the average of what is left, or the last known cost.
4. Damage and shortage taken from the oldest layers.
5. Write-down worked out for the whole product in a place, not layer by layer: 20 pieces worth 30.000 that will bring 1.500 each are no loss together,
   but 5.000 layer by layer.
6. An exchange corrects a sale before a damage or shortage, so the difference lands in cost of sales rather than in losses.
7. A customer's return at the old cost where the place holds written-down goods: explained at closing, not written down by itself.
8. Freight for a whole shipment, part of which goes back to the supplier: is the returned pieces' share a cost whichever document came first?
9. Giving a write-down back when prices recover: who decides, and on what evidence? Is today the right date when the loss was booked in an earlier year?
   Today one person may write down and write back; both are in the audit log. On FIFO the new value then also limits dearer layers that were never written
   down: later freight on them is a loss. Is that right?
10. An exchange that corrects a sale of a year whose statements are not issued yet: when is the amount large enough to adjust that year (IAS 10)?
11. Should the year-end closing ask somebody to confirm that written-down goods were looked at again, or is the list enough?
12. Pieces a customer brings back after a write-down: may their share of the loss be given back too? FIFO allows it, average cost does not.
13. IAS 2.36(a) asks for the cost formula to be disclosed. Under the statements the program names it for FIFO companies only: should it also name the
    average for every company whose goods have moved, or are the notes to the statements enough?
14. A count surplus of a product that was never in stock in that place comes in at zero, with no entry, on both methods. Is that right?
