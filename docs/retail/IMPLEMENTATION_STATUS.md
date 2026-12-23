# Implementation status

Meaning of the columns: **built** = code is on this branch; **tested** = an automated test or a local browser run covers it;
**needs** = a device, an outside account or an approval that this branch cannot supply. Nothing here is deployed.

| Phase | Built | Tested | Needs |
|---|---|---|---|
| 0 Audit and baseline | yes | existing suite run on unchanged `main` | — |
| 1 Industries, activities, features, limits, wizard | yes | `tests/test_features.py`, browser run of the wizard and feature screens | owner: which plans get which retail features and at what price |
| 2 Products, variants, barcodes, units, price lists, import | yes | `tests/test_retail_products.py`; browser run of the product list, new product, lists and import screens (Arabic desktop, English phone) | accountant: opening stock is posted Dr inventory / Cr opening balance |
| 3 Retail POS | no | | |
| 4 Inventory | no | | |
| 5 Procurement | no | | |
| 6 Promotions, loyalty, credit | no | | |
| 7 Accounting and tax | no | | accountant's review |
| 8 Hardware and offline | no | | real devices |
| 9 PDA and management apps | no | | Flutter SDK, devices |
| 10 Reports and insights | no | | |
| 11 Regression, security, performance | no | | |

## Known gaps
- Phase 2: the variants, price list, bulk price and image dialogs are built and covered by API tests, but were not clicked through in a browser.
- Buying by the carton arrives with phase 5, label printing and offline price lists with phase 8, batch and serial import with phase 4.
- The catalogue already lists features of later phases. A feature that is not built must be switched off for everyone
  (`is_active = false`) before this branch is merged.
- `warehouses`, `registers` limits are stored but only enforced once those objects exist (phases 3 and 4).
- Currencies are limited to those with three decimals (KWD, BHD, OMR, JOD), because the money engine rounds to three.
- Baseline finding on `main`, not caused by this branch: `test_concurrent_bookings_for_the_same_slot_only_one_wins`
  can fail now and then with a PostgreSQL deadlock (once in five runs).
