# Actual cost per piece: design

Status: **accepted for step 1 by the project's own finance review, which is not a licensed accountant; being built, nobody can choose it.** The third costing method, after weighted average (`INVENTORY_COSTING.md`) and FIFO (`FIFO_COSTING_DESIGN.md`).
It reuses FIFO's tables and functions; this page says only what differs. Step 1 of section 10 is built (`tests/test_actual_cost.py`). Points marked **(A)** are for the company's accountant.

## 1. What it is
Each piece leaves at what that very piece cost (IAS 2.23, specific identification): a used phone, a watch, a piece of jewellery.
- **A property of a product, not of the company.** In the same company milk stays on average or FIFO, and used phones are on actual cost.
- Only for products tracked by serial number. Without a number nobody knows which piece left.
- IAS 2.23 asks for it where pieces are not interchangeable, and 2.24 does not allow it for large numbers of interchangeable pieces, because choosing the piece would
  choose the profit. Ten new, identical phones are interchangeable; ten used ones are not. The screen says so, and the company decides. **(A)**
- The opposite also holds: 2.23 **requires** this method for pieces that are not interchangeable, so used phones on average cost is the weaker position. The screen says it too.
- A product belongs to all the companies of one owner, so they share its method: the dialog lists the companies it affects, and each
  one's sheet changes and needs its own approval. Goods of a similar nature need the same method (IAS 2.25): the screen warns when another
  serial product of the same category uses another one, and the sheet names the categories.

## 2. Choosing it
- A switch on the product, "تكلفة كل قطعة لوحدها", shown where the feature `actual_cost` is on. The feature is in no plan: the platform grants it, as with FIFO. It requires
  `serials` and `accounting_policies`.
- Needs `accounting.setup` over all branches, beside the right to edit products. The name of the accountant who agreed is typed, as for FIFO, and kept in the audit log.
- Before the product's first stock movement, in any company, then locked: also "tracked by serial number" can no longer be taken off. Variants copy it from their parent.
- As long as one product uses it, the policy sheet has the lines of section 7, so an earlier approval becomes "changed since", and statements name it beside the
  company's main method, for companies that held such goods (IAS 2.36). Platform staff cannot choose, as for FIFO.
- Taking the feature away only hides the switch. Products already on actual cost stay on it, with their lines on the sheet and under the statements.

## 3. Data (additive)
- `Product.actual_cost`, false by default.
- `StockLayer.serial`, empty for FIFO. On an actual-cost product a layer is **one piece**: quantity 1, with its serial. One open layer per serial (unique where qty > 0).
- `StockLevel.layered` becomes: the company is on FIFO **or** the product is on actual cost. The three database functions of `inventory 0026` (new level, method chosen,
  branch moved) take the product into account, and a fourth refuses a change of `Product.actual_cost` or `track_serial` once the product has moved.
- `StockLayer.late`: late costs and bill differences charged to cost of sales after the piece had left. They come back with it.
- `Serial.bought_back`: this row's story ended, because the piece was sold and the shop bought it again. The number is unique among the other rows only.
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
| Customer's return | the piece comes back at the cost it was sold at, **with** the late costs and bill differences charged to cost of sales since: from example 3, B returns at 143.000 and cost of sales is zero again |
| Return of a warranty replacement | the piece on the shelf is the replacement, so it comes back at **its own** cost; the sale gives back the cost of the piece first sold; the difference goes to the account the replacement was charged to (example 8). In this version the replacement of or by a piece on actual cost must be the same product; another one is refused **(A)** |
| The same piece bought again from a customer | a new serial row, a new layer, the new price. The old row keeps the old invoice and can no longer be returned or claimed under warranty. Also when it comes back as another product (sold as new, bought as used) |
| Back to the supplier | the piece named, which must be of that receipt (checked today). FIFO's exchanges are never needed: nobody guessed where it went |
| Late freight, bill difference | between the purchase's lines as today (pieces that differ need a line each, also when bought as one lot: the screen says so, with the lot's price divided by what each is worth), by the method the user picks; inside a line equally, because its pieces cost the same. For the pieces gone it is cost of sales, whatever they left as; a piece that comes back, from a customer or found again, takes it back from there, and a write-down takes its part of it as it would have on the shelf: the result is the same whether the piece had left or stayed. A bill difference concerns only the pieces not sent back: the others were credited by the supplier, as today |
| Freight, and a piece sent back to the supplier | the returned piece's share is a cost in **both** orders. So later freight is divided by all the pieces of the line, and the share of those sent back is cost of sales. Average and FIFO still differ by order (their question 8) |
| Later cost on a written-down piece | a loss at once; the piece stays at what it was written down to. As FIFO |
| A piece found again that left as damage, count shortage or a loss on the road | at the cost it left with, and the account charged then is given it back; with its later freight, from cost of sales. Not for a piece sent back to a supplier, or a defective one kept after a replacement |
| A piece found that the program never had | refused in a count. Somebody with `accounting.setup` enters it as a surplus, with a reason, and the cost the evidence shows, otherwise zero; the message says so, and does not send people to a purchase or to opening stock; the other side is count differences **(A)** |

