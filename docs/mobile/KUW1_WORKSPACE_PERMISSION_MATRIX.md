# Workspaces

The server answers `GET /workspaces` from `backend/apps/features/workspaces.py`. A role's name is never read. The list only arranges the app; every address checks permission, feature, branch and place again.

| Workspace | Offered to someone with | Screens |
|---|---|---|
| Owner | `org.manage`, `pos.invoices.view`, `report.view.cost_profit` | Day, approvals, shifts, suppliers |
| Accounting | `accounting.view` | Day, approvals, suppliers |
| Daily management | — | Day, approvals, shifts |
| Stock | `inventory.view` | Stock work, own movements |
| Reception, Employee | — | Phase 2, with their first screen |

| Screen | Feature | Permission |
|---|---|---|
| Day | `management_app` | `pos.invoices.view` |
| Shifts | `management_app` | that, and `cash.session.open` or `cash.variance.approve` |
| Approvals | `management_app` | any of the four approval permissions |
| Suppliers | `management_app`, `purchasing` | `pos.invoices.view`, `report.view.cost_profit` |
| Stock work and own movements | `pda` at the branch in use | `inventory.view` |

Rules: a workspace without a screen, or with nothing the ones before it lack, is not offered. The last one used is remembered on the phone for this person and company, and opened only if the server still offers it. The list is read again when the company or branch changes and when permissions or features have changed. An app ignores a screen it does not know. With a server from before Phase 1 the app shows what it showed then.
