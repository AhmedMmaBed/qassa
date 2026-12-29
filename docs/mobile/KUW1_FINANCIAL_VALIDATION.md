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
| Drawers, safes, petty cash, bank in the books | `GET /accounting/treasury` | Existing treasury tests | Not asked |
| Expenses | `GET /accounting/expenses` | Existing tests | Not asked |
| KNET, gateway and own methods not yet at the bank | `GET /accounting/settlements`, `/method-settlements` | Existing tests | Not asked |
| Income statement, balance sheet, trial balance, cash flow, one account | The dashboard's own addresses | Existing tests | Not asked |
| Supplier's open invoices and account | `GET /inventory/payables`, `/purchasing/accounts` | Existing tests | Not asked |

Recording money from the app (Phase 4):

- One form is one entry with one `Idempotency-Key`. When no answer comes, the form is locked as it was sent, says so, and sends the same again with the same key; leaving asks first.
- Without a connection nothing is recorded and nothing is kept for later.
- Amounts are whole fils as text, at most three decimals. A binary fraction is never made.
- Period, posting date, approval limits and permissions are checked by the server; the app shows its refusal.
- Taking a document back is the server's reversing entry. Nothing is edited or deleted.
- Statements carry the line that an accountant has to review them, and say so when the two sides do not agree.

Tried on 29 December 2026 on a local copy with made-up data, through the addresses the app uses: an expense, one paid later and taken back, cash into a safe and to the bank, a KNET settlement, an order received, invoiced and partly paid. The trial balance and the balance sheet agreed and `check_books` found no difference. The same expense sent three times with one key was recorded once. A cashier was refused every one of these addresses that was tried.

Sales are not receipts, and profit is shown only with the permission for it and named "in the books".

**No money screen is called ready before an accountant has compared it with the dashboard, the general ledger and the statements.** That has not happened yet. Decisions still open for the accountant are in [ACCOUNTING_REVIEW.md](../ACCOUNTING_REVIEW.md).
