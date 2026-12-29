# Workspaces

The server answers `GET /workspaces` from `backend/apps/features/workspaces.py`. A role's name is never read. The list only arranges the app; every address checks permission, feature, branch and place again.

| Workspace | Offered to someone with | Screens |
|---|---|---|
| Owner | `org.manage`, `pos.invoices.view`, `report.view.cost_profit` | Day, approvals, insights, reports, invoices, appointments, customers, staff, shifts, ratings, cash and safe, expenses, suppliers, purchase orders, settlements, statements |
| Accounting | `accounting.view` | Day, approvals, expenses, cash and safe, statements, settlements, suppliers, purchase orders, reports, insights, invoices, customers, staff |
| Daily management | any of the four approval permissions | Day, approvals, appointments, customers, invoices, shifts, insights, staff, reports, ratings, cash and safe, purchase orders |
| Stock | `inventory.view` | Stock work, own movements, insights |
| Reception | — | Appointments, customers, invoices, shifts, day |
| My work | a person of the staff tied to this login | Own page |

| Screen | Feature | Permission |
|---|---|---|
| Day | `management_app` | `pos.invoices.view` |
| Shifts | `management_app` | that, and `cash.session.open` or `cash.variance.approve` |
| Approvals | `management_app` | any of the four approval permissions |
| Suppliers | `management_app`, `purchasing` | `pos.invoices.view`, `report.view.cost_profit` |
| Reports | `management_app` | `pos.invoices.view`; each report asks for its own |
| Invoices | `management_app` | `pos.invoices.view` |
| Appointments | `management_app`, and `appointments` at the branch in use | `booking.view`; changes need `booking.manage` |
| Customers | `management_app` | `customers.view`; changes `customers.manage`, debts `customers.credit` |
| Staff | `management_app` | `staff.view` or `commission.view.all`; time off `staff.manage`, the login `users.manage` |
| Ratings | `management_app` | `customers.view` |
| Own page | `management_app` | none: the server finds the person from the login. The own commission needs `commission.view.own`, which no role of an employee has until the owner gives it |
| Cash and safe | `management_app` | `cash.variance.approve`, `accounting.view` or `accounting.journal.post`; moving asks the same or `cash.session.open`, approving `cash.variance.approve` |
| Expenses | `management_app` | `accounting.view`; recording `accounting.journal.post`, taking back `accounting.journal.reverse` |
| Settlements | `management_app` | `accounting.view` and every branch; recording and taking back as for expenses |
| Statements | `management_app`; cash flow and one account need `retail_accounting` | `accounting.view`; the balance sheet needs every branch |
| Purchase orders | `management_app`, `purchase_orders` | `inventory.order`, `inventory.order.approve` or `report.view.cost_profit`; the supplier's invoice and paying need `inventory.purchase` |
| Insights | `management_app`, `insights` | any permission one of the findings asks for; each finding asks for its own, and cost and margin for `report.view.cost_profit` |
| Stock work and own movements | `pda` at the branch in use | `inventory.view` |

At the bottom of the app fit five; with more, the fifth is "More" with the rest.

Rules: a workspace without a screen, or with nothing the ones before it lack, is not offered. The last one used is remembered on the phone for this person and company, and opened only if the server still offers it. The list is read again when the company or branch changes and when permissions or features have changed. An app ignores a screen it does not know. With a server from before Phase 1 the app shows what it showed then.
