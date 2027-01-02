# Stock value and cost

Code: `apps/inventory/services/stock.py`. Method: weighted average, per product and branch. Awaiting the accountant's confirmation.

- Each stock level keeps **quantity, value (3 decimals) and average cost (6 decimals)**. The value is the authority: every move changes
  it by exactly the amount posted, so the stock account equals the sum of the shelves.
- **In:** the value goes up by the line total; average = value ÷ quantity.
- **Out:** what stays is worth quantity left × average, rounded to the fils. The move takes the rest. When the last piece leaves, it takes
  all that is left, so an empty shelf is worth zero. The database refuses anything else.
- Rounding is therefore part of the cost of the piece that leaves. No separate rounding entry or account is used. Two sales of the same
  product can differ by one fils.
- **Return to the shelf:** at the cost the pieces left with. Partial returns add up to exactly the cost of the sale.
- **Supplier's bill differs:** the share of pieces still on the shelf changes its value, the rest goes to cost of sales. A discount never
  takes a shelf below zero; what is left over goes to cost of sales.
- **Free goods:** quantity at no value; the average goes down.

## Differences from before this change

Migration `inventory/0005` starts each level at what its card showed (quantity × average). It changes no entry, movement or average, except that an average below zero (left by a large supplier's discount) becomes zero.
A difference of a few fils that a company already had stays, and `check_books` and the closing checklist keep showing it. The stock
account takes no manual entries, so clearing it needs a one-off correction document. **Not built: the owner decides.**

## Not covered

FIFO (for companies that chose it: `FIFO_COSTING_DESIGN.md`) and specific identification (designed, not built: `ACTUAL_COST_DESIGN.md`). For shops (docs/retail) the same rule holds per place, warehouses included: a transfer arrives with
exactly the value that left, and freight, supplier returns and write-downs change the value by the amount posted.
