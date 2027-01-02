# Purchase invoice: from request to the accountant's approval, and reading it from a photo

Status: step 1 (the document, its two approvals, bills and payment, the web screens, files, the supplier's account, the closing checklist, cash on arrival and the switch) is built. Each company
switches it on for itself; it starts switched off. Steps 2 to 4 are not built.

## 1. What the owner asked for
One professional purchase file that starts with a request and goes through three approvals: the **order**, the **stock**, and the **accounting invoice**
(accountant or owner). A supplier's invoice can be photographed, or sent by an employee over WhatsApp, and appears at once as a draft of that employee's branch.

## 2. What exists and is kept
| Step | Exists | Missing |
|---|---|---|
| Request, quotations | `PurchaseRequest`, `Rfq`, approval by a second person | |
| Order | `PurchaseOrder`: draft, submitted, approved, partial, received | |
| Goods in | `procurement.receive`, `purchasing.receive_goods`: stock at once, Dr inventory / Cr goods received not invoiced (GRNI) | a count somebody else approves |
| Supplier's invoice | `purchasing.record_bill`: Dr GRNI / Cr payables, difference only with a reason | a draft, an approval of its own, the paper itself |
| Payment | `purchasing.pay_bill` | |

Whoever receives goods today can also record the invoice and pay it (`inventory.purchase`). That is right for a small shop and stays the default.

## 3. The purchase invoice
New document `PurchaseInvoice` with lines and files. It is a **draft beside the books**: payables, reports and closings read `SupplierBill` and `GoodsReceipt` only, so
nothing that is waiting can appear in them.

| State | Who | What happens in stock and books |
|---|---|---|
| Draft | whoever buys, or the photo | nothing |
| Waiting for stock | sent by the writer | nothing |
| Stock approved | `inventory.purchase` at that place: enters what was really counted, with batches and serial numbers | the existing receipt: Dr inventory / Cr GRNI. With an order, through `procurement.receive`, so the order's quantities and prices hold |
| Waiting for the accountant | automatic | nothing |
| Approved | `inventory.bill.approve` (new: owner, finance manager, accountant; given to the existing roles by a migration) | the existing `record_bill`: Dr GRNI, tax / Cr payables, for what was received |
| Sent back | either approver, with a reason | nothing; what was received stays received |
| Closed without a bill | all goods were returned before the approval | nothing more |
| Cancelled | before the stock approval only | nothing; afterwards goods leave by a supplier return |

### Invoice and goods do not agree
Quantity and price are separate questions, and only the second is a price difference.
- **Invoiced more than was received.** Received 8 of 10 at 5.000, invoice 50.000: 40.000 is recorded, and 10.000 stays as an open **claim on the supplier** beside the
  books, with its line and quantity, shown next to the supplier's balance. It ends when the goods come (a second receipt and bill under the same invoice number, for the
  remaining quantity and no more), when a credit note comes, or when it is dropped with a reason. It makes no entry and never goes through `accept_difference`.
- **Price difference** = (received - returned) x (invoice price - receipt price), **line by line**, and each line's own amount goes to that line through `spread_cost`. Only what
  belongs to the whole invoice, such as a general discount, is shared by value. Without this, +5 on one product and -5 on another would vanish.
- **One invoice holds one or more receipts, and each receipt keeps its one bill**, as the books and their checks expect today. The duplicate check is on the invoice, so the second
  bill of the same invoice passes.
- **Received more than was invoiced.** At the stock approval the server puts the extra pieces on a receipt of their own, outside the order if there is one, and linked to the invoice,
  so the invoiced ones can be approved alone. They enter at the invoice's price of the same product; a product that is not on the invoice needs a price (the last purchase price is
  suggested and marked), never a silent zero. The accountant then says what the extra is: **free** (that receipt is billed at zero, with a reason), **not invoiced yet** (it stays in
  GRNI), or **sent back** (supplier return).
