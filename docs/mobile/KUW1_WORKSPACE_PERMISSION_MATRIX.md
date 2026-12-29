# Workspaces

The server answers `GET /workspaces` from `backend/apps/features/workspaces.py`. A role's name is never read. The list only arranges the app; every address checks permission, feature, branch and place again.

| Workspace | Offered to someone with | Screens |
|---|---|---|
| Owner | `org.manage`, `pos.invoices.view`, `report.view.cost_profit` | Day, approvals, reports, invoices, appointments, customers, staff, shifts, ratings, suppliers |
| Accounting | `accounting.view` | Day, approvals, reports, invoices, customers, staff, suppliers |
| Daily management | any of the four approval permissions | Day, approvals, appointments, customers, invoices, shifts, staff, reports, ratings |
| Stock | `inventory.view` | Stock work, own movements |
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
| Stock work and own movements | `pda` at the branch in use | `inventory.view` |

At the bottom of the app fit five; with more, the fifth is "More" with the rest.

Rules: a workspace without a screen, or with nothing the ones before it lack, is not offered. The last one used is remembered on the phone for this person and company, and opened only if the server still offers it. The list is read again when the company or branch changes and when permissions or features have changed. An app ignores a screen it does not know. With a server from before Phase 1 the app shows what it showed then.
