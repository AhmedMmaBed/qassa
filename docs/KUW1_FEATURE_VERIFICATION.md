# KUW1 feature verification

What the public site may say, and the code behind it. Checked on 27 December 2026 against `main` (`3b75337`) and `feature/multi-industry-retail` ([PR 13](https://github.com/AhmedMmaBed/qassa/pull/13)), which this branch contains.

- **Live**: on `main`, used by the salon system. Approved to advertise.
- **Test**: built on PR 13 only. The site speaks of it as available, because this branch ships together with PR 13: **do not publish the site before PR 13 is live**. To publish earlier, set `RELEASED.retail` to false in `frontend/site/brand.ts` and restore the "coming soon" wording.
- **Not built**: no code. "Planned" or not mentioned.

Paths are under `backend/apps/` unless they start with another folder.

## KUW1 POS

| Feature | Status | Source | Marketing | Limits |
|---|---|---|---|---|
| Sell services and products | Live | `pos/services/sales.py`, `frontend/src/pages/POS.tsx` | Approved | Salons only; products by name or SKU, no barcode |
| Split payment: cash, KNET, transfer, credit, custom | Live | `pos/services/sales.py`, `pos/models.py` | Approved | KNET terminal is separate; the approval code is typed |
| Line discounts, coupons, tips | Live | `pos/services/sales.py`, `staff/services/tips.py` | Approved | |
| Returns by credit note | Live | `pos/services/sales.py` | Approved | Tied to the invoice; invoices cannot be deleted |
| Shifts, count by denomination, second person approves | Live | `pos/services/shift_report.py`, `frontend/src/pages/Cash.tsx` | Approved | |
| Safe, petty cash and bank deposits; opening cash against the last count | Live | `accounting/services/treasury.py`, `docs/accounting/TREASURY_ARCHITECTURE.md` | Approved | The slip number is typed; no bank link, no attached files, one bank account |
| Instalments | Live | `pos/services/installments.py` | Approved | |
| Receipts: print and WhatsApp | Live | `pos_tablet/lib/printer.dart`, `notifications/auto.py` | Approved | ESC/POS 58/80 mm. No tested model list |
| Selling offline | Live | `pos/services/offline.py`, `frontend/src/pages/OfflinePOS.tsx` | Approved | Enabled devices; cash and KNET only |
| Bookings and queue | Live | `booking/services/appointments.py`, `booking/services/slots.py` | Approved | Salons |
| Barcode till, held sales, exchanges, gift cards, store credit, quotations | Test | PR 13: `pos/services/`, `pos/models.py` | Available, once PR 13 is live | No physical scanner, drawer or display tested |
| Manager approval of one sale by PIN on the cashier's till | Test | `pos/services/approval.py`, `frontend/src/pages/RetailPOS.tsx` | Available, once PR 13 is live | Shops only; registered till and a manager's quick PIN; not for accounts that must use two-step sign-in |
| Online payment | Built, not live | `payments/services/` | Not offered | No live merchant account |

## KUW1 Inventory

| Feature | Status | Source | Marketing | Limits |
|---|---|---|---|---|
| Quantities and average cost per branch | Live | `inventory/services/stock.py` | Approved | No low-stock alert |
| Suppliers, receiving, bills, payments | Live | `inventory/services/purchasing.py` | Approved | |
| Supplier statement, balance confirmation, clearance, supplier numbers in new item codes | Test | `inventory/services/supplier_accounts.py`, `inventory/services/products.py` | Available, once PR 13 is live | Printed and signed on paper; not sent to the supplier |
| Product history page | Test | `inventory/services/history.py`, `frontend/src/pages/ProductView.tsx` | Available, once PR 13 is live | Reading only |
| Adjustments with reason, movement log | Live | `inventory/services/stock.py` | Approved | |
| Warehouses, transfers, stocktaking, purchase orders | Test | PR 13: `inventory/services/transfers.py`, `counts.py`, `procurement.py` | Available, once PR 13 is live | |
| Expiry batches, serial/IMEI, warranty | Test | PR 13: `inventory/services/tracked.py`, `warranty.py` | Available, once PR 13 is live | |
| Price lists, units, scale barcodes, promotions | Test | PR 13: `inventory/services/pricing.py`, `units.py`, `barcodes.py`, `loyalty/models.py` | Available, once PR 13 is live | |

## KUW1 Accounting

| Feature | Status | Source | Marketing | Limits |
|---|---|---|---|---|
| Automatic double entry from sales, returns, purchases | Live | `accounting/services/posting.py`, `ledger.py` | Approved | |
| Trial balance, income statement, balance sheet | Live | `accounting/services/finance.py` | Approved | Per branch: income statement only |
| Expenses, assets, depreciation | Live | `accounting/services/finance.py` | Approved | |
| KNET settlement | Live | `accounting/services/finance.py` | Approved | Entered by hand; no bank feed |
| Supplier balances with age, customer credit | Live | `frontend/src/pages/Payables.tsx`, `pos/services/ledger.py` | Approved | |
| Closing a month and a year | Live | `accounting/services/finance.py` | Approved | |
| XBRL draft for the Ministry of Commerce | Live | `accounting/services/xbrl.py` | Approved as a **draft** | An auditor must review it |

## KUW1 Loyalty

| Feature | Status | Source | Marketing | Limits |
|---|---|---|---|---|
| Points, tiers, expiry, welcome and birthday points | Live | `loyalty/services/engine.py`, `points.py` | Approved | |
| Rewards programs: stamp cards, join by QR, web card | Live since 26 December | `loyalty/api/rewards.py`, `frontend/src/pages/LoyaltyPublic.tsx` | Approved | Stamps are added by hand, not by the sale; joining needs the business's WhatsApp; no Apple or Google Wallet |
| Prepaid packages, coupons | Live | `loyalty/models.py` | Approved | Coupon: minimum, dates, number of uses |
| WhatsApp: booking, reminder, receipt, win-back, rebook, rating, instalments | Live | `notifications/auto.py` | Approved | Marketing messages only to those who agreed. Needs the company's own number |
| Gift cards, store credit | Test | PR 13: `pos/services/gift_cards.py`, `store_credit.py` | Available, once PR 13 is live | |

## KUW1 Analytics

| Feature | Status | Source | Marketing | Limits |
|---|---|---|---|---|
| Sales, best sellers, staff, methods, peak hours, CSV | Live | `pos/services/reports.py`, `frontend/src/pages/Reports.tsx` | Approved | Up to one year; no comparison with a previous period |
| Branch comparison | Live | `pos/services/reports.py` | Approved | In the overview: today and this month |
| Margin, slow and dead stock | Test | PR 13: `reporting/` | Available, once PR 13 is live | |

## KUW1 Business (owner)

| Feature | Status | Source | Marketing | Limits |
|---|---|---|---|---|
| Company overview on a phone browser | Live | `frontend/src/pages/Org.tsx` | Approved | A web page, not a store app |
| Roles, permissions per branch, approvals | Live | `tenancy/`, `frontend/src/pages/Users.tsx` | Approved | |
| Management app | Test | PR 13 | Coming soon | No push notifications; no real device tried |

## KUW1 Stock (warehouse handheld)

| Feature | Status | Source | Marketing | Limits |
|---|---|---|---|---|
| Scanning, receiving, counting, transfers | Test | PR 13: `pda/` | Coming soon, whole page | Never tried on a handheld |

## Industries

| Industry | Status | Marketing |
|---|---|---|
| Salons and barbershops | Live | Approved |
| Multi-branch | Live for salons | Approved |
| Retail, supermarkets, wholesale | Test (PR 13) | Available, once PR 13 is live |
| Restaurants and cafés | Not built | Not on the site, by the owner’s decision; the old address leads to `solutions` |

## Security

| Claim | Status | Source | Limits |
|---|---|---|---|
| Every request limited to its company; no links between companies' records | Live | `tenancy/scoping.py`, `core/db.py`, `backend/tests/test_tenancy_isolation.py` | PostgreSQL row-level security is planned, not in place; the page does not claim it |
| Roles and branch permissions | Live | `backend/tests/test_permissions_control.py` | |
| Second step at sign-in, trusted devices | Live | `identity/services/second_factor.py` | |
| Audit log | Live | `audit/services/log.py` | |
| Support access: read-only, one hour, written reason | Live | `platform/models.py` (`SupportAccess`) | |
| A repeated request is recorded once | Live | `core/models.py` (`IdempotencyRecord`) | |
| Backups | **Not verified** | — | The page makes no promise; customers are told to ask |
| Certificates, outside penetration test | None | — | The page says there are none |

## Social media marketing

| Feature | Status | Source | Marketing | Limits |
|---|---|---|---|---|
| Connect accounts, write posts with AI, publish and schedule | Built, not live | `social/`, `frontend/src/pages/Social.tsx` | Do not mention yet | Needs the outside service. Not tried with real accounts. Pictures only, no video. No ads, messages or reviews |

## Never say until it exists

E-commerce or online shop, delivery apps, kitchen screens, direct KNET terminal link, VAT, low-stock alerts, push notifications, annual billing for salons (shops have it: `platform`, PR 13), support hours or a response time, ISO/SOC/PCI, customer counts or reviews.