- **An invoice for goods already in stock** takes an existing receipt without a bill, with no second count and no second stock entry. This is how "not invoiced yet" ends, and how
  receipts from before the switch get their invoice.
- **Free pieces** cost nothing, as the present rule says. Whether pieces of the **same** product are one deal (10 at 4, not 8 at 5 and 2 at nothing) is a question for the licensed
  accountant; it changes the profit's period on FIFO and actual cost only.
- **The parts add up to the paper.** When an invoice is billed in parts, tax, discount and amounts are worked out on running totals, as `procurement.receive` does, so the bills and
  any dropped claim equal the paper to the fils. Only the tax of the billed part is claimed. Delivery goes whole with the first approval, over what had come by then, and the second says so.
- **Broken goods that the supplier replaces:** after the return, those pieces are open again on their line, and the new ones are counted, approved and billed like any that were
  missing. Bills less credits equal the paper. Without that step the return is a credit, as always. A debit note is at the line's own price.
  If the goods had been paid for, the credit they left is used on the bill of the new ones, so the paper never shows as owed twice.
- A credit note that ends a claim makes no entry, and the same note cannot also be entered as a supplier return or a refund.
- **Delivery** on the paper is an amount of the invoice. Approval makes the goods bill and a landed cost with its own bill, and both are shown as one invoice. A discount on the total
  is shared over the lines by value. A service or expense line is refused, with a message that says where it is entered.
- **Several bills, one invoice:** all of them in one transaction, goods first and delivery after, on the value after price differences, with the same invoice date, posting date and
  due date. Paying the invoice shares the amount over its bills in a fixed order. The cash law and the drawer limit look at the **whole invoice** and all cash paid on it, never at one
  bill. Statement, ageing and print show one line per invoice. Delivery by another company stays that company's own bill.
- The sum of the lines equals the paper to the fils; a rounding difference is shown. An invoice in another currency stops for a person.

### Who
- The writer and the person who counted do not approve the invoice, unless the server finds nobody else who could (`duties.second_person`). Such an approval is marked on
  the document, in the timeline and in the audit log, and listed for the owner.
- `inventory.bill.approve` approves an invoice that agrees. Whoever approves always sees the differences, per line. **Accepting** one still needs `accounting.journal.post` and a
  reason, and so do calling goods free and dropping a claim; without it they send it back or pass it on.
- After the stock approval the counted quantities never change; only a supplier return changes them. Price, number, dates and tax may, when the invoice is sent back.
- An approval is of one version: any such change takes the accounting approval away. Every step that posts takes a row lock and an
  `Idempotency-Key`.
- The person who counts does not see the invoiced quantity.

### Switch
`BuyingSettings.invoice_approval`, **off for every company** until its owner turns it on, so the present one-step purchase stays. With it on, the old doors obey it too:
the bill on a receipt, the bill inside an order's receipt, the one-step purchase, landed costs and the handheld. The rule is in the service, in one place, not in the screens. It cannot be turned off while documents are waiting. A branch without the purchasing screens (`purchase_orders` off) has nowhere to write an invoice, so its bills
stay as they were. Known limit: while it is on, a freight or customs bill from somebody else than the supplier cannot be recorded; only the delivery on the invoice itself.

### Cash from the drawer
The money has left, so it is recorded at once, but it is no way around the approval:
- cash from an open drawer only, goods received at that moment, full price known, picture of the paper attached, duplicate check applied; a transfer waits for approval;
- up to a limit the owner sets, per supplier and day so that it is not split. The switch cannot be turned on without a limit. Above it: refused until approved. The cash-law
  check stays;
- it waits in the accountant's list with its age and ends as accepted, or as a problem with a reason. Neither changes an entry: a problem is corrected by a supplier return
  and a refund. Unchecked ones are a warning in the month's closing;
