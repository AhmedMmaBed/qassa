# What exists: the audit before Phase 1

Read from the code at `main` `ad71d26` on 28 December 2026. Later changes are in the [tracker](KUW1_IMPLEMENTATION_TRACKER.md), which is the only place that holds the current state of a feature.

**Words used.** *Tested* means automated tests in this repository. "Deployed" means that the code is in the build that `/api/v1/version` reported that day (`9790b4f`). It does not mean that a customer uses it; nothing here shows actual customer use. **No feature of any of the three apps has been verified on a physical device in this work.**

## Baseline
| Suite | Result before any change |
|---|---|
| Backend | 887 passed, 3 failed when run in four parallel processes. The two files concerned pass alone (25 of 25): plan rows are missing when other files run first in the same process |
| Frontend | type check clean, 137 of 137 |
| `pda` | 26 of 26 |
| `mobile` | 10 of 10 |
| `pos_tablet` | 3 passed, 8 skipped (they need a prepared server) |

## Apps
| Feature | App | Status |
|---|---|---|
| Sign-in, second step, company, branch, place | `pda` | Implemented and verified by tests |
| Stock lookup, receiving, counts, transfers, losses, tasks, labels | `pda` | Implemented and verified by tests; no handheld or printer tried |
| Waiting movements sent once with the same key | `pda` | Implemented and verified by tests |
| Manager's day, approvals | `pda` | Implemented and verified by tests; only in the plan "Shop Chains" |
| Period, comparison with an equal period, time of the figures | `pda`, server | Missing |
| Workspaces by permission | — | Missing (tabs were worked out inside the app) |
| Notification centre, push | — | Missing |
| List of devices, signing one out | — | Missing (a password change ended sessions) |
| Dark mode, shared look | — | Missing |
| Unlocking with a fingerprint or face | — | Missing |
| iOS build of `pda` | `pda` | Implemented but untested |
| Salon till: sale, shift, returns, instalments, printing, drawer, offline, PIN | `pos_tablet` | Implemented; few automated tests in the app, its server rules are tested |
| Till for shops | web only | Missing in the app; complete in `RetailPOS.tsx` |
| Till on a phone | `pos_tablet` | Requires improvement: laid out for tablets |
| Booking, deposits, children, points, packages, deleting the account | `mobile` | Implemented; 10 tests |
| Online payment of a deposit | `mobile` | Disabled by configuration: no live merchant account |
| Sign-in code and messages by WhatsApp | `mobile` | Blocked by the company's own connected number |
| Stamp cards, gift cards, coupons, ratings in the app | — | Missing in the app at the time of the audit; built in Phase 5 |
| Salon-branded builds | `mobile/tool/salon_app.py` | Implemented but untested here |

Services and their API are in the [capability matrix](KUW1_API_CAPABILITY_MATRIX.md).

## Reused, not rebuilt
The session and its checks; the feature system (`apps/features`); permissions and branch scope; `reports.sales`; the reorder rule; the outbox of the server; the audit log; the outbox, vault, scanner and labels of `pda`.

## Debt and risks
| Finding | Consequence | Handling |
|---|---|---|
| Three copies of API client, storage and texts of errors | A fix is made three times | Shared package only when an app next needs the change |
| Backend tests depend on their order in one parallel process | Red without a fault | Known; CI runs them in one process |
| Amounts are shown through text formatting, sums are the server's | None today | Rule kept: no sums in the apps |
| Installed apps talk to newer servers, and new apps to older ones | A screen can break | New addresses only, nothing removed; the app works without them |
| Package ids carry the old name | Cannot be changed without losing updates | Kept |

## Migrations needed
Phase 1: four tables (`identity 0005`, `notifications 0008` and `0009`). They only add; no existing row changes. The features and plans need none until the owner decides (see the [entitlement matrix](KUW1_ENTITLEMENT_MATRIX.md)).

## Order
Look → workspaces → notifications and devices → daily work → shop till → money → customers. Each step uses the one before it.
