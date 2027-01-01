# Architecture of the three apps

| App | Folder | Package id (Android / iOS), unchanged | For |
|---|---|---|---|
| KUW1 | `pda/` | `com.qassa.qassa_retail` / `com.qassa.qassaRetail` | Everyone who works in the business |
| KUW1 POS | `pos_tablet/` | `com.qassa.qassa_pos` / `com.qassa.qassaPos` | The till |
| KUW1 Customer | `mobile/` | `app.qassa.qassa_app` / `app.qassa.qassaApp`; branded builds have their own | The salon's customers |

The till never waits for anything of the other two: no notification, report or workspace is read or written while selling.

## Shared packages
| Package | State | Reason |
|---|---|---|
| `kuw1_ui` | Built | The three apps need the same colours, type, logo, falcon, motion and states |
| `kuw1_storage` | Built | The till and KUW1 both keep a shop's goods on the device: one JSON file for each branch, outside the app's settings. Nothing secret |
| `kuw1_api`, `kuw1_auth` | Not yet | The three clients differ (customer token, till PIN, staff session). The till keeps its own client: device signature, PIN sessions and offline sales have no use in `pda` |
| `kuw1_permissions`, `kuw1_business` | Not needed | The server works workspaces out; an app only reads the list |
| `kuw1_hardware` | Built | The scanner: typing, built-in, camera. Used by KUW1 and the till. Printing stays in the till, its only user |
| `kuw1_sync` | Not built | The two queues differ: signed receipts of a device, and movements of a person. One shared queue would only hide that |
| `kuw1_core`, `kuw1_localization`, `kuw1_notifications` | Not yet | One user each today |

A package may not depend on an app, and `kuw1_ui` depends on Flutter and `url_launcher` only.

## Order of dependencies
```
kuw1_ui ── KUW1 look ── workspaces ── daily work (2) ── money (4)
                     └─ notifications ── push (Firebase project)
kuw1_ui ── shop till (3) ── hardware tests
kuw1_ui ── customer app (5)
owner's decision on plans ── KUW1 for salons and small shops
```

## Where the specification and the system differ
| Specification | System | Decision |
|---|---|---|
| Refresh tokens and their rotation | A session cookie of 12 hours, kept on the server | The session stays: it can be ended at once, which a token cannot. No second way to sign in |
| The app for every plan | `management_app` only in "Shop Chains" | Proposal only, until the owner approves |
| Snapshots of the dashboard without a connection | Money figures are not kept on the phone | Stays so: a lost phone should not show them. The app says that it is offline |
| Reception and Employee workspaces | Their screens are Phase 2 | A workspace appears with its first screen, never empty |

## Where later services of the customer app will fit
A tab appears when the server says the company has it: `bookable` does this for bookings today. A product catalogue, online orders, delivery tracking and support each need their server part first. Until then nothing about them is shown, not even as "coming soon".
