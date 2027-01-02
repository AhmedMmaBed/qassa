# Changelog

Release versions follow `MAJOR.MINOR.PATCH` and are tagged `vX.Y.Z` on `main`.
Builds between releases are **debug** builds: `X.(Y+1).0-dev.N+sha` (see `scripts/version.py`).

## [Unreleased]
### Added — supplier invoices that need approval (each company switches it on)
- In the purchase settings. An invoice is written, its goods are counted, and the accountant or the owner approves it before it reaches the accounts. It starts switched off, and needs its cash limits first.
- Up to a limit for one supplier and one for the whole branch in a day, goods may be paid from the open drawer when they arrive, with a picture of the invoice, except a supplier's first invoice. It is recorded at once and waits for the accountant's check; closing a month names the unchecked ones.
- While it is on, one-step purchases, bills written straight on a receipt and separate freight bills are refused. It cannot be switched off while invoices are unfinished.

### Changed — a supplier's invoice is one line, with its paper
- Pictures and PDFs can be kept with a supplier invoice.
- In the supplier's account, statement and ageing an invoice with several bills is one line, and one payment over them is one payment. Goods that were invoiced and never came, and goods returned before the invoice was recorded, are shown beside the balance; a clearance is not given while invoiced goods are missing.
- Closing a month names supplier invoices waiting for a count or for the accounts (a reason is needed) and, for information, goods received without an invoice.

### Added — the help button checks more pages
- Stock, products and purchasing: expired, nearly expired and held batches, items at their reorder level, transfers and counts not finished.
- Accounting: entries with a problem, documents without an entry, balances that differ, offline sales that are not in the books. It uses the same check as closing the month, and needs the same permissions. Anything found is checked twice before it is shown.
- Cash: shifts with a difference waiting for approval or past their closing time. Bookings: whether WhatsApp is connected. Devices, labels and invoices: whether the printer can be reached.
- It only reads. A part that does not answer is said to be unchecked, never fine. A request to support carries the result's name, not the figures.

### Added — year-end estimates (part of the accounting policies, off until granted)
- Before a year is closed, the accountant answers for four estimates: expected losses on customers' debts, warranty, unused loyalty points and end of service. The answer is the number of an entry or the reason there is none. The system works out no amount.
- Closing the year without an answer needs a written reason. A company can choose that an estimate does not apply to it.
- The accounts these entries need can be added with one button.

### Added — online payments for subscribed companies, through more than one payment company (D-028)
- The online payments page, payment links and booking deposits need the new `online_payments` feature, off until granted. Companies that had already started a payment account keep it. When it ends, links already sent and refunds still finish.
- A company picks which payment company new links are made with. KlickPay and UPayments are connected; the other seven on the Central Bank of Kuwait's register are listed as coming. Each payment stays with the account it was made with.
- A refund that got no answer stays reserved and is never sent twice. UPayments is asked about it by itself; after a day someone can record what happened, and what UPayments says decides.
- UPayments has not been tried with a real test account yet, so it works in their sandbox only until `UPAYMENTS_PRODUCTION_URL` is set.

### Added — a picture of the page with a support request
- The help button takes a picture of the open page. Names, phones, codes, photos and typed text are covered on the device before anything is sent: only the system's own words, amounts and dates stay readable. The person sees it first, can cover more, or leaves it out.
- Seen by whoever sent the request, whoever manages the company, and our support team. Every opening is in the audit log.
- Deleted 30 days after the request is closed (90 days after the last message if nobody closes it), and never in the backups. **Update the backup service before the system itself**, so that no picture enters a copy.

### Fixed — a return says what went back to stock
- In the invoice's return, on the web and on the salon tablet, the quantity back to stock follows the returned amount. Before, an empty field gave the money back and left the goods out of stock without a word.
- When the amount is not a whole number of pieces, the return waits until the quantity is typed or "Damaged or not returned" is ticked. Tablets need the next version.

### Added — a help button on every page of the dashboard and the web till
- It checks the page without changing anything (connection, sign-in, company status, version, recent errors; on the till also the shift, the register, the printer and invoices not sent yet), says what to do, sends a support request, and shows the answers.
- Every employee can open a request and sees only their own. Whoever manages the company sees all of them.
- A request carries the page, branch, version, kind of device, check result and recent error codes. It carries no customer data, passwords or tokens, and the server refuses anything else.
- Our team is told of a new request on WhatsApp, on the support numbers in the platform settings (empty: the sales number), at most 10 messages an hour for one company.
- A page that breaks shows a message with the help button instead of a blank screen.

### Added — the history of an invoice
- A "History" button on each invoice: who issued it, collected, returned, refunded or approved, when, and how much, with its payments, returns, instalments and online payments in one list.
- Shown to whoever may see the audit log and the invoice. It cannot be edited or deleted by anyone.

### Fixed — support answers on WhatsApp
- Our answer to a support request never left on WhatsApp, and nothing said so. It now goes to whoever asked, or to the owner when that person has no number.

### Added — staff paid a fixed salary, a commission, or both
- On the Staff page, each employee is paid by commission, by a fixed monthly salary, or by both. With a salary alone no commission is counted on new invoices; commission earned earlier and not paid out yet stays due.
- The salary is written down for reference and posts nothing: paying it is recorded in Expenses. Only whoever edits staff or sees the accounts can read the amount, and each change of pay is kept in the audit log.

