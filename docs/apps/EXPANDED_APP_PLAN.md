# The expanded KUW1 app: inventory and plan

Status: **proposal, waiting for the owner's choice.** No app code has been written. Read from the code on 28 December 2026; nothing here was tried on a real device.

"Production" below means that the code is in the build that `/api/v1/version` reported that day (`9790b4f`), not that a customer uses it. `KUW1_FEATURE_VERIFICATION.md` still lists the shop features as "Test"; it was written before PR 13 was merged.

## 1. What exists

| App | For | Has | Lacks |
|---|---|---|---|
| `mobile/` | A salon's customer | Code by WhatsApp, booking, own bookings, deposit, children, points and packages, deleting the account | Stamp cards, gift cards, rating, shops |
| `pos_tablet/` | Salon till, tablets only | Selling, shift, invoices, returns, instalments, purchases, printing, drawer, offline sales, PIN | Barcode selling for shops; phone layout |
| `pda/` | Shops' stock staff and managers | Sign-in with second step, companies, branches, places, permissions, stock work with an offline queue, labels, the manager's day, approvals | Everything else in the dashboard |
| `frontend/` | Everyone at work | Every service | It is a website |

Two gaps to know:
- A shop's cashier has no native till. Shops sell in the web till (`RetailPOS.tsx`) with the print bridge.
- `management_app` and `pda` are only in the plan "Shop Chains", so no salon can open the manager's part today, although its endpoints are not limited to shops.

## 2. Services

Roles: **O** owner, **M** manager, **C** cashier, **A** accountant, **S** stock keeper, **E** end customer. The role templates can be edited by each company; the permission decides, not the role's name. Every row marked "Yes" under API is used by the dashboard today.

| Service | Roles | Salons | Shops | In an app today | API | State | Phase |
|---|---|---|---|---|---|---|---|
| Day summary, branches side by side | O M | Yes | Yes | `pda` | Yes | Production; by plan | 1 |
| Approvals: orders, transfers, counts, drawer differences | O M | Drawer | Yes | `pda` | Yes | Production; by plan | 1 |
| Open shifts and cash in drawers | O M | Yes | Yes | `pda` (view), till (own shift) | Yes | Production | 1 |
| Stock lookup, receiving, counting, transfers, labels, tasks | S M | Lookup | Yes | `pda` | Yes | Production; never on a handheld | 1 (as it is) |
| Appointments and queue | M C | Yes | No | Customers' side only | Yes | Production | 2 |
| Customers, children, debts, statements | M C | Yes | Yes | Till, in part | Yes | Production | 2 |
| Invoices and returns | O M C | Yes | Yes | Till | Yes | Production | 2, reading |
| Sales reports | O M A | Yes | Yes | No | Yes | Production | 2 |
| Shop reports, alerts and suggestions | O M A | No | Yes | Alerts, in part | Yes | Production; by plan | 2 |
| Staff, schedules, commissions, tips | O M | Yes | Yes | No | Yes | Production | 2 |
| Loyalty, stamp cards, coupons, gift cards | M C E | Yes | Yes | Points for customers | Yes | Production | 2 |
| Ratings from customers | O M E | Yes | Yes | No | Yes | Production; needs WhatsApp | 2 |
| Expenses, safe and petty cash, bank deposits | O A M | Yes | Yes | No | Yes | Production | 3 |
| Suppliers, purchase orders, bills, statements | O A S | Yes | Yes | Till and `pda`, in part | Yes | Production | 3 |
| Income statement, balance sheet, trial balance, KNET settlement | O A | Yes | Yes | No | Yes | Production | 3, reading |
| Journal entries, closing, chart of accounts, tax, XBRL | A | Yes | Yes | No | Yes | Production; XBRL is a draft | Web |
| Products, prices, services, offers | O M | Yes | Yes | Lookup | Yes | Production | 3, simple edits |
| Importing, printing design, users and roles, feature switches | O | Yes | Yes | No | Yes | Production | Web first |
| Social media marketing | O M | Yes | Yes | No | Yes | **Off** | When it opens |
| Online payment | O E | Yes | No | Deposit button | Yes | **Off**: no live merchant account | When it opens |
| Push notifications | All | — | — | No | **No** | **Not built** | 4 |
| Subscription and invoices from KUW1 | O | Yes | Yes | No | Yes | Production | Web only |
| Online shop, delivery, pharmacy | — | — | — | No | No | **Not built** | — |
| Selling | C | Yes | Yes | Till, salons | Yes | Production | Stays in the till |

