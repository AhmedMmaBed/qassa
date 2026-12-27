# Closing a month or a year

Code: `services/closing.py` (checklist), `ledger.close_period`, `finance.close_year`. Permission: `accounting.period.close`, for members of
every branch.

| Finding | Effect |
|---|---|
| Draft entries, unbalanced entries, entries dated outside their month | Blocks |
| A document without its entry (invoice, payment, receipt, expense…) | Blocks |
| A cash drawer still open, or its closing or opening difference not yet approved | Blocks |
| A request to move cash still waiting for approval | Blocks |
| A sale made offline that could not be posted | Blocks |
| Cash of an offline sale that arrived after its drawer was counted, awaiting approval | Blocks |
| An account that differs from its documents | Needs a written reason; the exact difference is shown, however small |
| Depreciation missing for this month or an earlier one | Needs a reason |
| Offline sales or online payments waiting for review | Needs a reason |
| The month has not ended | Needs a reason |
| KNET or gateway money not settled, cash on its way to the bank, accrued expenses unpaid, earlier months open | Shown only |

- The reason goes to the audit log and to the closing report: a frozen copy of the trial balance and the findings, which the database
  refuses to change (Statements → Frozen versions).
- Findings that block cannot be accepted by anyone.
- Account differences are today's, not those of the closing date.
- **Year:** refused until its last day has passed. Every open month is closed with it, under the same checks. Reopening needs a reason and
  reverses the closing entry; earlier frozen reports are kept.
- **Next year:** opened by a daily task 31 days ahead, and by the first posting if the task did not run. It closes nothing. The database
  refuses overlapping years and months.

Not built: quarterly closing, a soft-closed state, approval by a second person, and bank reconciliation checks (there is no bank
reconciliation yet).
