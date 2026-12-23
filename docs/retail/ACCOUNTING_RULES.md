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
| Freight, customs … added to a receipt | inventory for pieces still in stock, cost of sales for pieces sold | payables of the carrier or agent | 5 |
| Goods sent back, invoice already recorded | payables, at the price paid | inventory at average cost; the difference goes to cost of sales | 5 |
| Goods sent back before the invoice | goods received not invoiced, at the price paid | same | 5 |
| Debit note used on another bill | none: both sides are payables of the same supplier | | 5 |
| Supplier gives money back | bank or cash drawer | payables | 5 |
| Gift card sold | cash, bank … | gift cards (a liability) | 6 |
| Gift card spent | gift cards | sales, as for any payment | 6 |
| Goods paid with a card come back | sales returns | gift cards | 6 |
| Offer or coupon discount | none of its own: sales are posted net of discounts | | 6 |
| Payment on account | as an ordinary payment of each invoice | | 6 |

## Questions for the accountant
1. Is the customer wallet account (a liability) the right home for store credit, or should it have its own account?
2. Should opening stock go to opening balance equity or to owner's capital?
3. Should expired goods, count differences, goods lost in transit and warranty replacements each have their own expense account?
4. Is weighted average per place acceptable, or must cost be averaged over the whole company?
5. Goods sent back leave at average cost and the difference to the price paid goes to cost of sales. Should it have its own account?
6. Should freight and customs on goods already sold go to cost of sales, or to an expense account?
7. When may the balance of an expired gift card be taken to income, if at all?
