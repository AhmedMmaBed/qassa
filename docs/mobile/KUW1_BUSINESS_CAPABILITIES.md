# What a business can use

A screen opens when **all** of these hold: the feature exists and is switched on for the platform, the plan or a grant gives it, the company has not switched it off, it applies to the branch, and the person has the permission. This existed before (`apps/features`: `resolve`, `require`, `Feature.is_active`) and is reused; there is no second registry. What a person sees in the app follows from it through [workspaces](KUW1_WORKSPACE_PERMISSION_MATRIX.md).

| Capability in the specification | Here |
|---|---|
| Product, barcode, unit, variant, stock, purchase, transfer and count features | Features in `catalogue.py`, group by group |
| Appointments, services, loyalty, gift cards, commissions | Part of every salon, or features where the shops use them |
| The kind of business | `activity` of the company; it chooses names and first settings, never access |
| Switching a faulty feature off without an app update | `Feature.is_active` for all companies, a grant for one. The screen leaves the list the next time the app asks |

Restaurants, pharmacies and wholesale have no rules of their own in the server beyond what shops use. They are not offered as modes.
