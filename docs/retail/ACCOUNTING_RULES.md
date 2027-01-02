# Accounting rules

Entries added by the retail work. They are **proposals until a qualified accountant has approved them**; the salon entries are unchanged.
Every entry goes through `post_entry`: balanced, idempotent per source document, never edited or deleted, corrected only by a reversing document.

| Event | Debit | Credit | Phase |
|---|---|---|---|
| Opening stock import | retail inventory | opening balance equity | 2 |
| Refund to store credit | sales returns (and stock back at cost) | customer wallet | 3 |
| Sale paid with store credit | customer wallet | retail sales | 3 |
| Exchange | a credit note to the wallet, then a new invoice partly paid from it; the difference is paid, refunded or left as credit | | 3 |
| Cash moved between drawer and safe | none: both are the same cash account | | 3 |
| Transfer between branches: sent | retail inventory (stays with the sender, in transit) | retail inventory | 4 |
| Transfer between branches: received | retail inventory, receiving branch | retail inventory, sending branch | 4 |
| Lost on the road | inventory adjustment loss | retail inventory | 4 |
| Count difference | as an ordinary stock adjustment: loss or gain against retail inventory | | 4 |
| Expired goods written off | inventory adjustment loss | retail inventory | 4 |
| Warranty replacement | inventory adjustment loss | retail inventory | 4 |
| Move inside one branch | none: same branch, same account | | 4 |
| Purchase request, quotation, order, approval | none: nothing is owed or owned yet | | 5 |
| Goods received on an order | as an ordinary receipt: inventory against goods received not invoiced, at the order's price after discounts | | 5 |
| Freight, customs … added to a receipt, or a bill price difference | inventory for pieces of that receipt still in stock, cost of sales for pieces sold (the oldest are taken to be sold first) | payables of the carrier or agent | 5 |
| Goods sent back, invoice already recorded | payables, at the price paid | inventory at average cost; the difference from the price paid corrects the pieces that stay, and only the share of what was sold since goes to cost of sales. Freight paid on the returned pieces is a cost | 5 |
| Goods sent back before the invoice | goods received not invoiced, at the price paid | same | 5 |
| Damaged or stale goods written down to what they can be sold for | inventory losses | inventory; the pieces stay in stock at the lower cost | 7 |
| Debit note used on another bill | none: both sides are payables of the same supplier | | 5 |
| Supplier gives money back | bank or cash drawer | payables | 5 |
| Gift card sold | cash, bank … | gift cards (a liability) | 6 |
| Gift card spent | gift cards | sales, as for any payment | 6 |
| Goods paid with a card come back | sales returns | gift cards | 6 |
| Offer or coupon discount | none of its own: sales are posted net of discounts | | 6 |
| Payment on account | as an ordinary payment of each invoice | | 6 |
| Sale with tax inside the price | as an ordinary sale | sales net of tax; the tax to output tax (2150) | 7 |
| Return of a taxed sale | sales returns net; output tax for its share | as an ordinary return | 7 |
| Tax on a supplier bill or landed cost | input tax (1160) | payables; the goods stay at cost without tax | 7 |
| Taxed goods sent back | payables with their tax | input tax for its share | 7 |
| Tax period closed | output tax | input tax; the difference to tax payable (2151), either way | 7 |
| Tax paid or received | tax payable / bank | bank / tax payable | 7 |
| Money of an own payment method reaches the bank | bank for the net, payment fees for the fee | clearing account of other methods | 7 |
| Expired goods, count differences, goods lost in transit, warranty | their own account once the owner adds the activity's accounts; the accounts above until then | retail inventory | 7 |
| Customer's debt written off | bad debts (other expenses until the company has that account) | receivables, on the invoice's branch | 8 |
| Written-off debt paid later | first receivables / the account the write-off went to, dated today; then the ordinary payment | | 8 |
| Goods returned on a written-off debt | the ordinary return, then receivables / the account the write-off went to, for what the customer never paid | | 8 |
| Write-off made by mistake | its entry reversed, dated today; only while nothing came back on it | | 8 |

## How amounts are found
* Money and discounts are split over lines so that the parts always add up to the whole and no part is below zero.
* Part of a sale paid with a gift card goes back to that card, in a return and in an exchange. It never becomes cash.
* Goods sent back to a supplier are valued at the price on its invoice.
* Points are earned on what the customer kept: a return takes back its share.
* Count differences are part of the cost of sales, whether or not they have an account of their own.
* A settlement cannot be dated before the sales it settles, counted for that payment method alone.
* **Written-down goods** (`services/carrying.py`): freight or a dearer bill that lands on them is Dr Inventory losses, a cheaper bill Cr Inventory losses, up to the write-down still inside
  them. Sent back to the supplier, they give back the loss of the pieces that go (own cost less what they were written down to). The goods of a later receipt are not concerned.
  When their price recovers, the loss is given back up to what the pieces still there lost: Dr Inventory, Cr Inventory losses, dated the day it is entered.
* **Return to the supplier:** the difference between the debit note and the average cost corrects the goods that shared that average, wherever they were moved since (other places, on the road,
  other branches of the same company). Only the share of what was sold or used goes to cost of sales.
* **Bad debts** (`pos/services/bad_debts.py`): a write-off is a document on one invoice, never above what is still owed. It is an operating expense, outside cost of sales and gross profit. Revenue
  and output tax are not reduced. It records a debt known to be lost; it is **not** an allowance for expected losses (IFRS 9), which is not built.
* An expired gift card stays owed. Its last day can be moved later, never earlier.
* Each place keeps the value of its goods to the fils beside the average cost, so the stock accounts equal the shelves exactly. The last piece takes what is left.
* An own payment method's settlement and a tax return are cancelled on their own screen; their entries cannot be reversed from the journal.

## Sales tax
Off for everyone: it needs the `tax` feature **and** a registration of the legal entity. Kuwait has no VAT at present.
* Prices include tax. Registering never changes what a customer pays; the tax is `price × rate / (100 + rate)`, rounded per line.
* The rate is the one in force on the accounting date of the sale. A rate that has been used is never edited: a new one starts on a later day.
* Registration cannot start in the past. It stays in force if the feature is later switched off; it ends only with a last day.
* Closing a period empties both tax accounts up to that day, so a late entry falls in the next return. The latest unpaid return can be taken back.
* Gift cards are not taxed when sold; the goods bought with them are. Packages cannot be sold while registered.
* Input tax on ordinary expenses is entered with a journal entry on 1160 and shown apart in the return.
* The return is a working paper. Nothing is submitted to any authority.

## Books check
`finance.services.reconcile` compares every document with its entry and every control account with its documents. It reports and never corrects.

## Questions for the accountant
1. Is the customer wallet account (a liability) the right home for store credit, or should it have its own account?
2. Should opening stock go to opening balance equity or to owner's capital?
3. Should expired goods, count differences, goods lost in transit and warranty replacements each have their own expense account?
4. Is weighted average per place acceptable, or must cost be averaged over the whole company?
5. Goods sent back: the difference between average cost and the price paid corrects the pieces that stay, and the share of what was sold goes to cost of sales. Is that split right?
6. Should freight and customs on goods already sold go to cost of sales, or to an expense account?
7. Count differences stay part of the cost of sales, also when they have an account of their own. Is that right?
8. Are the tax entries, per-line rounding and the treatment of gift cards right for the country concerned? How should packages sold before registration be treated when used?
9. When may the balance of an expired gift card be taken to income, if at all?
10. Bad debts: is an operating expense right, should output tax on them ever be reduced, and is an allowance for expected losses needed?