- never more than the bill of what came: 50.000 handed over for 8 pieces at 5.000 is refused, or the supplier gives 10.000 back on the spot;
- the whole first delivery or nothing: a part payment would put a debt in the books that nobody approved. No price difference, nothing extra; the rest of an invoice goes the ordinary way;
- never one person from the first line to the drawer, as long as somebody else there could do a part of it; a shop of one person may, and the invoice is marked;
- never more than the open drawer holds by the books;
- a problem noted at the check stays on the list and in the closing checklist (a reason is needed) until somebody who may approve writes what was done about it, and until then no cash goes to that supplier before an approval;
- the limit counts a supplier's cash in the whole company, and is read with the supplier locked. It does not see one real supplier written under two names;
- so there is also one total for all suppliers in a day, for each branch, read with the branch locked, and the first invoice of a supplier is never paid before the accounts approved one
  or found its cash right. Suppliers from before the switch also wait once. Decided by the owner on 2 January 2027;
- cash paid for goods that have not come needs a supplier-advance account, which does not exist: refused in step 1.

### Dates and endings
- The invoice's date is kept for the due date, the ageing and the supplier's statement. The **posting date** is the later of the invoice's date and that receipt's date, moved to
  the first open period when that one is closed; it is shown before approving, and the accountant may choose another open date. So no debt is in the books before its goods. An invoice dated in the future waits for its date.
- **An approval that changes what stock is worth** (a price difference, delivery, free goods) is dated today and no other day: it is shared over what is left and what was sold by
  now, so an earlier month would get a cost of sales for pieces it did not sell.
- A difference that comes only from rounding the parts of one line is posted, and needs no reason and no extra right. It is known by its cause: the goods were received at the
  line's own price and the line has not changed since. There is no tolerance.
- **Tax while the company is not registered** is refused when the invoice is sent, before its goods are counted: it cannot be claimed back, so it belongs in the item prices.
- **Closing checklist**: invoices waiting for stock (the goods may be in the shop and in no books) and goods whose invoice waits for the accountant need a written reason; goods
  received and not invoiced are shown only. Each with its amount and oldest date.
- **Price that enters stock:** with an order, the order's. Without one it is the draft's, possibly read from a photo: a price far from the last purchase price is marked and has to be
  confirmed before the stock approval, because it reaches stock value and cost of sales before the accountant sees it.
- A supplier return between the two approvals changes what is expected: it is compared again at approval. All of it returned: the document ends as "closed without a bill".
  If delivery is on the paper, the person says whether the supplier still charges it; if so it is a cost of the period, not stock, and until step 1 can post that the document stays
  open with a message.
- **Same invoice twice:** supplier and number, after cleaning spaces, leading zeros and Arabic digits, against this document and `SupplierBill`. Cancelled drafts do not count. The remaining quantity of the same invoice is
  allowed. The same number in another year passes with the accountant's reason. The same file is found by a hash unique inside the company; nothing is said about others.
- **Payment** only after the accountant's approval.
- **Timeline and print:** every step with its person and time; an A4 order and invoice with the company's name, tax number and logo, in Arabic or English.

## 4. Files and reading a photo
**Files.** JPG, PNG, WebP or PDF, checked by content (`core/files.py`), up to 10 files of 10 MB, with a limit on pixels; the pages of a PDF are limited when it is read. Location and other
picture metadata are removed; a PDF is kept as it came. Whoever is still to count does not see the files, because they say how much was invoiced. A random
stored name under the company's folder; served by a view that checks permission **and branch** every time, as a download. PDFs are not rendered in the web process. A file is kept as
long as its invoice; a draft cancelled without one loses its file after 90 days; erasing training data erases them. New tables are listed in `tenancy/services/training.py`.

**Reading** is off for every company until it turns it on, after a clear text that the picture is sent to Anthropic's API. The public privacy page changes before the first company
uses it. Without it the draft is typed by hand.
1. The request only stores the file; the outbox does the reading. Claude fills fixed fields: supplier, number, date, currency, lines (text, code, quantity, unit, price, discount),
   tax, total. What it cannot read stays empty. Lengths and the number of lines are capped.