### Changed — receipts sold without internet
- A till or tablet with many waiting receipts sends them strictly in order: what the server has not taken yet goes again before anything newer.
- The invoice search finds a receipt by the number printed while offline (OFF-…).
### Added — closing shifts (D-026), each off until turned on, for all branches or one
- A reminder at the till when a shift should be closed: when the branch closes, or every 6, 8 or 12 hours. Selling does not stop.
- Counting the drawer without seeing what it should hold. The figure shows after closing; whoever approves differences always sees it.
- An allowed drawer difference for each drawer and business day: up to it, differences are posted by themselves. A larger one waits for a manager, as before.
### Added — buying a sold piece back from the customer
- A new purchase can take in a piece with a serial number that the shop sold before: choose "Bought from a customer" on its line. It comes in at the new price, also under another product.
- The old invoice keeps its history. That piece can no longer be returned on it, nor claimed under its old warranty.
- Bought back by mistake: return the purchase to who sold it, before the piece is sold again, and the customer's old sale and warranty are valid again.
- The return screen warns when the shop has already bought a piece of the line back, so that its money is not given twice.

### Added — owners open a trial company themselves (off until switched on in the platform settings)
- `/signup`, in Arabic and English: business details, a WhatsApp code, a password. The company opens at once in training mode, on a plan the system chooses, for the trial length in the settings. Kuwaiti numbers only for now.
- The platform settings hold the switch and the most companies a day (20). While the switch is off, the site shows no button and the page offers a demo request instead.
- Each sign-up appears on the leads page. Until our team approves it there, the company has a temporary address and cannot invite staff, send messages, or take payments online. Our team, and not the owner, takes it out of training, from the companies page. Companies opened by the team go live as before.
- A company opened this way is reminded 7 days and 1 day before its trial ends, then becomes read-only until it subscribes. Nothing is deleted automatically: after 90 days the leads page asks the team to decide. Other companies' trials work as before.
- Cloudflare's check (Turnstile) stands in front of the form. On the live site sign-up stays closed until its two keys, `TURNSTILE_SITE_KEY` and `TURNSTILE_SECRET_KEY`, are set.
- A guide to the first steps while in training, a draft of the trial terms (not indexed), and a section about sign-up in the privacy policy.
- A forgotten password can be reset with the mobile number as well as the email.

### Added — groundwork for first in, first out costing (docs/accounting/FIFO_COSTING_DESIGN.md)
- Each receipt can be kept as a layer with its own cost, for purchases, sales, customer and supplier returns, transfers, late freight, write-downs, counts and moves. Nothing changes for companies on average cost.
- For such a company, opening stock can be imported with a row for each cost of a product, the oldest first; the product page lists what is left of each purchase and its cost; the stock valuation, batch and expiry reports and the settings page name the method.
- The choice between average cost and FIFO is on the accounting policies page of companies the platform grants it to. It is made once, before the first goods arrive, by whoever manages the whole company.
### Added — written-down goods whose price recovers
- On the stock screen, a write-down can be given back when the goods can be sold for more again: up to what the pieces still there lost, with a reason and its own entry. For average cost as well.
- The cost check lists goods still written down, or worth more than they were written down to, to look at before closing. It does not prevent closing.

### Added — several WhatsApp numbers for the platform
- Sign-in codes, invitations and notices leave from several numbers in turn. When one is disconnected, the next one sends. Numbers are added and linked in Platform settings, by the main account with its password.
- A number is used only with the phone it was linked to, and the team is told when one is linked.
- The site's visitors have a number of their own, apart from the one that sends sign-in codes.

