# What a business can use

A screen opens when **all** of these hold: the feature exists and is switched on for the platform, the plan or a grant gives it, the company has not switched it off, it applies to the branch, and the person has the permission. This existed before (`apps/features`: `resolve`, `require`, `Feature.is_active`) and is reused; there is no second registry. What a person sees in the app follows from it through [workspaces](KUW1_WORKSPACE_PERMISSION_MATRIX.md).

| Capability in the specification | Here |
|---|---|
| Product, barcode, unit, variant, stock, purchase, transfer and count features | Features in `catalogue.py`, group by group |
| Appointments, services, loyalty, gift cards, commissions | Part of every salon, or features where the shops use them |
| The kind of business | `activity` of the company; it chooses names and first settings, never access |
| Switching a faulty feature off without an app update | `Feature.is_active` for all companies, a grant for one. The screen leaves the list the next time the app asks |

Restaurants, pharmacies and wholesale have no rules of their own in the server beyond what shops use. They are not offered as modes.

## Insights
One module, `apps/reporting/insights.py`: a finding is a function with its permissions, its feature and its kind, and adding one touches nothing else. Plain arithmetic on the company's own records; no model, nothing sent outside, and nothing is ordered, posted or changed by a finding.

| Kind | Means | Findings |
|---|---|---|
| Recorded | Counted from entries as they were made | Purchase prices that went up, repeated drawer shortages, products that keep going missing |
| Calculated | Worked out from them, with a limit someone chose | Slow stock, sales trend, branches, products, margins, people at the till, unusual discounts and returns, bought together |
| Expected | A guess about later, and says so | Goods that may expire, coming season |
| Suggestion | Something to do, by a person | What to order. It becomes a purchase request that someone else approves |

Findings about people compare a rate with others' or with their own past, need at least 20 invoices, and say that shifts and place matter. Alerts carry a count and the branch, never a name or an amount.
