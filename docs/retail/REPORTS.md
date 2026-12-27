# Reports and insights

Code: `backend/apps/reporting/`. A report is one function with a decorator that gives its names, filters and permissions; the list, the screen, sorting,
paging, Excel, CSV and print follow from it. Nothing is stored: every figure is read from posted documents, stock movements or the ledger when asked for.

## Definitions
| Term | Meaning |
|---|---|
| Before discount | price × quantity of the invoice lines, without gift cards sold (a card is a debt until it is spent) |
| Net sales | before discount − discounts − returns − tax. A return counts on the day it was given back, not on the day of the sale |
| Average basket | net sales with returns added back ÷ number of invoices |
| Items per transaction | pieces sold ÷ number of invoices |
| Cost of goods sold | cost recorded on the invoice line when it was sold, less the cost of goods put back on the shelf. The ledger also holds what no sale line shows: bill price differences, late freight, supplier returns and count differences. Without those the two agree to the fils |
| Profit on sales, sales margin | by product, category or branch: net sales − cost recorded on the invoice lines; ÷ net sales. The report also shows the cost of sales in the books and the difference, which no sale line explains |
| Gross profit | the income statement's: revenue − cost of sales in the books (net profit report) |
| Net profit | revenue − cost − commissions − expenses, from the ledger, by branch |
| Stock value | quantity × average cost now |
| Stock turnover | cost of what was sold ÷ average of the opening and closing value; the yearly figure multiplies it by 365 ÷ days |
| Stock age | what is on hand is taken from the latest receipts backwards (oldest sold first); moving goods between places does not make them younger |
| Dead stock | on hand, received before the period, and not sold in it |
| Comparison | the same number of days just before, or the same dates a year earlier. No percentage is shown when the earlier figure is zero or less |
| Business day | starts at 04:00 Kuwait time, as in the rest of the program |

Statutory use of these figures needs a qualified accountant's review (ACCOUNTING_RULES).

## Who sees what
A report opens with any one of its permissions. Cost, value and profit columns also need `report.view.cost_profit`. A member of some branches sees those branches; a member tied to
places sees only their stock; reports that make sense only for the whole company are hidden from the rest. Files need `data.export` and are logged. Text that begins like a formula is written as text.

## The reports

### Sales and profit
| Report | Filters | Permission (any) | Feature |
|---|---|---|---|
| Daily sales (`sales_daily`) | period, compare, branch, product, category, brand | `pos.invoices.view` | — |
| Hourly sales (`sales_hourly`) | period, compare, branch, product, category, brand | `pos.invoices.view` | — |
| Monthly sales (`sales_monthly`) | period, compare, branch, product, category, brand | `pos.invoices.view` | — |
| Sales by branch (`sales_by_branch`) | period, compare, branch, product, category, brand | `pos.invoices.view` | — |
| Sales by register (`sales_by_register`) | period, compare, branch, product, category, brand | `pos.invoices.view` | — |
| Sales by cashier (`sales_by_cashier`) | period, compare, branch, product, category, brand | `pos.invoices.view` | — |
| Sales by product (`sales_by_product`) | period, compare, branch, product, category, brand | `pos.invoices.view` | — |
| Sales by category (`sales_by_category`) | period, compare, branch, product, category, brand | `pos.invoices.view` | — |
| Sales by brand (`sales_by_brand`) | period, compare, branch, product, category, brand | `pos.invoices.view` | — |
| Sales by customer (`sales_by_customer`) | period, compare, branch, product, category, brand | `customers.view` | — |
| Takings by payment method (`sales_by_payment`) | period, compare, branch | `pos.invoices.view` | — |
| Sales discounts (`discounts`) | period, compare, branch, product, category, brand | `pos.invoices.view` | — |
| Returns (`returns`) | period, compare, branch, product, category, brand | `pos.invoices.view` | — |

### Stock
| Report | Filters | Permission (any) | Feature |
|---|---|---|---|
| Current stock (`stock_now`) | branch, place, product, category, brand | `inventory.view` | — |
| Stock valuation (`stock_value`) | branch, place, product, category, brand | `report.view.cost_profit` | — |
| Inventory movements (`stock_moves`) | period, branch, place, product, category, brand | `inventory.view` | — |
| Movement summary by product (`stock_move_totals`) | period, branch, place, product, category, brand | `inventory.view` | — |
| Stock aging (`stock_aging`) | branch, place, product, category, brand | `inventory.view` | — |
| Fast-moving products (`stock_fast`) | period, branch, place, product, category, brand | `inventory.view` | — |
| Slow-moving products (`stock_slow`) | period, branch, place, product, category, brand | `inventory.view` | — |
| Dead stock (`stock_dead`) | period, branch, place, product, category, brand | `inventory.view` | — |
| Stock turnover (`stock_turnover`) | period, branch, place, product, category, brand | `report.view.cost_profit` | — |
| Low-stock products (`stock_low`) | branch, place, product, category, brand | `inventory.view` | — |
| Negative-stock exceptions (`stock_negative`) | period, branch | `pos.invoices.view` | — |
| Near-expiry products (`expiry_near`) | branch, place, product, category, brand, days | `inventory.view` | `expiry` |
| Expired products (`expiry_past`) | branch, place, product, category, brand | `inventory.view` | `expiry` |
| Batches (`batches`) | branch, place, product, category, brand | `inventory.view` | `batches` |
| Serial numbers (`serials`) | branch, place, product, category, brand | `inventory.view` | `serials` |
| Stock discrepancies (`stock_discrepancies`) | period, branch, place, product, category, brand | `inventory.view` | — |
| Count results (`count_differences`) | period, branch, place, product, category, brand | `inventory.view` | `stocktaking` |

