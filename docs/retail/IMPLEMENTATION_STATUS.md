# Implementation status

Meaning of the columns: **built** = code is on this branch; **tested** = an automated test or a local browser run covers it;
**needs** = a device, an outside account or an approval that this branch cannot supply. Nothing here is deployed.

| Phase | Built | Tested | Needs |
|---|---|---|---|
| 0 Audit and baseline | yes | existing suite run on unchanged `main` | — |
| 1 Industries, activities, features, limits, wizard | yes | `tests/test_features.py`, browser run of the wizard and feature screens | owner: which plans get which retail features and at what price |
| 2 Products, variants, barcodes, units, price lists, import | yes | `tests/test_retail_products.py`; browser run of the product list, new product, lists and import screens (Arabic desktop, English phone) | accountant: opening stock is posted Dr inventory / Cr opening balance |
| 3 Retail POS | yes | `tests/test_retail_till.py`, `cart.test.ts`; browser run of scan, hold, resume, sale, exchange, quotation, manager approval, split payment, variants, X report (Arabic desktop), till and drawer (English phone) | accountant: store credit and exchanges go through the customer wallet account |
| 4 Inventory | yes | `tests/test_retail_stock.py`, `countQueue.test.ts`, `cart.test.ts`; browser run of balances, moving stock, a transfer with a shortage, a blind count, batches, serial numbers, a sale by serial number (Arabic desktop) | accountant: transfer, loss and warranty entries (ACCOUNTING_RULES) |
| 5 Procurement | yes | `tests/test_retail_procurement.py`; browser run of an order by the carton, approval, partial receiving with a batch and invoice, a return, freight, a supplier statement, a request, comparing two quotations (Arabic desktop), new order (phone) | accountant: supplier return, refund and landed cost entries (ACCOUNTING_RULES) |
| 6 Promotions, loyalty, credit | yes | `tests/test_retail_promotions.py`; browser run of offers and codes, an offer in the till, selling, spending, refunding and replacing a gift card, credit limit, statement and its print, payment on account, merge, segments (Arabic desktop), some screens on a phone and in English | accountant: gift card entries and expired balances (ACCOUNTING_RULES); a lawyer on expiry of gift cards |
| 7 Accounting and tax | yes | `tests/test_retail_accounting.py`; browser run of cash flow, account movements, stock cost, books check, settlement of an own method, adding an activity's accounts, tax registration and rates, a taxed sale and receipt, a taxed purchase, the return (Arabic desktop) | accountant: every phase 7 entry and the tax return (ACCOUNTING_RULES); a tax adviser before any company registers |
| 8 Hardware and offline | no | | real devices |
| 9 PDA and management apps | no | | Flutter SDK, devices |
| 10 Reports and insights | no | | |
| 11 Regression, security, performance | no | | |

## Known gaps
- Phase 2: the variants, price list, bulk price and image dialogs are built and covered by API tests, but were not clicked through in a browser.
- Label printing and offline price lists with phase 8.
- The catalogue already lists features of later phases. A feature that is not built must be switched off for everyone
  (`is_active = false`) before this branch is merged.
- Currencies are limited to those with three decimals (KWD, BHD, OMR, JOD), because the money engine rounds to three.
- Phase 3: printing goes through the browser. Receipt printers, cash drawer kick and customer display are phase 8. The till's offline mode sells
  at base prices and base units only (price lists, cartons, exchanges and approvals need a connection) until phase 8.
- Phase 4: products tracked by serial number cannot be sold offline. Warranty screens are covered by API tests only.
- Phase 5: orders and quotations are printed or read out to suppliers; nothing is sent to them automatically. A wrong landed cost cannot be undone
  from a screen: it needs a correcting journal entry. Orders of a branch are approved by anyone with the permission; there are no approval limits by amount.
- Phase 6: points rules, coupon limits per customer, a price list for one customer, group credit fields and the addresses and consents tabs are covered by API
  tests or by the build only, not clicked through. Consents are recorded; sending campaigns to a segment is not built.
- Phase 7: closing, paying and taking back a tax period, editing an account, changing a posting rule, tax on order receipts, supplier bills and landed cost
  are covered by API tests or the build only, not clicked through. An offline receipt shows no tax split until it is synced. Packages cannot be sold while registered for tax.
- Baseline finding on `main`, not caused by this branch: `test_concurrent_bookings_for_the_same_slot_only_one_wins`
  can fail now and then with a PostgreSQL deadlock (once in five runs).
