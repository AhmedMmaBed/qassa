# The company's accounting policies

Feature `accounting_policies`, in no plan and off until the platform grants it. Screen: Accounting > Accounting policies.
Texts of the sheet: `backend/apps/finance/policy_text.py`. Rules: `backend/apps/finance/services/policies.py`.

## Rule of the sheet
A line is a **choice** only if choosing it changes something. Everything else is a **fact**: shown, commented on when approving, not selectable.

## Choices
| Key | Values (first = without a choice) | Reaches |
|---|---|---|
| `inventory_losses` | `count_only`, `all` | Presentation only. A statement follows the choice in force on its last day, also for the period beside it: income statement, profit reports, dashboards, ministry form. Losses are damaged, expired and written-down goods and goods lost in transit, each on its own account or not. Warranty costs with an account of their own are not among them |
| `kept_deposit` | `other_income`, `service_revenue` | The entry of a deposit kept from that day on |

- A choice starts today or later, never in a closed month. One that has not begun can be withdrawn; one that has is followed by another. Rows are never edited or deleted (database triggers).
- What undoes an entry uses the accounts of that entry, not today's choice.
- Before a first choice the ministry form keeps its old mapping: `INVENTORY_LOSSES` in cost of sales, `EXPIRY_LOSSES` and `COUNT_DIFFERENCES` for the accountant to map. After it, the form follows the choice; an account mapped by hand keeps that mapping.
- The form shows a check, "cost of sales as the company chose", that fails and names the accounts when a mapping made by hand disagrees with the choice.
- Turning the feature off hides the screen, the approval line and the notices. Choices already made stay in force, and the income statement and the ministry form go on naming them.

## How goods are costed
Shown as a card of its own only where the feature `fifo_costing` is on. It is in no plan: the platform grants it to a company (`FIFO_COSTING_DESIGN.md`).
- Average or FIFO, for one legal entity. No first day: it is chosen before the first stock movement and then locked. The database refuses a later change, also when goods arrive at the same moment.
- Needs `org.manage` over all branches. Platform staff cannot choose. The name of the accountant who agreed is typed and kept in the audit log (`accounting.stock_method_chosen`).
- The sheet's line `average_cost` follows the method, so an earlier approval becomes "changed since". Statements of a FIFO company name the method (IAS 2.36).

## Approval
- Needs `accounting.policies.approve` (owner, finance manager, accountant). Choosing needs `accounting.setup`. Members limited to branches, platform staff and platform accountants can do neither.
- An approval keeps the whole sheet word for word with its SHA-256. The approver sends the digest of the sheet on the screen; if it changed meanwhile, the approval is refused.
- States: never, approved, approved with remarks, changed since approval. A choice that was on the approved sheet and has begun since is not a change.
- The line under a statement names who reviewed the sheet, as typed, and the user of the company who entered it.
- Without an approval nothing stops. The month's closing checks show it; closing the year needs a written reason.
- The sheet says that the person reviewed the policies. It says nothing about the platform's responsibility or about a licensed accountant having approved the defaults.

## Not built
Marking period-end estimates (expected credit losses, warranty, points, end of service) as done for a period; commission on collection; fees at the sale; release of expired gift cards; a rounding tolerance.
