# Tracker

The only place that holds the current state of a feature. "In review" means built, with its automated tests passing, in a pull request that is not merged. "No" under release means not in any store or customer's hands. The number in brackets is the phase.

| Feature | State | Before | Changes | App | Server module | Depends on | Risk | Tests | Real device | Released | Open |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Audit and documents | In review | — | — | all | — | — | Low | — | — | No | — |
| Shared look | In review | Three separate looks | `packages/kuw1_ui` | KUW1 now; till in 3, customers in 5 | — | — | Low | 6 automated | Not tested | No | — |
| Workspaces | In review | Tabs worked out in the app | Server list, switcher | KUW1 | features | Look | Medium | Automated | Not tested | No | Reception and Employee in 2 |
| The day: periods, comparison, time | In review | One day | `days`, `from`, `as_of` | KUW1 | pos, reporting | — | Medium: money | Automated | Not tested | No | Accountant has not compared |
| Open shifts | In review | Inside the day | Own screen | KUW1 | pos | Workspaces | Low | Automated | Not tested | No | — |
| Approvals | In review | Complete | New look, opened from notifications | KUW1 | pos, inventory | — | Low | Automated | Not tested | No | — |
| Notifications in the app | In review | None | Eight kinds, read, mute | KUW1 | notifications | Workspaces | Medium | Automated | Not tested | No | Seen up to two minutes late |
| Push | Blocked by external dependencies | None | Sender built; the app's part is not | KUW1 | notifications | Firebase, APNs | Medium | Sender only | Not tested | No | Off |
| Devices, sign-out from afar, lowest version | In review | Password change ended sessions | List, sign out | KUW1 | identity | — | Medium: security | Automated | Not tested | No | — |
| Stock work | In review | Complete | New look only | KUW1 | inventory | Look | Low | Automated | Not tested | No | — |
| Plans for the app | Waits for the owner | Shop Chains only | Proposal | KUW1 | platform | Owner | High: commercial | — | — | No | — |
| Fingerprint or face | Missing | None | Local unlock | KUW1 | — | Devices | Low | — | — | No | — |
| Sync centre | Partially implemented | History and strip | One screen for all queues | KUW1 | — | — | Medium | Automated in part | Not tested | No | — |
| Customers (2) | Missing in the app | Dashboard | Screens | KUW1 | customers | Phase 1 | Medium: personal data | — | — | No | — |
| Appointments, waiting queue (2) | Missing in the app | Dashboard | Screens | KUW1 | booking | Phase 1 | Medium | — | — | No | — |
| Invoices, reading (2) | Missing in the app | Dashboard | Screens | KUW1 | pos | Phase 1 | Medium: money | — | — | No | — |
| Reports (2) | Missing in the app | Dashboard | Screens | KUW1 | reporting | Phase 1 | Medium: money | — | — | No | — |
| Staff, commissions (2) | Missing in the app | Dashboard | Screens | KUW1 | staff | Phase 1 | Medium: personal data | — | — | No | — |
| Loyalty, ratings (2) | Missing in the app | Dashboard | Screens | KUW1 | loyalty | Phase 1 | Low | — | — | No | — |
| Till for shops (3) | Missing in the app | `RetailPOS.tsx` | Native till, offline, hardware | KUW1 POS | pos | Look | High: money | — | — | No | Needs hardware |
| Expenses, safe, petty cash (4) | Missing in the app | Dashboard | Screens | KUW1 | finance | Phase 1 | High: money | — | — | No | Accountant |
| Suppliers, purchasing (4) | Missing in the app | Dashboard | Screens | KUW1 | inventory | Phase 1 | High: money | — | — | No | Accountant |
| Statements, KNET (4) | Missing in the app | Dashboard | Screens | KUW1 | accounting, payments | Phase 1 | High: money | — | — | No | Accountant |
| Stamp cards, gift cards, coupons, ratings (5) | Missing in the app | Dashboard, web | Screens | KUW1 Customer | loyalty | Look | Medium | — | — | No | — |
| Online payment (5) | Disabled by configuration | Deposit | — | KUW1 Customer | payments | Merchant account | High: money | — | — | No | — |
| Insights (6) | Missing | Shop alerts and suggestions | Fixed rules first | KUW1 | reporting | 2, 4 | Medium | — | — | No | — |