WhatsApp messages and the customers' sign-in code need the company's own connected number.

## 3. Shape

**Recommended: a family of three.**

1. **KUW1**, the work app, for everyone who works in the business. It grows from `pda/`, which already has sign-in, permissions, companies, branches and the offline queue. Each person sees what their permissions allow; the server decides. The package id stays.
2. **KUW1 POS**, the till, stays apart: printing, drawer, offline sales and PIN are tried there, tablets in salons depend on its id, signature and update channel, and a fault in a report must never stop a sale. It gets the new look only.
3. **The booking app** for customers, and its salon-branded builds, stays apart and light. A customer has no use for accounting code, and the branded builds must keep the salon's identity.

**Weighed and not recommended**
- *One app for customers, staff and till.* Bigger, asks everyone for camera, Bluetooth and location, needs two kinds of review account, and one fault stops everything. Technically possible, since neither `mobile/` nor `pda/` has been published.
- *A new Flutter app.* It would write again the sign-in, queue and scanner that exist and have tests.
- *The website in a frame* (`exp/manager-dashboard`). Apple's guideline 4.2 asks for an app "beyond a repackaged website". Daily screens are native. A few rare office pages may open on the web later, after the security review has agreed how the session is passed.

**Consequences**
- Names clash: PR 59 calls the customers' app "KUW1" and `pda` "KUW1 Retail". If this shape is chosen, the work app becomes "KUW1" and the customers' app "KUW1 Booking". Nothing is published yet, so this is the time.
- No plan prices, upgrade buttons or links to pay for a subscription in the iOS app (guideline 3.1.3). The app is a companion for companies that are already customers.
- Reviewers need a sample company with sample data (guideline 2.1).

## 4. Look

- **Icon:** the crossed bars, white on blue `#1364E8` (`frontend/site/assets/brand/app-icon.svg`), with Android's adaptive and one-colour versions. POS has the same mark on navy and the booking app blue bars on white, so that the three are told apart.
- **Start:** a still native splash in the same blue, then the bars cross, the falcon lands and the name appears, at most 0.9 s. It covers loading that happens anyway and never adds a wait; a touch skips it.
- **Between pages:** the falcon with the section's name, at most 0.6 s, the first time a section is opened after the app starts. After that a 0.2 s slide, which follows the reading direction.
- **No motion** when the device asks for less, on slow devices (measured by the first frames), and never in selling, paying, scanning or printing.
- **Colour and type:** the tokens of `KUW1_BRAND_GUIDELINES.md`; Noto Sans Arabic and Manrope. Dark mode from the same tokens.
- **Language:** Arabic first, right to left; English mirrored. Codes and amounts stay left to right, three decimals.
- **Pictures:** only the poses in use, at 480 px (about 40 KB each).
- **Salon-branded builds** keep the salon's icon, colours and name and get no falcon.

One small shared Flutter package (`packages/kuw1_ui`: colours, logo, falcon, transitions) serves the three apps, so the look is made once.

## 5. Phases

| Phase | Content | Done when |
|---|---|---|
| 1. The owner's pocket | `packages/kuw1_ui`; `pda/` in the new look with icon, start and transitions; home screen by permission; the day, branches, shifts and approvals for salons and shops; stock work unchanged | Existing and new tests pass; a trial APK starts on the emulator; the owner has tried it on their phone |
| 2. The day's work | Appointments, customers, invoices, reports, staff, loyalty, ratings | Same, with a sample salon and a sample shop |
| 3. Money and buying | Expenses, safe, suppliers, orders, statements, simple product edits | Same, and an accountant has compared the figures with the dashboard |
| 4. The family | New look in the till and the booking app; push notifications; stores | Tried on real devices with a real printer |

Each phase is its own pull request, reviewed by the security chat before a merge.

**Needs from outside:** an Apple developer account for any trial on an iPhone, a Google Play account for the store, and Firebase for notifications. The stores chat follows these. An iOS build of `pda/` has never been run.

## 6. The owner's decisions

1. Three apps, or customers and staff in one?
2. The names: "KUW1" for the work app and "KUW1 Booking" for customers?
3. The new icon, and the motion: calm (as in section 4) or the falcon on every page as on the web?
4. Which plans include the work app? Today only "Shop Chains". Recommended: the owner's part in every plan, handhelds sold as now.