## 6. Write-downs
**Per piece** (IAS 2.29, item by item), not for the whole place: one scratched phone is no loss on the others, and a dear one cannot hide behind a cheap one.
The dialog takes one serial or several at one value; each is worked out on its own. Loss = value of that piece − what it can be sold for. Recovery likewise, up to what that piece lost.
The closing list names the serial, and also the pieces a customer brought back since the last closing: they are now used or opened.

## 7. Lines for the accountant
Shown before choosing and kept on the sheet, in Arabic and English, like `policy_text.FIFO_RULES`:
- the example: three phones bought at 100.000, 140.000 and 120.000. The second is sold. Cost 140.000, left 220.000. By average 120.000 and 240.000; by FIFO 100.000 and 260.000;
- it is meant for pieces that differ from each other, and not for identical goods in large numbers;
- freight and bill differences are shared equally between the pieces of a purchase line;
- a write-down and its recovery are worked out piece by piece;
- repairing or preparing one piece before it is sold is entered as an expense, until section 10's step 4 is built.

## 8. Worked examples
Phones A 100.000, B 140.000, C 120.000, on one purchase with a line each.

| # | What happens | Result |
|---|---|---|
| 1 | Sell B | cost 140.000; left 220.000 |
| 2 | From 1: B comes back | stock 360.000, cost of sales zero |
| 3 | From 1: freight of 9.000 on the purchase | shared by pieces: 3.000 each, A and C to stock (226.000), B's 3.000 to cost of sales. Shared by value: 2.500, 3.500 and 3.000, so 225.500 and 3.500 |
| 4 | From 1: A can only bring 70.000 | loss 30.000 on A; C stays 120.000; left 190.000 |
| 5 | From 4: A can bring 95.000 again, then 130.000 | 25.000 given back, then 5.000: never above 100.000 |
| 6 | C goes back to the supplier for 110.000 | C leaves at 120.000; 10.000 to cost of sales, as for FIFO |
| 7 | 3 pieces for 0.100 in one line | 0.033 + 0.034 + 0.033, each piece keeps its own |
| 8 | X cost 100.000 and was sold. Y cost 140.000 and replaced it under warranty. The customer returns Y | stock +140.000, cost of sales −100.000, warranty costs −40.000, which leaves 100.000 there: what the shop lost is X |
| 9 | From 4: freight of 9.000, shared by pieces | A stays at 70.000 and its 3.000 is a loss; C 123.000; B's 3.000 to cost of sales |
| 10 | One line of 4 pieces at 10.000, freight 4.000, one piece sent back for 10.000 | freight first or return first: 3 pieces worth 33.000, cost of sales 1.000 |
| 11 | B is sold for 200.000 and bought back for 90.000 | a new piece at 90.000; the sale of 200.000 and its cost of 140.000 stay |

## 9. Who reads costs
- Invoice lines and margins: the movement's cost, no change.
- Product page: the pieces in stock with their cost, for those who may see costs.
- Price lists "cost + %": the average of the pieces there, because the price is asked for before the piece is known. Once the serial is
  scanned the cost is known: the existing price-floor rule then uses that piece's cost, without showing it to those who may not see costs.
- Reports with `qty × avg_cost`: totals are right, a split is an average.
- A wrong serial scanned at the till is now a wrong cost. It is corrected by a return and a new sale.
- Offline till: serial products are not sold offline today. No change.

## 10. Build order
0. **Buying a sold piece back**, a pull request of its own: it is missing today on every costing method.
1. Tables, database functions, `layers.py` by serial, and every event of section 5, with the checks. No screen; nobody can choose it.
2. Write-down per piece on the screens (the service exists), the closing list, product page, reports, opening stock, and the surplus entry, which asks whether a supplier is still owed for the piece.
3. The switch, the sheet's lines and warnings, the price floor, the feature in no plan.
4. A cost on one named piece (repair, battery, polishing; IAS 2.10, 2.15).

**Tests:** every row of sections 5 and 8; random runs on a company with all three methods at once, checking section 4 after each step; the buy-back, the replacement with its three accounts, each way a piece can leave and be found again, freight and supplier return in both orders; two sales of the same piece at once;
the switch and a first receipt at once; the average and FIFO tests unchanged; the time of a 30-line sale not worse than FIFO's.

## 11. Questions (A)
1. Pieces that are or are not interchangeable: the company decides, with a warning on the screen. Is that enough?
2. Which way to share freight between lines of very different prices?
3. The replacement that is returned (example 8): is the difference in warranty costs right?
4. A piece without documents: what evidence of cost is enough, and who enters it?
5. Opening stock whose real cost per piece is not known. Proposed: an estimate, marked as one on the piece, not above what it will bring, all together equal to the stock in the
   last closed books, on a list the company's accountant signs.
6. Repair costs of one piece: part of its cost from the first day, or an expense until step 4?
7. A defective piece kept after a warranty replacement: at what value, and is the other side warranty costs?
8. On average cost and FIFO a customer's return comes back at the cost of the day of the sale, without a later bill correction or freight. Is that right there?

## Not in this version
Changing a product's method after it has moved, a value for a defective piece kept after a replacement (question 7), and pieces without serial numbers (weighed gold by weight and making charge).
