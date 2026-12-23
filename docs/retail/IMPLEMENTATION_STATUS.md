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
| 8 Hardware and offline | yes | `tests/test_retail_offline.py`, `retail.test.ts` (60 carts equal to the server's), `hardware.test.ts`, `bridge/` tests; browser run of devices, tests, labels, both kinds of customer screen, a weighed sale, an offline sale and its sync (Arabic desktop) with a pretend printer and scale | a real printer, drawer, label printer, scale and scanner; a signed installer for the bridge |
| 9 PDA and management apps | yes | `tests/test_retail_handheld.py`, `flutter test` in `pda/`; browser run of a web build of the app and of the dashboard's Tasks and Users screens (PDA_APPLICATION lists what was clicked) | an APK and iOS build, handhelds, a label printer; a Firebase account for push notifications |
| 10 Reports and insights | yes | `tests/test_retail_reports.py` (every report opened, sorted, compared and exported; figures against the ledger and the stock cards), `reporting.test.ts`; browser run of the reports, sorting, comparison, print, Excel, the insights and a purchase request made from them (Arabic desktop and phone, English desktop) | a shop's real history to judge the alert limits; accountant: the KPI definitions in REPORTS |
| 11 Regression, security, performance | yes | the whole suite, eight acceptance scenarios, migrations both ways and a restore, 100,000 products and 2.1 million lines (TEST_PLAN, SECURITY_REVIEW, PERFORMANCE_REPORT) | staging copy of the real data; an outside penetration test |

## Known gaps
- Phase 2: the variants, price list, bulk price and image dialogs are built and covered by API tests, but were not clicked through in a browser.
- Online channels, delivery and pharmacy dispensing are not built. They are in the catalogue and switched off for everyone (`is_active = false`).
  ARCHITECTURE has the design for channels; pharmacy waits for its legal requirements.
- Currencies are limited to those with three decimals (KWD, BHD, OMR, JOD), because the money engine rounds to three.
- Phase 4: products tracked by serial number cannot be sold offline. Warranty screens are covered by API tests only.
- Phase 5: orders and quotations are printed or read out to suppliers; nothing is sent to them automatically. A wrong landed cost cannot be undone
  from a screen: it needs a correcting journal entry. Orders of a branch are approved by anyone with the permission; there are no approval limits by amount.
- Phase 6: points rules, coupon limits per customer, a price list for one customer, group credit fields and the addresses and consents tabs are covered by API
  tests or by the build only, not clicked through. Consents are recorded; sending campaigns to a segment is not built.
- Phase 7: closing, paying and taking back a tax period, editing an account, changing a posting rule, tax on order receipts, supplier bills and landed cost
  are covered by API tests or the build only, not clicked through. Packages cannot be sold while registered for tax.
- Phase 8: nothing was run on a physical device (HARDWARE_INTEGRATION). USB printing, labels through the browser's print window, offline group prices, points and split
  payment are covered by tests or the build only, not clicked through.
- Phase 9: no build for Android or iOS was made here and nothing ran on a handheld. Push notifications and approval of expenses are not built (PDA_APPLICATION).
- Phase 10: the coming season needs a year of sales and was tested only for its silence without one. Products often bought together are not offered at the till; the endpoint exists. PDF is the browser's own print to PDF.
- Baseline finding on `main`, not caused by this branch: `test_concurrent_bookings_for_the_same_slot_only_one_wins`
  can fail now and then with a PostgreSQL deadlock (once in five runs).

## Release readiness
**The code is ready for review and for a staging copy. It is not ready for customers yet**, because of what only people and devices can settle:

| Needed | Who | Blocks |
|---|---|---|
| Review and approval of the merge | owner | everything |
| A rehearsal of the migrations on a staging copy of the real database | owner, with whoever runs the server | release |
| Entries and policies read by a qualified accountant (ACCOUNTING_RULES has the questions) | accountant | the first retail customer |
| Which plans include which features, and prices | owner | selling it |
| The shop's own printer, drawer, scale, scanner and handheld | pilot shop | promising that hardware |
| A signed installer for the bridge | owner (certificate) | network printers at customers |
| An outside penetration test | outside company | selling widely |
| Legal opinion on expiry of gift cards | lawyer | cards that expire |
| Tax adviser | adviser | any company registering for tax |
| Firebase account | owner | push notifications only |

Salons are not affected: every new feature is off for them and their tests pass unchanged.

Suggested order: review → staging copy → merge with everything off → one pilot shop for two weeks → open to others.
