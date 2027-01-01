# Actual cost per piece: design

Status: **proposal, nothing built.** The third costing method, after weighted average (`INVENTORY_COSTING.md`) and FIFO (`FIFO_COSTING_DESIGN.md`).
It reuses FIFO's tables and functions; this page says only what differs. Points marked **(A)** are for the company's accountant.

## 1. What it is
Each piece leaves at what that very piece cost (IAS 2.23, specific identification): a used phone, a watch, a piece of jewellery.
- **A property of a product, not of the company.** In the same company milk stays on average or FIFO, and used phones are on actual cost.
- Only for products tracked by serial number. Without a number nobody knows which piece left.
- IAS 2.23 asks for it where pieces are not interchangeable, and 2.24 does not allow it for large numbers of interchangeable pieces, because choosing the piece would
  choose the profit. Ten new, identical phones are interchangeable; ten used ones are not. The screen says so, and the company decides. **(A)**
- A product belongs to all the companies of one owner, so they use the same method for it (IAS 2.25).

## 2. Choosing it
- A switch on the product, "تكلفة كل قطعة لوحدها", shown where the feature `actual_cost` is on. The feature is in no plan: the platform grants it, as with FIFO. It requires
  `serials` and `accounting_policies`.
- Needs `accounting.setup` over all branches, beside the right to edit products. The name of the accountant who agreed is typed, as for FIFO, and kept in the audit log.
- Before the product's first stock movement, in any company, then locked: also "tracked by serial number" can no longer be taken off. Variants copy it from their parent.
- As long as one product uses it, the policy sheet has the lines of section 7, so an earlier approval becomes "changed since", and statements name it beside the
  company's main method (IAS 2.36).

## 3. Data (additive)
- `Product.actual_cost`, false by default.
- `StockLayer.serial`, empty for FIFO. On an actual-cost product a layer is **one piece**: quantity 1, with its serial. One open layer per serial (unique where qty > 0).
- `StockLevel.layered` becomes: the company is on FIFO **or** the product is on actual cost. The three database functions of `inventory 0026` (new level, method chosen,
  branch moved) take the product into account, and a fourth refuses a change of `Product.actual_cost` or `track_serial` once the product has moved.
- `layers.used(entity)` becomes `layers.used(entity, product)`: today it asks only the company.

## 4. What must always be true
FIFO's rules, and:
1. The open layers of a level are exactly its serials in stock: same serials, one each.
2. What a piece leaves with is what it came with, plus its late costs, less its write-down. No other piece changes.
3. `Serial` (where it is) and `StockLayer` (what it is worth) always name the same place.
`check_books` lists any breach.

## 5. Each event

| Event | Rule |
|---|---|
| Purchase | one layer per serial. The line total is shared on running totals, so the parts add up exactly. Pieces bought at different prices: one line each |
| Opening stock | one row per piece with its own cost, as the import already works for serials |
| Sale, damage, warranty replacement, missing in a count | the layer of the serial named. There is no "oldest" |
| Transfer, transit, arrival, loss on the road | the piece takes its layer along |
| Customer's return | the piece comes back at the cost it was sold at |
| Return of a warranty replacement | the sold piece's cost, as today: the replacement's own cost was already entered as a warranty cost **(A)** |
| Back to the supplier | the piece named, which must be of that receipt (checked today). FIFO's exchanges are never needed: nobody guessed where it went |
| Late freight, bill difference | shared equally between the pieces of the line not sent back; for the pieces gone it is cost of sales. As FIFO **(A)** |
| A piece found again after it was written off | at the cost it left with, not at the average |
| A piece found that the program never had | refused, with a message: enter it as a purchase or opening stock, with a cost **(A)** |

## 6. Write-downs
**Per piece** (IAS 2.29, item by item), not for the whole place: one scratched phone is no loss on the others, and a dear one cannot hide behind a cheap one.
The dialog asks for the serial, then the value. Loss = value of that piece − what it can be sold for. Recovery likewise, up to what that piece lost.
The closing list names the serial.

## 7. Lines for the accountant
Shown before choosing and kept on the sheet, in Arabic and English, like `policy_text.FIFO_RULES`:
- the example: three phones bought at 100.000, 140.000 and 120.000. The second is sold. Cost 140.000, left 220.000. By average 120.000 and 240.000; by FIFO 100.000 and 260.000;
- it is meant for pieces that differ from each other, and not for identical goods in large numbers;
- freight and bill differences are shared equally between the pieces of a purchase line;
- a write-down and its recovery are worked out piece by piece.

## 8. Worked examples
Phones A 100.000, B 140.000, C 120.000, bought together.

| # | What happens | Result |
|---|---|---|
| 1 | Sell B | cost 140.000; left 220.000 |
| 2 | From 1: B comes back | stock 360.000, cost of sales zero |
| 3 | From 1: freight of 9.000 on the purchase | 3.000 each: A and C to stock (226.000), B's 3.000 to cost of sales |
| 4 | From 1: A can only bring 70.000 | loss 30.000 on A; C stays 120.000; left 190.000 |
| 5 | From 4: A can bring 95.000 again, then 130.000 | 25.000 given back, then 5.000: never above 100.000 |
| 6 | C goes back to the supplier for 110.000 | C leaves at 120.000; 10.000 to cost of sales, as for FIFO |
| 7 | 3 pieces for 0.100 in one line | 0.033 + 0.034 + 0.033, each piece keeps its own |

Example 3 supposes one line for the three. With one line each, the freight is shared between the lines as today, by their value.

## 9. Who reads costs
- Invoice lines and margins: the movement's cost, no change.
- Product page: the pieces in stock with their cost, for those who may see costs.
- Price lists "cost + %": the average of the pieces there, because the price is asked for before the piece is known. The screen says so.
- Reports with `qty × avg_cost`: totals are right, a split is an average.
- Offline till: serial products are not sold offline today. No change.

## 10. Build order
1. Tables, database functions, `layers.py` by serial, and every event of section 5, with the checks. No screen; nobody can choose it.
2. Write-down per piece, product page, reports, opening stock.
3. The switch, the sheet's lines, the feature in no plan.

**Tests:** every row of sections 5 and 8; random runs on a company with all three methods at once, checking section 4 after each step; two sales of the same piece at once;
the switch and a first receipt at once; the average and FIFO tests unchanged; the time of a 30-line sale not worse than FIFO's.

## 11. Questions (A)
1. Is the line between "interchangeable" and "not" left to the company, with the explanation on the screen, or should the program refuse some products?
2. Equal shares of late freight between the pieces of a line, or by their cost?
3. The return of a warranty replacement at the cost of the piece first sold.
4. A piece without documents: refused, or taken in at zero?
5. Opening stock whose real cost per piece is not known: may an estimate be entered, and who signs it?

## Not in this version
Changing a product's method after it has moved, and pieces without serial numbers (weighed gold by weight and making charge).