### Purchasing
| Report | Filters | Permission (any) | Feature |
|---|---|---|---|
| Purchases by supplier (`purchases_by_supplier`) | period, compare, branch, product, category, brand, supplier | `inventory.order`, `inventory.order.approve`, `report.view.cost_profit` | — |
| Purchase price changes (`purchase_prices`) | period, branch, product, category, brand, supplier | `inventory.order`, `inventory.order.approve`, `report.view.cost_profit` | — |
| Open purchase orders (`orders_open`) | branch, supplier | `inventory.order`, `inventory.order.approve`, `report.view.cost_profit` | `purchase_orders` |
| Pending receipts (`receipts_pending`) | branch, product, category, brand, supplier | `inventory.view` | `purchase_orders` |
| Supplier delivery performance (`supplier_delivery`) | period, branch, supplier | `inventory.order`, `inventory.order.approve`, `report.view.cost_profit` | `purchase_orders` |
| Supplier balances (`supplier_balances`) — whole company | supplier | `inventory.order`, `inventory.order.approve`, `report.view.cost_profit` | — |

### Finance
| Report | Filters | Permission (any) | Feature |
|---|---|---|---|
| Profit by product (`profit_by_product`) | period, compare, branch, product, category, brand | `report.view.cost_profit` | — |
| Profit by category (`profit_by_category`) | period, compare, branch, product, category, brand | `report.view.cost_profit` | — |
| Goods profit by branch (`profit_by_branch`) | period, compare, branch, product, category, brand | `report.view.cost_profit` | — |
| Net profit (`profit_net`) | period, compare, branch | `report.view.cost_profit` | — |
| Cost of goods sold (`cogs`) | period, branch | `report.view.cost_profit` | — |
| Expenses (`expenses`) | period, compare, branch | `accounting.view` | — |
| Cash flow (`cash_flow`) — whole company | period | `accounting.view` | `retail_accounting` |
| Customer receivables (`receivables`) | branch | `customers.credit`, `accounting.view` | — |
| Supplier payables (`payables`) — whole company | — | `accounting.view`, `inventory.order`, `inventory.order.approve`, `report.view.cost_profit` | — |
| Payment settlements (`settlements`) — whole company | period | `accounting.view` | — |

## Insights
Plain arithmetic on the company's own records. No model is used and nothing leaves the server; an outside service may only be added as an option the company switches on.
A finding about a person is a question, never a verdict, and changes nothing by itself.

| Insight | Rule shown to the user |
|---|---|
| Order now (`reorder`) | From the last 8 weeks' sales, the supplier's delivery time and a safety stock. The quantity covers the delivery time and two weeks, less what is on hand and on order. |
| Slow and dead stock (`slow`) | Not sold in the last 90 days, or enough on hand for more than 90 days. Highest value first. |
| Goods that may expire unsold (`expiry`) | Assuming the earliest to expire is sold first at the last 8 weeks' pace, this is what would be left on its last day. Consider an offer, or moving it to another branch. |
| Purchase prices that went up (`cost_up`) | The latest receipt of the product cost at least 5% more than the one before, in the last 60 days. Review the selling price or the supplier. |
| Unusual discounts (`discounts`) | The last 30 days, for people with at least 20 invoices. Shown when their rate is twice the usual or more and far from everyone else's. There may be an ordinary reason: ask before you judge. |
| Unusual returns (`returns`) | The last 30 days, for people with at least 20 invoices. Shown when their rate is twice the usual or more and far from everyone else's. There may be an ordinary reason: ask before you judge. |
| Repeated drawer shortages (`drawer`) | Three or more short shifts for the same person in the last 60 days, among shifts they opened. |
| Products that keep going missing (`missing`) | Short in two or more approved counts within six months. |
| Sales trend (`trend`) | The last four full weeks against the four before, by category. Categories that changed by 20% or more are shown. |
| Coming season (`season`) | Products that sold at least one and a half times their monthly average in next month of last year. Needs a full year of sales. |
| Bought together (`together`) | From the last six months' invoices. “Together” counts invoices with both; “times chance” is how strong the link is. Useful for shelves, offers and what to suggest to a customer. |

* Order now: order point = daily pace × delivery time + 1.65 × daily spread × √delivery time, never under the product's reorder level. Delivery time is the supplier's measured one, or 7 days.
  Orders and requests already open are subtracted. The button makes a purchase request, which is approved as usual.
* Unusual discounts and returns: at least 20 invoices, a rate of 3% or more, twice the usual or more, and over three spreads (median absolute deviation) from the others. With fewer than three people, a
  person is compared with their own 90 days before; with neither, nothing is said. Offers and coupons are not counted as a cashier's discount.
* The limits are constants at the top of each part of `insights.py`; they were chosen by judgement and should be tuned on a real shop's history.
