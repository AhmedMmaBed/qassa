# Purchase invoice: from request to the accountant's approval, and reading it from a photo

Status: design. Nothing here is built yet.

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
| Approved | `inventory.bill.approve` (new: owner, finance manager, accountant) | the existing `record_bill`: Dr GRNI, tax / Cr payables |
| Sent back | either approver, with a reason | nothing; what was received stays received |
| Cancelled | before the stock approval only | nothing; afterwards goods leave by a supplier return |

- **Three-way comparison** for the accountant: ordered, received, invoiced, per line, with quantity and price differences. An invoice for more than was received
  cannot be approved for the missing goods: they are either received, or left out of the amount with a claim on the supplier.
- **Second person** as for orders (`duties.second_person`): the writer does not approve, unless nobody else in the company can.
- **Same invoice twice:** the same supplier and invoice number, or the same file, is refused with the number of the first.
- **Dates:** the invoice's own date is kept; a closed period is refused as today.
- **Payment** only after the accountant's approval.
- **Switch:** `BuyingSettings.invoice_approval`, off by default, so present companies keep their one-step purchase. With it on, goods that were paid for in cash
  from the drawer are still recorded at once, because the money has left, and appear in the accountant's list to be checked afterwards.
- **Timeline and print:** every step with its person and time; an A4 order and invoice with the company's name, tax number and logo, in Arabic or English.

## 4. Reading a photo
1. A JPG, PNG, WebP or PDF, up to 10 MB and 5 pages. Checked by content, stored privately, served only to those who may see the purchase.
2. Claude reads it into fixed fields: supplier, number, date, lines (text, code, quantity, unit, price, discount), tax, total. A field it cannot read stays empty.
3. The server matches, not the model: supplier by its name, phone or earlier invoices; product by barcode, by the supplier's code (`SupplierItem.code`), then by name as
   a suggestion only. A confirmed match is remembered for the next invoice.
4. Amounts are `Decimal` and checked here: lines against the total. What does not add up, or was not matched, is marked and has to be settled before it is sent on.
5. It is always a draft. Reading creates no product or supplier, moves no stock and posts nothing.

Text in a picture is data, never an instruction: the reader has no tools and its answer is accepted only in the fixed shape.
Limits per company and day, because each reading is paid for. When reading is off or fails, the file is still attached to an empty draft.
The picture is sent to Anthropic's API; the company is told so when it turns this on.

## 5. WhatsApp
The gateway and a webhook for incoming messages exist (`platform/services/site_chat.py`); the parsing is reused.
- **Who:** the employee links their phone once with a short code from their account. An unlinked number gets no answer about any company.
- **Right and place:** `inventory.order` or `inventory.purchase`, checked again at each message. One branch: the draft goes there. Several: the reply asks which, by number.
- **Reply:** supplier, number, total and how many lines need attention, or that the picture could not be read.
- A message delivered twice makes one draft. Groups are ignored.
- **Which number (owner's decision):** a KUW1 number for purchases serves every company and sees only what employees send it. Using each company's own number would
  make the gateway pass us all its customers' chats, only to throw them away. Recommended: the KUW1 number.

## 6. Steps, each its own pull request
1. Purchase invoice, stock and accounting approvals, files, comparison, web screens, permission and switch.
2. Reading a photo, from the web and the handheld.
3. WhatsApp.
4. Print, and the approvals on the handheld.

## 7. For the reviewers
- CFO and accounting: section 3, above all invoice for more than was received, and cash paid before approval.
- Security: files, the reader, linking a phone, who sees what.
