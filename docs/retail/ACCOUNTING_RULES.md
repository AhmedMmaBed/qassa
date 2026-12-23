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

## Questions for the accountant
1. Is the customer wallet account (a liability) the right home for store credit, or should it have its own account?
2. Should opening stock go to opening balance equity or to owner's capital?
3. Should expired goods, count differences, goods lost in transit and warranty replacements each have their own expense account?
4. Is weighted average per place acceptable, or must cost be averaged over the whole company?
