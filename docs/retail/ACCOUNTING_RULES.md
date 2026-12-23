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

## Questions for the accountant
1. Is the customer wallet account (a liability) the right home for store credit, or should it have its own account?
2. Should opening stock go to opening balance equity or to owner's capital?