### Added — answering the site's WhatsApp from the team's own phones (off until switched on)
- A visitor's message to the platform's WhatsApp number reaches the team's numbers. Replying to it in WhatsApp answers the visitor from the platform's number.
- Claude can suggest a reply with each message. It is sent only when one of the team says so. Needs `ANTHROPIC_API_KEY` on the server.
- Conversations are deleted 180 days after their last message, and with the person's request when that is deleted. The privacy policy says so.
- The platform team can delete one person's conversation when they ask.
- A message that the gateway was too slow to confirm is not sent a second time; the sender is told to check.
### Added — one page for buying, stock and product settings (shops)
- In the purchases module. Categories, brands, units, scale barcodes, warehouses and shelves moved there from the products and stock pages; customer groups stay beside the price lists.
- New choices, each starting at what the system did before: payment method shown first, supplier's invoice number required, the place new goods go to in each branch, days of the expiry alert, how a count starts, and the unit and reorder level of a new product.
- Rules are changed by the owner's side only, and every change is on record. The handheld and the reports still use 30 days for expiry.
### Added — cash to the nearest 5 fils (D-024)
- For the whole company, and off. Do not switch it on before a licensed accountant has approved it and every tablet has the next version.
- Only cash is rounded, and only the cash that finishes the invoice. The invoice, its tax, KNET and transfers stay exact. The till shows the rounding and the cash to take before paying.
- The difference is on the receipt and the shift report, and in an account of its own (5317). The drawer is counted with the money that really moved.
- An invoice paid in cash and returned in full gives back exactly the cash that was paid, also over several returns and after the switch is turned off.
- Works without internet. Older tablets keep taking the exact amount.
### Added — one-press paying (D-023)
- Two buttons under the amount due, "Exact cash" and "KNET": each pays the whole invoice and finishes it. In every till: shop and salon, web and tablet, with and without internet.
- Off until switched on in the till settings, for all branches or for one. Tablets need the next version.
- Pressing twice makes one invoice. Where the KNET approval number is required, the press asks for it first and sells nothing.
### Fixed — the salon tablet waits for the new total
- After an item was added, the invoice could be paid for a moment with the old total. It now waits for the new one.
### Changed — shops receive goods by scan and by the carton
- "New purchase" in Stock: scan or search, choose the piece or the carton, and type the carton's price. The cost of one piece is worked out, and the bill is exactly what was typed. It fits a phone screen. Salons keep their screen.
- A barcode nobody knows is asked about before a product is added. The new product keeps the barcode, so the next scan finds it.
- Scanning a carton's barcode counts as a carton in purchase orders, purchase requests, transfers and moves between places. Before, it counted as one piece.
- A packing that is switched off, or is not for buying, can no longer be ordered or received.
### Added — till management, with settings for each branch (D-022)
- A section of its own for the till: its settings, drawer, offline receipts and devices. Open drawers moved there from the sales summary.
- Every till switch can be set for all branches or for one branch. A branch keeps only what differs and can go back to following the company.
- Only someone who manages every branch changes the till switches. The server applies those of the branch the sale, shift or cart belongs to.
- The managers' cards can be listed for one branch.
### Added — requests from the site reach several WhatsApp numbers
- Platform settings take up to 10 more WhatsApp numbers. Each request from the site's form is sent to the sales number and to each of them. They are not shown on the site.
### Added — public site and blog: the till's new settings and units
- The POS page shows the manager's card, the quick cash buttons and the till settings; the inventory page shows a product's units. The features page lists them.
- Three new articles in Arabic and English: returns with a manager's card, faster cash checkout, and pricing by piece and carton. The commissions page and article say how a commission is paid now.
### Added — the chart of accounts is the company's to arrange (docs/accounting/CHART_OF_ACCOUNTS.md)
- Shown as a tree with balances. Accounts can be added under any account that is not a control account, also one in use (each bank under "Bank"), and new top-level accounts can be opened.
- Account numbers can be changed. The accounts under it are listed with their new numbers, to approve or leave as they are.
- With several banks, each payment names its bank: transfers (also between banks), expenses, assets, suppliers, settlements, commissions, tips and sales tax. One bank is marked to receive customers' transfers.
### Fixed
- A branch that has sales, stock or entries can no longer be moved to another legal entity: its records stayed in the first one's books and neither agreed any more. The database refuses it too. The screens never offered it.
- Giving a branch a code that another branch has says so, instead of an unexpected error.
- An account whose number was changed can no longer be created a second time by the starter chart.
### Fixed — for every company
- Reports with accounts opened under a cost-of-sales account: net profit by branch, cost of goods sold and the expenses report now count them in cost of sales, like the income statement. Gross profit by branch and total expenses may change for a company that added such accounts; net profit does not.
### Added — the company's accounting policies and their approval (docs/accounting/POLICIES.md; off until the platform grants it)
- One sheet shows what the company can choose and what the system does the same way for everyone. A choice has a first day and a reason, reaches new entries and statements only, and is replaced by a later one, never edited.
- Two choices: which stock losses count in cost of sales (statements, reports and the ministry form follow it), and the account of a booking deposit that is kept. Without a choice nothing changes.
- The company's accountant approves the sheet with a name, a capacity and notes. A later change of a choice or of the wording shows as "changed since approval". Statements and the closing checks say which it is; closing a year without an approval needs a written reason. The income statement and the ministry form name the choices in force, also when the feature is switched off later. Nobody of the platform can choose or approve for a company.
### Added — correcting commissions
- A commission payout recorded by mistake is cancelled in full, once and with a reason. The payout stays on record; the money returns where it came from, dated today. Cash goes into the drawer open now, and a closed shift never changes.
- When a sale is returned after its commission was paid, the employee's debt can be repaid in cash or by bank, settled with the salary, or waived with a reason. A settlement recorded by mistake is cancelled the same way, and before the payout it settled. If nothing is recorded, the next commission covers it, as before.
- New permission "Cancel a commission payout or waive its recovery": owner and operations manager only, and only the owner may do it for their own commission. The books check now covers commission payouts, cancellations and recoveries.

### Changed — the site says KUW1 only
- "Kuwait One" and "كويت ون" are gone from the public pages, the details for search engines and `llms.txt`.
### Fixed — title of the blog's first page
- It ended in "undefined" in browser tabs and search results, in both languages.
### Fixed — a new company's address works at once
- Every address right under `kuw1.com` reaches KUW1 without adding it to the server and without a redeploy. A company's own domain still needs both.

### Changed — public site: new screenshots and search details
- The shop screens on the site, in five articles and in the cash drawer films show the app's new blue look. Salon screens stay as they are.
- The privacy and account deletion pages have a description, a canonical address, sharing tags, structured data and one main heading. Their text is the same.
- Blog category pages have a full description and a short text of their own, and eleven long article titles were cut to 60 characters, so Google shows them whole. A test keeps it so.

### Added — KUW1 POS 1.11.0 (not released)
- Shops sell gift cards at the native till. The card's number is shown and printed once, after it is paid for.
- Cash moves between the drawer and the safe from the shift screen. The server decides whether a manager has to agree. A move without an answer is sent again without being made twice.
- Going on after a sale the device could not read is written down on the server.
- Signing in with an account that is not in the company at that address says so, instead of a message about permissions.

### Added — insights in the KUW1 app
- The findings a shop had on the dashboard are now a screen of the KUW1 app. Each says whether it is recorded, calculated, expected or a suggestion, and why it is shown.
- New findings: branches beside each other, products selling more or less, products sold at a loss or with a falling margin, and sales by person at the till.
- The suggested quantities can be changed and sent as a purchase request, which someone else approves.
- Up to five alerts a week for each branch, without names or amounts, only to people who may open the finding.
- Nothing is sent to an outside service, and nothing is ordered or changed by itself.

### Fixed — the customers' app of a company whose account is view-only
- It takes no new bookings, changes or registrations. Cancelling a booking, deleting the account and withdrawing consent still work.

