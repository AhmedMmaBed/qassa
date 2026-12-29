# Selling without internet

The shop till builds on the offline till the salons already had (decision D-013). A company that does not use the retail POS gets the
same offline bundle and the same screen as before.

## How it works
1. **Snapshot.** While connected, a registered device saves what the branch sells: products, barcodes, units, prices by quantity and
   customer group, simple offers, customers, coupons, own payment methods, tax rates, and whether the shift is open.
   Code: `apps/pos/services/offline.py` and `offline_retail.py`.
2. **Selling.** When the connection drops the till shows `OfflineRetailPOS`. It opens the cart the online till was holding.
   `frontend/src/offline/retail.ts` works out prices, offers, discounts and tax in whole fils, by the server's own rules.
3. **Saving.** The receipt is signed with the device's key and saved in the browser's database (IndexedDB) before it is printed. If it cannot
   be saved, nothing is printed and the cashier is told not to hand over the goods. The number `OFF-device-serial` is taken in one database
   transaction, so two tabs cannot take the same one.
4. **Sending.** When the connection returns, receipts are sent in order. A receipt sent twice makes one invoice. The server checks the signature, posts the
   sale at the time it happened, and gives it its real invoice number.
5. **Review.** A receipt that is posted but differs from the server's view is marked for review, with the reason. One that cannot be posted stays as a conflict
   and can be tried again. None is ever dropped.

The calculation is tested against the server: `backend/tests/test_retail_offline.py` writes 60 carts with the server's numbers
(`PARITY_OUT=…`), and `retail.test.ts` must reach the same totals, discounts and tax for each line.

## Policies
| Case | What happens |
|---|---|
| Price changed after the snapshot | The customer keeps the price paid. Marked `price_changed` |
| Offer changed, ended or used up | The customer keeps the discount given. Marked `offer_changed` |
| Offers with limits, codes, customer groups, a minimum, or that combine products | Not applied offline. The till lists them under "offers that do not work without internet" |
| Price list made for one customer | Not carried. The customer group's price is |
| Stock | The last known quantity goes down with each offline sale and the till warns when it runs out, but does not stop the sale. At sync a real shortage makes a conflict until stock is corrected; the usual inventory rules are not bypassed |
| Serial numbers | Not sold offline: another till could sell the same number |
| Discounts and lowest price | The same limits as online, from the snapshot, and checked again by the server |
| Price changes and manager approval | Need internet |
| Coupons | Fixed and percent coupons only. Those for one customer or limited per customer are left out |
| Points | Can be spent up to the balance in the snapshot. If they were spent elsewhere, the points become a manual discount and the receipt goes to review |
| Payment | Cash, K-Net, bank transfer and the shop's own methods, alone or split. K-Net keeps the shop's reference rule; a transfer always needs its reference |
| Sales on account, store credit, gift cards | Need internet: their balance lives on the server |
| Returns and exchanges | Need internet |
| New customers | Added after the connection returns |
| Closed shift | The till does not sell. If the drawer was closed before the receipt arrived its cash is matched with the shift's overage or waits for approval ([rules](../accounting/OFFLINE_RECONCILIATION.md)) |
| Closed accounting period | The receipt stays as a conflict until someone with the permission deals with it. The period is not opened by itself |
| Tax | From the rates in the snapshot, printed on the provisional receipt. The invoice's tax is the server's |
| Training | A training receipt that arrives after real work began is not posted. It is marked `training_sale` |

## Protection on the device
* The device's signing key cannot be read out by a page (non-extractable browser key).
* Signing out deletes the saved customers and prices. Receipts not yet sent stay, with the key needed to send them.
* The browser is asked to keep the data when space runs low. It may refuse; clearing the browser's data before sending loses unsent receipts.
* The saved data is not encrypted beyond what the computer's own disk encryption gives. Use a locked account on each till.

## The KUW1 POS app
From version 1.10 the app sells for shops too, by these same rules (`pos_tablet/lib/retail/shop.dart`), and must reach the same 60 totals. What is different on a phone or tablet is in the
[mobile document](../mobile/KUW1_OFFLINE_SYNC_ARCHITECTURE.md).

## Not covered
Stock counts keep working offline on the web (phase 4). Purchasing, transfers, reports and settings need internet.
