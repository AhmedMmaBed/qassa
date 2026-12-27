# Business requirements

The owner's specification asks for one platform that serves salons and 34 kinds of shops without a second product.

## Rules that decide the design
1. Existing salons see no change. Every retail feature is off until a plan or an agreement brings it.
2. A company has one main activity; a branch may have another (a salon with a shop beside it).
3. The server decides. Hiding a button is never the protection.
4. Reuse, then extend, then build new.
5. Posted invoices and journal entries are never edited. Corrections are new documents.
6. Regulated activities (pharmacy) stay closed until a person has checked the licence and approved the feature.

## Who uses it
| Person | Needs |
|---|---|
| Platform team | choose which industries, activities and features exist; build plans; give trials and add-ons; see usage |
| Company owner | switch paid features on or off, per company or per branch; see limits and usage |
| Cashier | scan, sell, return, exchange and hold with the keyboard or by touch |
| Store keeper | receive, count, transfer, label, from the web or a handheld |
| Buyer | request, compare, order, receive in parts, match invoices |
| Accountant | every movement posted by the engine, open for review |

## What decides whether a feature works
All of these must hold: the feature is live on the platform; the plan includes it, or a running add-on, trial or enterprise
agreement does; the platform has not blocked it; if regulated, it is approved; the company has not switched it off; the branch
has not switched it off; and everything it depends on also works.

## Decisions that belong to the owner
- Prices of retail plans and add-ons, and which features each plan contains.
- Accounting policies marked "proposal" in `ACCOUNTING_RULES.md`, after an accountant's review.
- Any deployment.
