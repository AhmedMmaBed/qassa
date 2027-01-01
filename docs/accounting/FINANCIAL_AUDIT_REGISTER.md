# Financial audit register

Base: `main` @ `c2a8a7b` (PR #14 merged). Branch: `fix/accounting-financial-integrity`. Date: 2026-12-23.
Run on local databases with synthetic data only. This review does not replace approval by an accountant licensed in Kuwait.

**Update, second stage** (`fix/accounting-periods-and-corrections`): the rest of the brief arrived. O-02, O-03 and O-08 are corrected and
63 of the 77 scenarios passed. With O-13 (`fix/inventory-value-rounding`) 68 pass. Section 3 marks them. The state of every decision is in `ACCOUNTING_DECISIONS.md`.

## 1. Independent check of the December review

| Claim | Checked by | Result |
|---|---|---|
| 45 of 77 scenarios pass before the fixes | re-run on a clean checkout of `a821208` | 45, same scenario codes |
| 60 of 77 pass after | re-run on `c2a8a7b`, and again on this branch | 60, same 17 open |
| Each regression test fails without its fix | `test_accounting_review_fixes.py` on `a821208` | 16 of 16 fail |
| 315 tests pass | full suite, with this branch's 8 new tests | 323 pass |

### The 12 corrected defects

The brief lists 14 items. They are the review's 12: "duplicate expense" is the same defect as the drawer balance (D3), and "returned
cost" and "commission reversal dates" are the two halves of D6. All are verified: failing test before, passing after.

| # | Defect | Severity | Test (`test_accounting_review_fixes.py`) |
|---|---|---|---|
| D1 | Fiscal year never opened: all posting stops on 1 January | Critical | `test_books_go_on_in_the_new_year…`, `test_only_years_that_have_started…` |
| D2 | One package session used twice on one invoice | High | `test_a_package_cannot_be_used_twice_on_one_invoice` |
| D3 | Cash expense missing from expected drawer cash, so counted again as a shortage | High | `test_cash_expense_lowers_the_expected_cash` |
| D4 | Reversed accrued expense could be paid | High | `test_a_reversed_accrued_expense_cannot_be_paid…` |
| D5 | First month of depreciation missing | Medium | `test_depreciation_starts_in_the_month_of_purchase…` |
| D6 | Returned cost and commission reversals reported in the wrong period | Medium | `test_a_return_changes_the_profit_of_its_own_month` |
| D7 | Later collections reported on the invoice date | Medium | `test_a_later_collection_is_reported_on_the_day…` |
| D8 | Supplier price difference split wrongly for one product on two lines | Medium | `test_bill_difference_with_the_same_product_on_two_lines` |
| D9 | Supplier payment after midnight dated the day before | Medium | `test_supplier_payment_after_midnight…` |
| D10 | Reopened year still shown as closed | Medium | `test_a_reopened_year_is_not_shown_as_closed` |
| D11 | Free supplier goods refused | Low | `test_free_goods_can_be_received_and_billed_later` |
| D12 | Finished package left a rounding balance | Low | `test_a_finished_package_leaves_no_liability` (4 cases) |

## 2. New findings corrected on this branch

Tests are in `backend/tests/test_financial_integrity.py`.

| # | Severity | Finding and scenario | Impact | Correction | Acceptance test |
|---|---|---|---|---|---|
| F-01 | High | **Decision 01.** `pos/services/reports.py::_profit` took sales as revenue, so a package was profit on the day it was sold. It also left out depreciation, payment fees, drawer differences and other income | Scenario W4: screen +2125.769, income statement −886.061 | `finance.profit_summary` reads the same entries as the income statement. Collections, refunds, package and deposit balances are shown separately | `test_a_package_is_earned…`, `test_profit_equals_the_income_statement…`, `test_refund_of_an_unused_package…` |
| F-02 | High | `accounting_posted_immutable()` checked only the entry a line moves *to*. `UPDATE accounting_journalline SET entry_id = <draft>` took a line out of a posted entry | Posted entry left with credit 10.000 and no debit. Needs direct database access; no screen or API does it | Trigger checks both entries (`accounting/0010`) | `test_a_posted_line_cannot_be_moved…` |
| F-03 | High | Accounting API: a member of one branch saw the entries of all branches, could reverse them, pay their expenses, and use company-wide actions (`accounting/api/views.py`, `finance_views.py`) | Data exposure and unauthorised entries inside one company. Other companies were never reachable | Entries, expenses and assets limited to the member's branches; company-wide actions need all branches | `test_accounting_of_other_branches…` |
| F-04 | Medium | No database protection on recorded expenses, assets, sold packages, tip payouts and closed drawers | An amount could be changed after its entry was posted | Triggers freeze the amounts and forbid deletion; package sessions only go down | `test_recorded_amounts_cannot_change` |
| F-05 | Medium | Period and company of an entry were checked in Python only | A direct write could post into a closed period | `je_post_guard` trigger | `test_nothing_is_posted_into_a_closed…` |
| F-06 | Medium | No way to prove that the ledger agrees with the documents | Differences found only by chance | `manage.py check_books` (read-only) | `test_check_books_finds…` |
| F-07 | Low | Entries did not record the accounting policy in force | Not traceable after a policy change | `JournalEntry.policy_version` (blank on older entries) | `test_a_posted_line_cannot_be_moved…` |
| F-08 | Low | Package sessions counted as discounts in the sales and shift reports | 20.000 of "discounts" after two prepaid sessions | Prepaid sessions left out | `test_a_package_is_earned…` |

`accounting/0010` adds one column and triggers. It was applied, reversed and applied again on four synthetic databases holding 10,287
entries: every entry and line stayed identical.

## 3. Open findings

Rows marked ✅ are corrected; the others are not changed. "Policy" needs the owner, and the accountant where marked (A).

| # | Severity | Finding (scenario) | Impact | Proposed correction | Acceptance test |
|---|---|---|---|---|---|
| O-01 | High | Online refund: a 5xx answer without a body is recorded as failed (`payments/services/klickpay.py::refund`), so it can be sent again. A timeout leaves it "requested" with no reference to match the webhook. Found by reading, not run | A customer could be refunded twice. No production gateway URL is set yet | Treat an unknown answer as unknown and ask the gateway before retrying. Needs KlickPay's status call. **Before going live with online refunds** | 502 after a refund was taken → no second refund |
| O-02 | High | ✅ Corrected. A fiscal year could be closed before it ends (G08) | Every sale was refused afterwards | `finance.close_year` refuses until the last day has passed | `test_a_year_cannot_be_closed_before…` |
| O-03 | High | ✅ Corrected. An invoice's automatic entry could be reversed from the journal screen (E10) | Receivables and sales disagreed with the invoice | `posting.reverse_entry` refuses every entry made by a document. Expenses, assets and settlements have their own cancellation | `test_entries_made_by_documents…`, `test_cancel…` |
| O-04 | High | ✅ Corrected. Drawer cash cannot be recorded as banked (P08) | False shortage of the amount banked | `services/treasury.py` (`TREASURY_ARCHITECTURE.md`) | `test_drawer_cash_banked_during_the_shift…` |
| O-05 | Medium | ✅ Corrected for new sales. Offline cash sale arriving after its drawer closed with an approved overage (P06) | Cash counted twice | `services/late_cash.py` (`OFFLINE_RECONCILIATION.md`) | `tests/test_late_cash.py` |
| O-06 | Medium | Asset bought on credit cannot be paid and is not in the payables report (E05) | Debt stays open for ever | Policy: supplier bill for assets | Payable goes to zero on payment |
| O-07 | Medium | ✅ Corrected for new shifts. Opening float has no entry, and a lower float needs no explanation (P03, P04) | Cash account differs from the drawer by the float | The opening is compared with the last count; a difference is a recorded move or waits for a manager. Floats from before stay visible in `check_books` | `test_the_opening_cash…`, `test_a_lower_opening…` |
| O-08 | Medium | ✅ Corrected. Month closed without depreciation and without a warning (G03) | Profit overstated by the month's depreciation | Closing checklist; a written reason is needed (`FINANCIAL_CLOSING.md`) | `test_missing_depreciation_needs_a_reason…` |
| O-09 | Medium | A package visit cannot be returned (R08); used packages cannot be cancelled or partly refunded | Handled outside the system | Policy (A): decision 01 asks for it, its rules were cut off | Pending the rules |
| O-10 | Medium | Expired packages stay a liability. This is the decided treatment until the accountant approves another | Shown on its own line in the deferred revenue report | Accountant (A) | `test_deferred_revenue_moves…` |
| O-11 | Medium | A package holds one service only (`PackagePlan.service`), so mixed packages are not possible | Missing feature, no wrong figure | Needs the allocation rule | Pending the rules |
| O-12 | Medium | Two legal entities in one company: invoice numbers collide (B03), packages and commissions cross entities (B04, B05) | Second entity cannot sell. Not reachable from the screens today | Fix before offering several entities | B03–B05 pass |
| O-14 | Medium | No way to correct a wrong supplier payment, tip payout or approved drawer difference. Reversing their entries from the journal screen used to be possible and left the document wrong; it is now refused. ✅ Commission payouts: cancelled in full with a reason, and a commission paid before its sale was returned can be repaid, settled with the salary or waived (`tests/test_commission_corrections.py`) | Supplier payments and tips: no way in the program, since their accounts refuse manual entries | A reversal on each document, with the treasury work | Balance and ledger both return |
| O-15 | Medium | ✅ Corrected. `PATCH /org/branches/<id>` accepted another legal entity for a branch with stock and entries (API only; the screens never offered it) | Stock and bills counted in one entity, their entries in the other: both books wrong | Refused by the database once the branch has an entry, a stock movement, an invoice or a shift | `tests/test_branch_company.py` |
| O-13 | Low | ✅ Corrected for new movements. Average cost rounding left fils in the stock account (C08, W1–W4) | 0.001–0.009 in these cases | Each level keeps its value; the last piece takes what is left (`INVENTORY_COSTING.md`). Old differences stay visible until the owner approves a correction | `tests/test_stock_value.py` |

## 4. How to check a company's books

`python manage.py check_books [--tenant ID]` compares every document with its entry and every control account with its documents, in a
read-only transaction. It ends with exit code 1 if anything differs. On the synthetic scenario data it reported only the open findings
O-03, O-12 and O-13 (as they were then), and no document without an entry. **It has not been run on real companies**; that is the owner's decision.

Since the second stage it also checks booking deposits. With the treasury it also checks the drawers and cash in transit;
a company that opened shifts with a float before then shows that float as a difference. It does not check the bank.

## 5. Notes for Qassa Retail

- `feature/multi-industry-retail` was not changed. When it takes this branch, new tables that hold amounts should be added to the
  frozen columns in a new migration, and new documents to `services/integrity.py`.
- The reports screen's sales follow the salon's business day (until 04:00). Its profit follows calendar dates, like the income
  statement. Between midnight and 04:00 the two can fall on different days.

## 6. Not tested

Real KNET and KlickPay, real company data, the Android till's screens, and the size of the reports query on a large company. On this
branch only the reports screen was opened, in Arabic.