### Added — the customers' app beyond booking (`mobile/`)
- A wallet: loyalty and stamp cards, joining a programme, points and their history, gift cards, coupons, offers, store credit and what is still owed. Gift card codes are never sent to the app.
- Past visits with what was bought, and one rating per visit when the company asks for ratings.
- Notices inside the app, and the customer's own details and consent to messages.
- Shops without bookings get an app without booking screens.
- KUW1's own app has KUW1's look in light and dark. Apps in a company's name, and the web version, keep the company's colours, name and icon.
- Six new addresses under `/api/v1/app/`; nothing in the database changes. The server is updated before the app.

### Added — the till for shops in the KUW1 POS app (`pos_tablet/` 1.10.0)
- A shop that signs in gets a native till for phones and tablets: scanning, search, variants, units, serials, discounts, customer, held carts, split payment, returns and exchanges, with the server's prices. Salons keep their till, in KUW1's look.
- It sells without internet by the web till's rules. A sale whose answer never came is settled first and is never posted twice; `POST /pos/offline/sync` accepts `attempt` for that.
- A sync screen shows what waits, what was refused and why. Nothing can be deleted there.
- The manager's card, choosing the till, built-in scanners, the camera and the cash drawer. No physical device has been tested yet.
- The session is kept in the system's encrypted storage. The package id, signing and the tablets' update channel are unchanged.

### Added — writing off debts (off until the platform grants it to a company)
- What a customer will not pay of an invoice, all or part, can be written off with a reason. It leaves what the customer owes and becomes an expense dated that day; the sale, its cost, its tax and the stock do not change.
- Money that comes in later is collected from the same invoice and taken off that expense, also after the year was closed. Goods that come back first undo the written-off part. A mistake is cancelled with a reason while nothing came back.
- The customer's statement, the till, the ages of debts and the books check know about it, and a new report lists write-offs and what came back.
- An instalment plan shows the written-off parts as written off, not as paid, and sends no reminder for them. A customer cannot delete their account while a debt of theirs is written off, as with an unpaid one.
- New permission for owners, operations managers and finance managers. Cashiers do not have it.

### Added — KUW1, the management app (`pda/`, was "KUW1 Retail")
- KUW1's look in light and dark, a new icon, and a short start that never makes anyone wait. The look is one package for the three apps (`packages/kuw1_ui`).
- Workspaces: the server says which screens a person is offered, and the app changes between them without signing out. With an older server the app shows what it showed before.
- The day also over 7 or 30 days, against the same length before it, with the time of the figures. A screen for open shifts.
- Notifications inside the app: decisions that wait, own tasks, low stock, the day's summary. Written by a task, never inside a sale. Push is built on the server and stays off until `QASSA_FCM_SERVICE_ACCOUNT` is set; the app's part of it is not built yet.
- A person sees the phones signed in to their account and can sign them out. A new password signs out the others. `QASSA_APP_MIN_VERSIONS` can stop old versions; it is empty.
- The day-to-day work: appointments and the queue (new, walk-in, move, next step), customers with their family, points and debts, invoices to read, sales and shop reports as cards or a table, staff with hours, time off and commission, and ratings. Reception and employees have a workspace of their own.
- An employee whose name is tied to a login (staff page in the app) sees their own hours and visits, and their commission when the owner gives `commission.view.own`. Nobody has it by default except the owner and the operations manager.
- Working inside one branch, a person's schedule and time off open only for that branch's staff.
- Saving someone who also works at another branch leaves that branch's hours and link as they were, unless the person saving works there too.
- Salon-branded apps, package ids and signing are unchanged. No plan or price is changed.
- Money in the app, on the dashboard's own addresses: expenses, cash and safe, KNET and other settlements, suppliers and paying their invoices, purchase orders, and the statements with the movements of an account. An entry that got no answer is sent again as it was and recorded once; nothing is kept for later without a connection. No accountant has compared the figures yet.

### Added — Meta Pixel on the public site
- The pages and blog of kuw1.com load the owner's Meta Pixel. The dashboard, booking, payment and app pages do not. The privacy page says so.
### Changed — inviting someone who already has an account
- They join after accepting from the link themselves, with a new password, instead of being added at once. The Users page shows who has not accepted yet, and can send the link again or stop it. The same holds for the owner of a new company. People already added stay as they are.
### Changed — staff commissions
- The staff and commissions pages show this month's commission apart from everything not paid out yet since the beginning.
- A commission payout says where the money came from: the open drawer (counted in its expected cash and shift report), the bank, or with the salary. Before, it always left the bank.
- Working inside one branch, the staff page lists that branch's people and what they did there.
### Fixed — invitations that WhatsApp does not deliver
- The Users page says the invitation was handed to WhatsApp, not that it arrived, and can show the link to send by hand. Only for someone with no password yet who belongs to this company alone; each showing is in the audit log.
### Changed — shops: the dashboard wears KUW1's look
- The website's night, blue and light grey instead of green and black, in light and dark mode; the falcon and the search open the first page. Green, amber and red still mean good, look and bad. Salons keep their colours (`frontend/src/styles/kuw1.css`).
- Signing in, choosing a password and choosing a company have the same look for everyone; a salon's own colours come back once it is open.
- The customer's screen beside the shops' till has it too, with the falcon to greet and to thank.
- The platform's console has the look too: KUW1's logo on a night menu, blue instead of green, and a menu that can be read in dark mode.
- A shop's customers see it when they pay, rate or open their reward card, with "shop" in the texts and no scissors on the stamps. A salon's customers see what they saw.
### Changed — pricing page
- The highlighted plan is marked "Recommended" instead of "Most popular".