2. The server suggests matches: supplier by earlier invoices, name or phone; product by barcode, the supplier's code (`SupplierItem.code`), then name. Every one is a suggestion until
   somebody who may buy accepts it, and only then is it remembered.
3. Amounts are `Decimal` and checked here. What does not add up or was not matched is marked, and settled before the draft is sent on.
4. Reading creates no product or supplier, changes no supplier's phone or bank details, moves no stock and posts nothing.

Text in a picture can still try to change values, although the reader has no tools: that is why every value waits for a person. The texts are untrusted on the screen, in print, in
WhatsApp and in exports. The daily allowance is taken before the call, per company and per person, under a ceiling for the whole platform. The key stays on the server; no picture or
answer is logged. If reading is off or fails, the file is attached to an empty draft.

## 5. WhatsApp
The parsing of incoming messages in `platform/services/site_chat.py` is reused, with an authenticated webhook.
- **Number (owner's decision):** one KUW1 number for purchases, **apart from the one that sends sign-in codes**, so that a block never stops anybody from signing in. Each company's own
  number would pass us all its customers' chats.
- **Linking:** the signed-in employee gets a code (random, 8 characters or more, kept hashed, one use, 10 minutes) and sends it **from the phone** to our number. Attempts are limited by
  number and overall. The link belongs to the membership, is seen and removed by the person and the owner, is audited, and ends when they leave the company or change the number.
- **Each message:** the sender from the gateway's own field; its id unique in the database; then the link and the right (`inventory.order` or `inventory.purchase`) are checked, and only
  then is the file fetched, from the configured gateway only, with the size limit while reading. Groups are ignored. An unlinked number gets one neutral answer, limited, or none.
- **Branch:** one branch, the draft goes there. Several: the reply asks which. The question expires, and the answer is checked against the branches the person has at that moment.
- **Reply:** supplier, number, total and how many lines need attention, or that the picture could not be read.

## 6. Steps, each its own pull request
1. a. The document, both approvals, bills, payment, comparison, permission (`services/invoices.py`, `tests/test_purchase_invoice.py`).
   b. Web screens (`frontend/src/purchasing/Invoices.tsx`).
   c. Files (`services/papers.py`), closing checklist, one line per invoice in the supplier's statement and ageing, claims beside the balance.
   d. Cash from the drawer with its limit, the old doors, and the switch itself.
2. Reading a photo, from the web and the handheld.
3. WhatsApp.
4. Print, and the approvals on the handheld.

## 7. Open questions
- Decided by the owner on 2 January 2027: one WhatsApp number of KUW1 for purchase invoices, separate from the number that sends sign-in codes.
- Decided by the owner on 2 January 2027: each company sets its own cash limit, and the approvals cannot be switched on without one; a price difference is accepted only by
  somebody who may post entries (the accountant, the finance manager and the company's owner, as their roles are now), with no tolerance.
- Licensed accountant: money paid before the goods come (supplier advances), a supplier paid for more than came, free pieces of the same product, goods that are ours while still on the road, the period in which input tax is claimed, and whether a cost found after the month ended is accrued back into it. None is in step 1.

## 8. Tests
8 of 10 received, then the other 2, and the 2 claimed; 10 received and 8 invoiced, in the three ways; price and quantity different together; tax; delivery; GRNI at zero for finished invoices; an invoice dated before its goods, across a month end, with that month open and closed; delivery with everything returned; free pieces on the three costing methods, partly sold before; an invoice of two receipts and delivery paid in cash at the cash-law limit, and in parts; a second bill that fails leaves nothing; "not invoiced yet" closed by a later invoice without touching quantities; +5 on one product and -5 on another; part already sold; a return between the approvals; an invoice from a closed month; cash at, above and split
below the limit; every old door with the switch on; two approvals at once; `check_books` after each, on average cost, FIFO and actual cost. Another company's and another branch's file,
draft and link; a picture with instructions in it; a message repeated and two at once; a used, expired and guessed code; a member removed after linking.
