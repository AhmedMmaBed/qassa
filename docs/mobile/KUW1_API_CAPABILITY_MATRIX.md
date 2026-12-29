# Services and their API

Roles: **O** owner, **M** manager, **C** cashier, **A** accountant, **S** stock keeper, **E** end customer. A company can change what a role may do; the permission decides, not the role's name. "Deployed" is explained in the [audit](KUW1_EXISTING_FEATURE_AUDIT.md). The full list of addresses is `docs/openapi.yaml`.

| Service | Roles | Salons | Shops | In an app today | API | State | Phase |
|---|---|---|---|---|---|---|---|
| Day summary, branches side by side | O M | Yes | Yes | `pda` | Yes | Deployed; by plan | 1 |
| Approvals: orders, transfers, counts, drawer differences | O M | Drawer | Yes | `pda` | Yes | Deployed; by plan | 1 |
| Open shifts and cash in drawers | O M | Yes | Yes | `pda` (view), till (own shift) | Yes | Deployed | 1 |
| Stock lookup, receiving, counting, transfers, labels, tasks | S M | Lookup | Yes | `pda` | Yes | Deployed; never on a handheld | 1 (as it is) |
| Appointments and queue | M C | Yes | No | Customers' side only; `pda` | Yes | Deployed | 2 |
| Customers, children, debts, statements | M C | Yes | Yes | Till, in part; `pda` | Yes | Deployed | 2 |
| Invoices and returns | O M C | Yes | Yes | Till; `pda` | Yes | Deployed | 2, reading |
| Sales reports | O M A | Yes | Yes | `pda` | Yes | Deployed | 2 |
| Shop reports, alerts and suggestions | O M A | No | Yes | Alerts, in part; `pda` | Yes | Deployed; by plan | 2 |
| Staff, schedules, commissions, tips | O M | Yes | Yes | `pda` | Yes | Deployed | 2 |
| Loyalty, stamp cards, coupons, gift cards | M C E | Yes | Yes | `mobile` (Phase 5); `pda` | Yes | Deployed | 2 |
| Ratings from customers | O M E | Yes | Yes | `pda` | Yes | Deployed; needs WhatsApp | 2 |
| Expenses, safe and petty cash, bank deposits | O A M | Yes | Yes | `pda`, in review | Yes | Deployed | 4 |
| Suppliers, purchase orders, bills, statements | O A S | Yes | Yes | Till and `pda`, in part | Yes | Deployed | 4 |
| Income statement, balance sheet, trial balance, KNET settlement | O A | Yes | Yes | `pda`, in review | Yes | Deployed | 4, reading |
| Journal entries, closing, chart of accounts, tax, XBRL | A | Yes | Yes | No | Yes | Deployed; XBRL is a draft | Web |
| Products, prices, services, offers | O M | Yes | Yes | Lookup | Yes | Deployed | 4, simple edits |
| Importing, printing design, users and roles, feature switches | O | Yes | Yes | No | Yes | Deployed | Web first |
| Social media marketing | O M | Yes | Yes | No | Yes | **Off** | When it opens |
| Online payment | O E | Yes | No | Deposit button | Yes | **Off**: no live merchant account | When it opens |
| Notifications inside the app | O M A S | Yes | Yes | `pda` | Yes (Phase 1) | In review | 1 |
| Push notifications | All | — | — | No | Sender (Phase 1) | **Off**: needs a Firebase project and a part in the app | 1, later |
| Subscription and invoices from KUW1 | O | Yes | Yes | No | Yes | Deployed | Web only |
| Online shop, delivery, pharmacy | — | — | — | No | No | **Not built** | — |
| Selling | C | Yes | Yes | Till, salons and shops | Yes | Deployed | 3 |

WhatsApp messages and the customers' sign-in code need the company's own connected number.

## Added in Phase 1
| Address | For |
|---|---|
| `GET /workspaces?branch_id=` | The groups of screens this person is offered |
| `GET /manage/summary?days=` | The same summary over 1 to 92 days; new fields `from`, `days`, `as_of`. Without `days` the old answer is unchanged |
| `GET /alerts`, `/alerts/unread`, `POST /alerts/read`, `GET`/`PATCH /alerts/preferences` | Notification centre |
| `GET`/`POST`/`DELETE /auth/app-devices`, `DELETE /auth/app-devices/{id}` | Devices of the person's own account |

## Added in Phase 2
| Address | For |
|---|---|
| `GET /staff/me?date=` | The signed-in employee's own hours, visits and, if allowed, commission |
| `GET`/`PUT /staff/{id}/login` | Tying a person of the staff to a login of the company; needs `users.manage` |

Everything else in Phase 2 uses the addresses the dashboard uses. Nothing was removed or renamed.

## Changed in Phase 3
No address was added. `POST /pos/offline/sync` accepts one more field in a receipt, `attempt`: the key of the online request that got no answer. If that request made an invoice, the receipt joins it and no second one is posted. When the server cannot tell yet, the receipt stays a conflict (`attempt_unknown`) for a person. Receipts without the field work as before.

The shop till uses what the web till uses: `/retail/scan`, `/retail/products`, `/pos/quote`, `/pos/checkout`, `/pos/held`, `/pos/voids`, `/pos/invoices/{id}/credit-notes`, `/pos/approvals`, `/pos/registers`, `/pos/offline/*`.

## Phase 4
No address was added or changed. `GET /workspaces` may offer five more screens: `treasury`, `expenses`, `buying`, `settlements`, `statements`. An app from before ignores them.

## Added in Phase 5
All need the customer's own sign-in, answer for that customer in that company only, and add nothing to the database's structure.

| Address | For |
|---|---|
| `GET /app/wallet` | Cards, programmes to join, gift cards, coupons, offers, store credit, debts, points |
| `POST /app/programs/{id}/join` | Joining a published programme |
| `GET /app/visits` | Past invoices, 20 at a time |
| `POST /app/visits/{id}/rate` | One rating, within 60 days, when the company asks for ratings |
| `GET /app/notices` | Bookings, rewards, things about to end, gifts, coupons, visits to rate |
| `GET`, `POST /app/me/profile` | Own details and consent to messages; the mobile number is read only |

An older server has none of them: the app then shows an error with "try again" on those screens, and booking works as before. So the server is updated first.

## Added in Phase 6
| Address | What |
|---|---|
| `GET /insights` | Existed. Each finding now also has `nature`: `fact`, `indicator`, `prediction` or `suggestion`. New findings: `branches`, `products`, `margin`, `staff` |
| `GET /alerts` | Each alert now also has `branch_id`. New kinds: `insight.expiry`, `insight.cost_up`, `insight.margin`, `insight.returns`, `insight.drawer` |
| `GET /workspaces` | May offer one more screen, `insights`. An app from before ignores it |
| Every address under `/app/` that writes | A view-only company answers `salon_read_only`; signing in, cancelling a booking, deleting the account and withdrawing consent still work |

Nothing in the database changes.