### Added — social media marketing (off until the platform grants it to a company)
- A company connects its social accounts, writes a post with the help of AI, adds pictures, and publishes it now or at a set time, from one page. The work is done by an outside service (`SOCIAL_API_URL`, `SOCIAL_PARTNER_KEY`); while either is empty the page says it is not available.
- The owner starts it and agrees first. The service receives the company's name and what is written or uploaded there; nothing about customers, invoices or staff.
- Each company has its own encrypted key and monthly limits. A post whose confirmation was lost is never published again by itself.
- A newly connected account works only after the browser that approved it returns to the same session and company.
- When the subscription stops or the feature is removed, posts still scheduled are cancelled within minutes.
- One call to the service at a time, with short time limits, so a slow service cannot hold up the tills.

### Changed — the name is KUW1
- The dashboard, its sign-in page, e-mails, WhatsApp messages from the platform, the Excel export and the booking page say KUW1 in Arabic and in English. App packages, addresses, settings, stored keys and the legal pages keep their names; the installed apps follow with their next version.
- The apps are named KUW1 (the work app, now on handhelds), KUW1 POS (tablet, 1.8.7) and KUW1 Booking (customers) under their icon and inside. Package ids and signing are unchanged, so an update installs over the old app and keeps its data.

### Changed — requests from the site
- The WhatsApp message to the sales number holds what the person filled in: name, business, mobile, trade, branches, plan and notes. The privacy page says so.
- A request that our own form could not have sent is kept as "suspected spam" and messages nobody. After ten requests in an hour one message says that there are more.

### Added — the falcon site
- Every page opens on the lit stage with its own falcon and closes with one; product and industry pages are lists of falcons; icons and sharing pictures use the new wordmark.
- A home page after the owner's design: a scroll tour in four chapters with the falcon, and one falcon for each trade. No animation library; without JavaScript or with reduced motion the chapters are plain sections.
- The site speaks of shops as available: publish it only once the retail version is live.
- The site and five new blog articles, in Arabic and English, cover the safe and bank deposits, a manager's approval at the till, supplier statements and clearance, a product's history and stamp cards. The blog now speaks to shops as well as salons.
- The POS page shows a till, its drawer and a safe as a short film in steps: take the payment, then move the cash to the safe, with the expected cash changing beside it. It loads only when the visitor comes near it; without JavaScript or with reduced motion it is pictures. Source: `design/cash-drawer`.

