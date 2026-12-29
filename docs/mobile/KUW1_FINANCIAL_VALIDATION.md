# Figures of money in the apps

The server is the only ledger. The apps add, round or estimate nothing; they show text the server sent, with three decimals for the dinar. The one exception is the till without internet, described below.

| Figure | Source | Compared in tests with | Accountant |
|---|---|---|---|
| Net sales, invoices, average, returns | `reports.sales`, the dashboard's report | The dashboard's report of the same day | Not asked |
| Several days | The same report over the range | The sum of its days | Not asked |
| Previous period | Invoices less returns by business day | The same | Not asked |
| Profit of the period | `reports.sales`, from posted entries | Existing report tests | Not asked |
| Cash in open drawers | The shift's own calculation | Existing shift tests | Not asked |
| Total of a sale in the shop till | `/pos/quote`; the server refuses a sale whose total differs | A live sale and `check_books` | Not asked |
| Total of a sale without internet | Worked out on the device in whole fils (`BigInt`), checked again by the server; a difference goes to review | 60 carts with the server's numbers | Not asked |
| Worth of returned goods, money given back | The web's rule in whole fils, checked again by the server | The web's own cases; a live return and exchange | Not asked |
| Owed to suppliers and by customers | Existing balances | Existing tests | Not asked |

Sales are not receipts, and profit is shown only with the permission for it and named "in the books".

**No money screen is called ready before an accountant has compared it with the dashboard, the general ledger and the statements.** That has not happened yet. Decisions still open for the accountant are in [ACCOUNTING_REVIEW.md](../ACCOUNTING_REVIEW.md).
