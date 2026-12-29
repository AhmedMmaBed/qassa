# The chart of accounts

Screen: Accounting → Retail accounting → Chart of accounts (`accounting.setup` to change it). Code: `apps/finance/services/chart.py`,
`apps/accounting/services/tree.py`. Not approved by an accountant.

## What the company can arrange
- **Any account under any other of the same type**, for example each bank under "Bank". The account above may have entries and a posting
  rule already: it keeps them. Its line shows the total with everything under it, and what was entered on it directly.
- **New top-level accounts.** The type (asset, liability, equity, revenue, expense) decides the statement and cannot be changed later.
- **A heading**: nothing is entered on it.
- **The number, the names and the place.** Entries point at the account itself, not at its number, so none is changed; earlier entries
  are shown with the new number. Reports frozen at closing keep the number they were closed with.

When a number changes, the screen lists every account under it with its number now and the new one (1 → 100: 11 → 1001, 1102 → 100102).
The person approves the whole list or changes that one number alone. A number already used stops the change; it is saved whole or not at all.
Every change is in the audit log with the numbers before and after.

## What is refused, and why
| Refused | Reason |
|---|---|
| Anything under customers, suppliers, stock, packages and other control accounts | Their balance is the sum of the statements of each customer or supplier; an amount beside them would belong to nobody |
| Another type than the account above | The total would mix two statements |
| An account under itself | |
| Stopping an account with a balance, a posting rule or active accounts under it | |

## Reports
An account without a posting rule of its own counts with the nearest account above it that has one: a bank under "Bank" is cash in the
cash flow and in the MOCI statements, and a cost under "Cost of products sold" is in the gross profit. A line chosen for an account in
the MOCI mapping comes first.

Sales, expenses, settlements and transfers still post to the account of their posting rule ("Bank" itself), not to one bank under it. The
rule can be moved to another account while the old one is empty. Choosing the bank on each payment is not built.