### Fixed — goods sent back or charged late after a write-down or a move (shops)
- Goods sent back to the supplier after they were written down give back their own part of that loss; the pieces left keep their value. Goods of a later receipt are not concerned.
- When the goods that shared an average cost with a returned receipt have been moved to another place or branch, their value is corrected there instead of showing a profit.
- When written-down goods share a shelf with newer ones, sending the old ones back leaves the newer ones at their full cost.
- A return from a place that never held the product says that there is not enough stock, instead of a general error.
- A late cost of one or two fils over several places is split exactly.
- Freight or a dearer invoice on written-down goods is a loss at once, and a cheaper invoice lowers the loss: written-down goods never become worth more.
- An own payment method can only be settled up to its own payments on that date, not those of other methods sharing the account.
### Fixed — refund of a return on the website
- The refund is filled in by itself with what the customer is owed for the return. An empty amount is no longer accepted silently: the employee enters it or chooses "No refund now".
- A refund that was not recorded can be recorded later from the invoice ("Refund the customer"), never above what is owed and never while the same money is on its way back online. Cash leaves the drawer open at that moment, so that the count matches.
- An exchange gives back only what is still owed: money of the same invoice already on its way back online is left out.
- An invoice that owes the customer says so, and no longer offers to collect.
### Fixed — offline cash sales that arrive after the drawer was counted (docs/accounting/OFFLINE_RECONCILIATION.md)
- The same money is no longer in the drawer twice. A sale that certainly belongs to the shift uses up its overage by itself; any other waits on the offline receipts screen for a second person, and the month does not close until then.
- The shift report shows the receipts that arrived after the count and what is left of the difference. The count and the shift are never changed.
- A cash sale made without internet just after another till closed the drawer can now be posted.
### Added — till settings: every addition to the till has its own switch, off until the owner turns it on
- Salons: the invoice being prepared comes back after a reload or a closed page. Kept on the device for 12 hours, for that person and branch, without names or phones. If the sale had gone through and only its answer was lost, paying again gives the same invoice.
- Salons: the receipt prints and the drawer opens by themselves, as the printer's settings say.
- Both tills: buttons for the exact amount and the notes that cover it.
- Shops: up to three products often bought with the last one added, in stock and never restricted goods.
- Manager's card: every manager has a barcode card ready to print. Scanned at a cashier's till it allows a return, an exchange or a discount; by switch also removing items from the cart and closing the shift, with the manager's PIN where money moves. Each approval is recorded with the manager, the cashier and the amount. A lost card is stopped or replaced at once.
### Added — retail (docs/retail), every feature off until a company is given it
- Business activities, features by plan, and a set-up wizard for shops beside salons.
- Shop subscriptions can be paid by the year and have extra branches, tills and handhelds, with their own invoice lines and an invoice for the days left when added in mid-period. Salon invoices are unchanged.
- The profit on the sales report says that sales between midnight and 4 am count in the previous day's shift but on the new date in the books.
- Plans of their own for shops (Shop Basic, Pro, Chains), added with `manage.py shop_plans`; the console, set-up wizard, subscription screen and pricing page keep them apart from the salons' plans.
- The public site speaks to shops too: a wider home page, four landing pages (all shops, groceries, clothes, electronics) in both languages, and "shop" in the trial form. In a shop's dashboard the texts say "shop" instead of "salon".
- Products with variants, barcodes, units and price lists; import from Excel; a fast shop till with held sales, exchanges, quotations and offline selling.
- The product form is in parts (basics, units, prices, stock, more) with what every product needs first. A unit has a usual count, such as 12 for a carton: it is filled in when a product gets the unit, and the price follows the piece price until one is typed. A typed price is never overwritten.
- A product's page shows its average cost over all places and in each, the average after every movement, and what changed its cost or price without goods moving. Costs are only for people who may see them.
- Supplier accounts: every supplier's balance and statement (goods received, payments, returns), and a clearance to print and sign once nothing is left, or a balance confirmation until then.
- Shops: the pages are gathered in eight sections with a search, and the side menu shows only the section you are in. KUW1's logo is at the top, and its falcon brings each page in with a short animation (none for those who ask their device for less motion). Salons keep their menu.
- Shops: the pages a person opens stay open side by side under the top bar, up to ten. Each comes back with what was typed, filtered and scrolled. The till saves its own cart as before. A shop opens on its main branch, not the first by code.
- Every supplier has a number, given or chosen (3003), and a new product's code is that number and a serial of the supplier's own (30030001). Codes already in use stay; salons keep P0001.
- A page for each product with its history: sales and returns, purchases, adjustments, stocktakes and transfers, with the paper behind each and the balance after it.
- Warehouses, transfers, stocktakes, batches, expiry, serial numbers and warranty; purchase orders, returns to suppliers and landed cost.
- Offers, gift cards, store credit, credit limits; sales tax; retail reports and alerts; printers, scales, customer's screen; a handheld app.
- After the accounting review: a supplier return no longer shows a profit that is not there, late freight never lands on newer goods, damaged goods can be written down, an expired gift card can be given a later day, a settlement cannot be dated before its sales.
- The profit reports by product, category and branch call their figure "profit on sales", and show the cost of sales in the books beside it with the part no sale line explains. "Gross profit" is the income statement's only.
- Restricted goods (tobacco, energy drinks): the age the cashier confirms, where they may be sold, no discounts or points; drafts switched off. Expired or blocked batches cannot be sold even when picked by hand.
- Cash rules per activity and kind of place (no cash, whole sale, cash part), with a start date; drafts switched off until the platform turns them on. Salons keep their single limit.
### Added — KUW1 public website (docs/KUW1_MARKETING_ARCHITECTURE.md)
- The public site and blog carry the commercial brand KUW1 (Kuwait One, كويت ون). "Qassa" stays the internal name: code, database, API, apps and customer accounts are unchanged.
- 32 pages in Arabic and English: products, industries, features, pricing, integrations, hardware, demo, contact, about, security, help, questions and terms. Existing addresses keep working. What customers cannot use yet is labelled "Coming soon" or "Planned".
- Requests from the site also keep the type of business, product, current system, preferred contact method, language and first page of the visit. The same form sent twice within 24 hours is saved once. If a sales WhatsApp number and the platform number are set up, sales gets a message without personal details.
- Database: one additive migration, `platform.0012_lead_details`.
### Added — safe, bank deposits and the cashier's float (docs/accounting/TREASURY_ARCHITECTURE.md)
- Cash is moved between the drawer, the safe, petty cash, the bank and the owner. What leaves an open drawer lowers what is expected in it, so banking the day's cash is no longer a shortage. A deposit waits "on its way to the bank" until its slip is recorded.
- A cashier's move waits for a manager; a limit in the settings frees small ones and holds large ones for a second person.
- A shift opens with what the drawer held at the last count. A difference says where the money came from or went to, or waits for a manager. Older tills still open; their difference waits too.
- Expenses can be paid from petty cash. The shift report shows every movement of the drawer.
- `check_books` and the closing checklist now compare the drawer with the books: salons that opened with a float before this version will see it as a difference.
### Added — printing the statements
- Income statement, balance sheet, deferred revenue, frozen versions and trial balance print on A4 or save as PDF, with the company, the period and who printed them.
### Added — rewards programs, from the switch to the customer's card
- The owner turns rewards on or off, edits, pauses and publishes stamp cards and points programs, and shares a join link or QR code.
- Customers join from their phone with a WhatsApp code and get a web card with their balance.
- Members: search, add, stamp, give the reward, correct a balance, by permission.
- A sale never earns points twice: the salon's own points and a points program cannot run together.
### Added — cash limit per sale
- Platform settings: the largest sale that may be paid in cash (KWD 10 for salons in Kuwait). A sale above it takes no cash, not even part of it, at checkout or later. Off (0) until it is set; update the tills first, older ones show only a general error.
- A sale made without internet is kept and goes to the offline receipts for review.
### Added — public site for search engines (docs/website/SEO.md)
- The home page is plain HTML (Arabic at `/`, English at `/en`) with five landing pages; prices, trial length and contact details still come from the platform console, within a minute.
- Titles, descriptions, canonical and hreflang links, share images, structured data, `sitemap.xml`, `robots.txt`, `llms.txt`.
### Changed
- Test copy: `deploy/docker-compose.staging.yml` now starts (Redis and the web container stopped at boot), and seeds a made-up grocery (`seed_shop`).
- Public home page arrives whole for clients that do not ask for gzip.
- Sign-in: wrong passwords are also counted per account; after 20 within a quarter of an hour that account waits for the next one.
- Wrong addresses on the platform host return a real 404; sign-in and back-office pages are marked noindex.
- Signed-out visitors on a back-office address see the sign-in page (it was the marketing page).
- The offline till's saved page can no longer be replaced by a public page.
### Added — public blog
- `/blog` (Arabic) and `/blog/en` (English) on the platform address: plain HTML built from `content/blog`, with RSS and `sitemap-blog.xml`. How to write: `docs/website/BLOG.md`.
- Contact requests show where they came from: the page or article, the site before it and the campaign (`utm_*`). No cookies; the privacy policy and the form say so.
- Contact requests can be deleted for good from the platform console, as the privacy policy promises; the audit log keeps only the request's number.
### Added — Google Play and App Store
- Customer app: choose the salon by code or link, delete account, privacy link; store files, texts and answers in `docs/store`.
- Till: store builds without self-update, tablets only; iPad only on iOS.
### Added — what an accountant can check
- An accountant reads the cash drawer and its shift reports, and a new screen of supplier debts with their unpaid bills. Reading only.
### Changed
- Commissions, tips and supplier debts follow the member's branches, like the staff list.
### Added — reports for any dates
- Reports: yesterday, last month, or any dates up to a year; a period over 31 days is charted by month (the chart used to drop the earlier days).
### Fixed
- The stock account now equals the value of the shelves to the fils, and a finished product leaves nothing in it. Returned products go back at exactly the cost they left with.
- A year can no longer be closed before its last day (it stopped all sales). The next year opens by itself a month ahead.
- An entry made by an invoice, payment or other document can no longer be reversed from the journal screen. Expenses, assets and KNET/gateway settlements entered by mistake are cancelled on their own screen.
- Closing a month or a year shows a checklist first: some findings block it, others need a written reason. The month's figures are frozen with it.
- New report: deferred revenue (packages and booking deposits still owed), compared with the documents.
- The program link copied an API address; the reviews table showed a raw text key; the menu lit up two items at once.
- A return refuses the same invoice line twice. `check_books` lists returns above their line.
- Changing a product's price needs the price permission; purchase documents and what is owed to suppliers are no longer open to everyone who sees stock.
- A small coupon over many lines no longer gives a line a negative share; points, commissions and stock value on partial returns add up exactly.
- Reports: profit is now the income statement's (a package counts as its sessions are given); money collected and money owed to customers are shown apart.
- Accounting screens: a member of one branch no longer sees or reverses other branches' entries.
- The database refuses changes to recorded expenses, assets, sold packages, tip payouts and closed drawers. New read-only command: `check_books`.
- Customer app for Android could not reach the server (no INTERNET permission) and had the default Flutter icon.
- A new booking did not show in the bookings tab until the app was opened again.
- Commission, tip payout and stock adjustment: sending again after a lost connection no longer records them twice.
- After a lost connection the list is refreshed, and a new expense, asset or settlement is no longer refused with "request changed".
- Whoever approves drawer differences (finance manager) can now open the drawer screen and approve them.
- Number fields accept Arabic digits (١٢٫٥٠٠), and a wrong amount is explained.
- A member of one branch no longer sees accounting screens the server always refuses; their trial balance opens on their branch.
- Depreciation preview names the right first month; saved statements show the period in the right order.

