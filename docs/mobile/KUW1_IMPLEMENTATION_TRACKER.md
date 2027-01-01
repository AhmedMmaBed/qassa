# Tracker

The only place that holds the current state of a feature. "In review" means built, with its automated tests passing, in a pull request that is not merged. "Merged" means it is in `main`; it is not deployed to the live server by that. "No" under release means not in any store or customer's hands. The number in brackets is the phase.

| Feature | State | Before | Changes | App | Server module | Depends on | Risk | Tests | Real device | Released | Open |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Audit and documents | Merged | — | — | all | — | — | Low | — | — | No | — |
| Shared look | Merged | Three separate looks | `packages/kuw1_ui` | KUW1 and the till; customers in 5 | — | — | Low | 6 automated | Not tested | No | — |
| Workspaces | Merged | Tabs worked out in the app | Server list, switcher | KUW1 | features | Look | Medium | Automated | Not tested | No | — |
| The day: periods, comparison, time | Merged | One day | `days`, `from`, `as_of` | KUW1 | pos, reporting | — | Medium: money | Automated | Not tested | No | Accountant has not compared |
| Open shifts | Merged | Inside the day | Own screen | KUW1 | pos | Workspaces | Low | Automated | Not tested | No | — |
| Approvals | Merged | Complete | New look, opened from notifications | KUW1 | pos, inventory | — | Low | Automated | Not tested | No | — |
| Notifications in the app | Merged | None | Eight kinds, read, mute | KUW1 | notifications | Workspaces | Medium | Automated | Not tested | No | Seen up to two minutes late |
| Push | Blocked by external dependencies | None | Sender built; the app's part is not | KUW1 | notifications | Firebase, APNs | Medium | Sender only | Not tested | No | Off |
| Devices, sign-out from afar, lowest version | Merged | Password change ended sessions | List, sign out | KUW1 | identity | — | Medium: security | Automated | Not tested | No | — |
| Stock work | Merged | Complete | New look only | KUW1 | inventory | Look | Low | Automated | Not tested | No | — |
| Plans for the app | Waits for the owner | Shop Chains only | Proposal | KUW1 | platform | Owner | High: commercial | — | — | No | — |
| Fingerprint or face | Missing | None | Local unlock | KUW1 | — | Devices | Low | — | — | No | — |
| Sync centre | Partially implemented | History and strip | One screen for all queues | KUW1 | — | — | Medium | Automated in part | Not tested | No | — |
| Customers, family, debts, statement (2) | Merged | Dashboard | Search, file, add and edit | KUW1 | customers | Phase 1 | Medium: personal data | Automated | Not tested | No | Joining two files, groups and limits stay on the dashboard |
| Appointments, waiting queue (2) | Merged | Dashboard | Day, next step, new, move | KUW1 | booking | Phase 1 | Medium | Automated | Not tested | No | No calendar view; the invoice is issued at the till |
| Invoices, reading (2) | Merged | Dashboard | List and one invoice | KUW1 | pos | Phase 1 | Medium: money | Automated | Not tested | No | Returns stay at the till |
| Reports (2) | Merged | Dashboard | Sales; a shop's reports as cards or table | KUW1 | pos, reporting | Phase 1 | Medium: money | Automated | Not tested | No | No export; accountant has not compared |
| Staff, hours, time off, commissions (2) | Merged | Dashboard | Screens; a person tied to a login | KUW1 | staff | Phase 1 | Medium: personal data | Automated | Not tested | No | Hours are set, and commissions paid out, on the dashboard |
| Loyalty of a customer, ratings (2) | Merged | Dashboard | Points and packages in the file; ratings | KUW1 | loyalty, notifications | Phase 1 | Low | Automated | Not tested | No | Rules stay on the dashboard; stamp cards and gift cards in 5 |
| Employee's own page (2) | Merged | None | `GET /staff/me` | KUW1 | staff | Phase 1 | Medium: personal data | Automated | Not tested | No | Own commission needs a permission the owner gives |
| Stock in 2 | Merged | Complete | Stock reports of a shop open in the app | KUW1 | inventory | Phase 1 | Low | Automated | Not tested | No | Nothing else was changed |
| Till for shops: selling, cart, prices, discounts, customer, held carts (3) | Merged | `RetailPOS.tsx` | Native till on phones and tablets; prices from `/pos/quote` | KUW1 POS | pos, retail | Look | High: money | Automated; live against a local server | Not tested | No | Accountant; hardware |
| Payment: cash, KNET, transfer, own methods, gift card, store credit, on account, split (3) | Merged | Web till | Native | KUW1 POS | pos | — | High: money | Automated; cash, KNET and split also live | Not tested | No | KNET is written down by the cashier, not read from the machine |
| Returns and exchanges of a shop (3) | Merged | Web till | By quantity, serials, damaged goods | KUW1 POS | pos | — | High: money | Automated and live | Not tested | No | Need internet |
| Sale without an answer (3) | Merged | The web till could repeat it | One key kept until it is settled; `attempt` on the server | KUW1 POS, server | pos | — | High: money | Automated and live | Not tested | No | The web till does not send `attempt` yet |
| Selling without internet, sync screen (3) | Merged | Salons in the app; shops on the web | The web till's rules, 60 shared carts | KUW1 POS | pos | — | High: money | Automated and live | Not tested | No | Removing an item offline is not recorded |
| Scanners, camera, drawer (3) | Merged | KUW1 only | `packages/kuw1_hardware` | KUW1 POS, KUW1 | — | — | Medium | Automated in part | Not tested | No | [Devices](KUW1_HARDWARE_COMPATIBILITY.md) |
| Selling gift cards at the till (3) | Merged | Web till | Native; the number is shown and printed once, with a square code | KUW1 POS | pos | — | High: money | Automated; live against a local server | Not tested | No | Needs internet; printing the code not tried on paper |
| Cash between the drawer and the safe (3) | Merged | Dashboard, KUW1 app | From the shift screen; one key until it is answered | KUW1 POS | accounting | — | High: money | Automated; live against a local server | Not tested | No | Taken back elsewhere |
| Manager's card, choosing the till (3) | Merged | Web till | Returns, exchanges, closing, removing an item | KUW1 POS | pos | — | Medium: security | Automated in part | Not tested | No | — |
| Salon till: new look, phone layout (3) | Merged | Old look, tablets only | Colours, bottom bar, session in secure storage | KUW1 POS | — | Look | Medium | Existing tests and live | Not tested | No | Light mode only |
| Expenses, safe, petty cash, bank deposits (4) | Merged | Dashboard | Screens: list, record, pay, move, confirm, cancel | KUW1 | accounting | Phase 1 | High: money | Automated | Not tested | No | Accountant has not compared; needs a connection |
| Suppliers, purchasing (4) | Merged | Dashboard | Open invoices, paying, account; orders, the supplier’s invoice | KUW1 | inventory | Phase 1 | High: money | Automated | Not tested | No | Accountant has not compared; larger units, discounts, quotes, returns and landed cost stay on the dashboard |
| Statements, KNET (4) | Merged | Dashboard | Income, balance sheet, trial balance, cash flow, one account; settlements | KUW1 | accounting, finance | Phase 1 | High: money | Automated | Not tested | No | Accountant has not compared; no export |
| Wallet: stamp and loyalty cards, points, gift cards, coupons, offers, store credit, debts (5) | Merged | Dashboard, till | One screen; joining a card | KUW1 Customer | customers, loyalty, pos | Look | Medium: personal data | Automated and live | Not tested | No | Gift card codes are never shown; the reward is given at the till |
| Visits and their rating (5) | Merged | WhatsApp link for ratings | Past invoices, one rating each within 60 days | KUW1 Customer | customers, notifications | Look | Medium: personal data | Automated; refusal of a second rating live | Not tested | No | — |
| Notices inside the app (5) | Merged | — | Worked out when read; coupons only for those who agreed to offers | KUW1 Customer | customers | Look | Low | Automated and live | Not tested | No | No push; "seen" is kept on the phone only |
| Own details and consent (5) | Merged | Dashboard | Name, email, language, messages | KUW1 Customer | customers | Look | Medium: personal data | Automated and live | Not tested | No | The mobile number cannot be changed in the app |
| Shops without bookings (5) | Merged | Booking app only | No booking tabs, words of a shop | KUW1 Customer | customers | Look | Low | Automated and live | Not tested | No | No online shopping |
| New look; branded builds keep theirs (5) | Merged | One look | KUW1's look and dark mode in its own app only | KUW1 Customer | — | `kuw1_ui` | Medium: white label | Automated; the branded preparation was run on a copy | Not tested | No | No branded Android or iOS build was made |
| Online payment (5) | Disabled by configuration | Deposit | — | KUW1 Customer | payments | Merchant account | High: money | — | — | No | — |
| Insights (6) | Merged | Eleven findings, on the dashboard only | Kind of each finding; branches, products, margins, people; the screen; purchase request from the suggestion | KUW1; the kind also on the dashboard | reporting | 2, 4 | Medium: money, people | Automated | Not tested | No | Shops only; accountant has not compared; how useful the limits are is not known until real shops use them |
| Smart alerts (6) | Merged | Low stock, the day's summary | Five findings, once a week for each branch | KUW1 | notifications | Insights | Low | Automated | Not tested | No | Inside the app only until Firebase |
| Outside AI (6) | Waits for the owner | None | None | — | — | A data policy | High: privacy | — | — | No | Nothing is sent anywhere |
| Customers' app of a view-only company (6) | Merged | Entries were still taken | Refused, but cancelling, leaving and withdrawing consent | KUW1 Customer | customers | — | Medium: security | Automated | Not tested | No | — |
| KUW1 for the stores (7) | In review | Only the other two apps were prepared | Privacy list for Apple, privacy link, its part of the privacy page, a choice in Store build, a check that it builds for iOS | KUW1 | — | Store accounts | Low | Builds | Not tested | No | Pictures for the stores |
| Shared storage for large copies (7) | In review | In the settings (KUW1); own code (till) | `packages/kuw1_storage`; search works its text out once | KUW1, KUW1 POS | — | — | Medium: offline goods | Automated; live | Not tested | No | Old copies are moved once |
| Old and new versions together, upgrade (7) | In review | Not checked | Two tills against two servers; a made-up database upgraded | KUW1 POS, server | all | — | High: money | Live against local servers | Not tested | No | Rehearsal on a copy of the real data |
