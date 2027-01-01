# What remains

## Needs the owner
| What | For | Until then |
|---|---|---|
| Approval of the [plans proposal](KUW1_ENTITLEMENT_MATRIX.md) | KUW1 for salons and small shops | Only "Shop Chains" |
| Apple developer account | Any trial on an iPhone, the App Store, iOS push | Android only |
| Google Play developer account | The store | Trial file by hand |
| A Firebase project (free) | Notifications while the app is closed | Notifications inside the app |
| The limit from which a return is "high" | A notification about high returns | Not built |
| A phone, a handheld and a printer | Real tests | Marked as not tested |
| An accountant's comparison | Money screens | Not called ready |
| A merchant account for online payment | Paying in the customer app | Off |

## Phase 1, not built
Unlocking with fingerprint or face; the app's part of push; the sync centre; notifications for upcoming appointments, failed devices and failed sending.

## Phase 3, not built
- **On the web till only:** quotations, weighing scales on a cable, the customer's screen, "bought together", keyboard shortcuts.
- **Removing an item without internet** is not recorded; with "the card for removing" switched on it needs internet.
- **Dark mode in the till.** The salon screens still have fixed light colours.
- **Phones in the store.** The store build still leaves phones out (`docs/POS_ANDROID_RELEASE.md`). The phone layout exists now; opening it is decided after a test on a real phone.
- **The web till** can still repeat a sale when the answer is lost and the page is closed. The server is ready for it (`attempt`).
- Restaurant, wholesale and self-checkout: no approved need and no server behind them.

## Follow-ups of phases 3 and 4
- A cash move waiting for a manager is taken back in the KUW1 app or on the dashboard, not at the till.
- A money form that got no answer is remembered only while it is open. It should survive closing the app, as in the till.

## Later phases
2. Merged. On the dashboard only: calendar view, joining customers, setting working hours, paying commissions out, exporting reports.
3. Merged; what is left of it is above.
4. Merged. On the dashboard only: chart of accounts, manual entries, closing, tax, larger units and discounts on an order, quotes, returns to suppliers, landed cost, exporting. Waits for an accountant.
5. Merged. Not built, because the server has nothing for it: online shopping, order and delivery tracking, support chat. Push needs Firebase. Online payment stays off.
   - The app's name is still open; nothing was renamed.
   - A branded app on a real phone: its icon and start picture must be the salon's own.
6. Merged. Findings by fixed rules for shops; salons have none of their own yet. No company data goes to an outside AI service without an approved policy.
7. In review. Done: old and new tills with the live and the next server, the upgrade of a made-up database, every screen of the KUW1 app against a real server, large lists of goods, what the stores ask of the KUW1 app, the order of a release.
   - **Needs the owner:** a real tablet, phone, printer and scanner; store accounts; an accountant; reading the privacy page.
   - **Needs the live server:** the rehearsal on a copy of the real database.
   - **Not done:** pictures of the KUW1 app for the stores, and new pictures of the till: the present ones show its old look. Best taken on the real device.