Releases: bump `VERSION` on `main` (and add its section here); the Release workflow tags `vX.Y.Z` and publishes it.
### Changed — browser headers
- The back-office pages send the same browser headers as the API (`X-Frame-Options`, `X-Content-Type-Options`).

### Changed — privacy and account deletion pages
- Both pages say KUW1 instead of Qassa, in Arabic and English, and call the apps KUW1 Booking and KUW1 POS. The line that called KUW1 a trading name of Qassa is gone. What the pages promise is unchanged.
- The privacy page names the company that operates KUW1, and its address.
- The privacy page and the store answers cover the till's camera: it reads barcodes on the device, and Google's reader sends Google technical data on Android.

## [0.2.0] — 2026-10-30 (tag `v0.2.0` → 3031078)
### Added — dashboards, reports, settings (design screens v-home, v-rep, v-c-home, v-c-rep, v-set, v-p-set)
- Branch home (today, queue, latest invoices), company home (every branch today and this month), reports with branch comparison, best sellers, staff, payment methods, peak hours and a profit summary (cost-permission only).
- Salon receipt settings (header, footer, commercial registration) and CSV export of customers and invoices (audited).
- Platform settings: sales WhatsApp, support e-mail, site headline and trial length (no longer only environment variables).
- Customer app: points and active packages on the account screen.
- Staging-only test accounts without MFA (`E2E_PASSWORD`), closed when the variable is removed.
### Added — MOCI report
- Cash flow statement (indirect method, reconciled to the change in cash) and statement of changes in equity.
### Added — Offline till (D-013)
- The till keeps selling when the internet drops: catalogue snapshot in the browser, the app shell opens offline, every receipt numbered per device and HMAC-signed.
- Automatic sync when the connection returns: posted once, at the real sale time and drawer; promotions no longer valid are kept as reviewed discounts; conflicts can be retried; missing receipt numbers are reported.
- Offline receipts page for managers (review, retry, devices, missing numbers).
### Fixed
- The till header date used the device's time zone instead of Kuwait's.
### Added — Platform console and public site (D-010)
- Platform home with real figures (active/trial/past-due salons, MRR, invoiced per month, plan mix, renewals, open tickets).
- Monthly subscription invoices issued nightly (one per period), manual payment with reference, void with reason; overdue → past_due (never auto-suspended).
- Support tickets between salons and the platform team; owner notified on WhatsApp from the platform number when available.
- Leads from the public site's contact form (honeypot, 5/hour per IP); public site per the approved design with pricing from the live plans.
- Read-only, one-hour, audited "view as support" access with a written reason.
### Added — Phase 5 (accounting, D-011)
- Expenses paid or accrued, with later payment; fixed assets with monthly straight-line depreciation (example 12); KNET / gateway settlements (example 11).
- Income statement, balance sheet, period close (blocked by open drawers), reopen with reason, year-end closing entry.
- Frozen report versions with a SHA-256 fingerprint, immutable in the database.
### Added — Phase 6 (D-012)
- Automatic WhatsApp service messages from the salon's number: booking confirmation/change, reminder (1–48 h), receipt — opt-in customers only.
### Fixed
- Prices set between 00:00 and 04:00 Kuwait time were not sellable until the next business day.
- 50+ server error codes showed "unknown error"; every code now has a message (enforced by a test).
- Public site scrolled sideways on phones.
### Added — Phase 4 (stock, purchasing, loyalty, commissions)
- Products and stock per branch at weighted-average cost, never negative; adjustments with reason; stock moves log.
- Purchasing: goods receipt → supplier bill (must equal the receipt) → bank payment, with proposed journal entries.
- Session packages (contract liability, revenue per session used), coupons, loyalty points; all priced by the server (`/pos/quote`).
- Tips to a staff member (tips payable); commission % per staff member, accrued on net service value, reversed on returns, paid out by bank.
- Staff working hours and time off, enforced in booking and free slots; reschedule a booking.
- Returns can put products back in stock; receipts show tip and points.
- Users: invite / edit / resend; set-password page; forgot-password link.
- MOCI XBRL draft statements (financial position, profit or loss) with account mapping and CSV export (D-009).
### Removed
- Front-desk one-time customer login link (owner decision; see D-003).
### Added — customer app (D-006)
- Login first: phone + WhatsApp code (hashed, expiring, attempt-limited, throttled), registration with children.
- Booking flow per the approved design: service → branch (nearest suggested) → day/staff/time → who → confirm; my bookings with cancel; account with children.
- Branch location, opening hours and online-booking switch; free slots from hours and staff skills.
### Fixed
- Wrong OTP attempts were rolled back with the error and not counted (found by tests before release).
- Booking times shown in the device time zone instead of the salon's.
### Added — Phase 3 (operations)
- Bookings and walk-in queue on one board (waiting / on the chair / done), multi-service visits, PostgreSQL exclusion constraint against double-booking a staff member.
- Checkout (POS) priced by the server's price list, line discounts within the role limit, cash / KNET / transfer / split, credit sales with permission, printable receipt and WhatsApp link.
- Invoices list, collections on credit invoices, returns as credit notes with optional refund.
- Cash drawer shifts: one open drawer per branch, expected vs counted, variance approved by a second person.
- Automatic journal entries (proposed matrix, pending the accountant's review): invoice, receipts, refunds, credit notes, cash over/short.
- Issued invoices, payments and credit notes are immutable in the database.
- Customer app restyled on the approved design (Alexandria font, tokens, per-type logo).
### Added — Phase 2 (setup)
- Services and categories per business type; prices as dated rows (no backdating, DB constraint against overlaps, branch overrides).
- Staff with branches and skills (services they deliver).
- Customers (guardians) with beneficiaries (self / children); Kuwait phone normalisation; search by name, phone or child.
- Plans from the approved design (Basic 15, Pro 29, Chains 69 KWD) with branch/staff limits enforced on the server; platform staff change plan/status with an audited reason.
- Per-company customer app host: automatic subdomain, custom domain on plans that allow it (D-005).
- Back-office rebuilt on the approved design system (same CSS, Alexandria font, icons, themes per business type); platform console.
- Flutter customer app (`mobile/`), one app for all salons (D-001 picker): salon code / `?salon=` link → salon name, theme by business type (kids/men/women), active branches with call and WhatsApp; Arabic RTL / English LTR; same build serves as the per-salon PWA.
- `GET /api/v1/public/salons/<slug>`: public read-only salon profile (suspended salons hidden, throttled 60/min).
- `mobile/tool/build.sh`: debug/release builds stamped from `VERSION`; release refuses to build from an untagged commit.

## [0.1.0] — 2026-10-25 — Phase 1: foundation
### Added
- Shops: each section opens on a summary of its own: a few figures and short lists, each leading to its page. The server sends only what the member's permissions and branches allow. Salons are unchanged.
- Django 5.2 LTS backend: identity (Argon2, sessions, CSRF, login rate limit), TOTP MFA for sensitive roles.
- Multi-tenancy: tenant / legal entity / branch / membership; server-side tenant context; composite same-tenant foreign keys in PostgreSQL; per-branch business type (kids / men / women).
- Roles and permissions (25 permissions, 9 role templates) enforced on the server; branch scope.
- Append-only audit log with SHA-256 hash chain.
- Idempotency keys for financial POSTs; transactional outbox with retries; gap-free numbering.
- Accounting core: salon chart of accounts (47), fiscal years/periods, balanced posting, duplicate-event protection, immutable posted entries (DB triggers), reversals, period close/reopen, trial balance by branch.
- OpenAPI 3 spec; React 19 web shell (login + MFA, company & branches, manual journal entry, trial balance) with Arabic RTL / English LTR translation keys.
- `seed_dev` synthetic data (refuses to run in production).
- Platform finance department: the platform company's accountants open a customer's books for two hours with a written reason, review them and correct them (entries, reversals, cancelled documents, periods). Everything is in the customer's audit log. Posted entries are still never deleted.
### Decisions
- See `docs/DECISIONS.md` (D-001 store publishing, D-002 unofficial WhatsApp, D-003 WhatsApp OTP).
- D-004: work on `main`; release/debug version scheme; `/api/v1/version`; version shown in web console.
- Payment provider deferred to the end of the project (cash / card terminal / transfer recorded manually until then).
