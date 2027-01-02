# Online shops: how they run

Phases 1 to 4 of [PLAN.md](PLAN.md). Visitors see products, prices and whether they are available. Where the company turned orders on, they also order for delivery or pickup and pay on receipt. There is no online payment yet: it waits for KlickPay's production address.

| Part | Where |
|---|---|
| Shop details, listed products, photos | `backend/apps/storefront/models.py` |
| The company's screen | `/shop` in the back-office: `frontend/src/pages/OnlineShop.tsx`, `apps/storefront/api/views.py` |
| Visitors' pages | `apps/storefront/pages.py`, run by the `storefront` service with `qassa.shop_settings` |
| Cart, checkout and the customer's order page | `backend/apps/orders/pages.py`, run by the `checkout` service with `qassa.checkout_settings` |
| Orders in the back-office | `/orders`: `frontend/src/pages/Orders.tsx`, `apps/orders/api/views.py`, `apps/orders/services/` |
| What each kind of shop adds | `frontend/src/shop/Extras.tsx`; `apps/orders/services/slots.py`, `trade.py`, `quotes.py` |
| The editor | `/shop/design`: `frontend/src/pages/ShopDesign.tsx`, `apps/storefront/services/design.py` and `sections.py` |
| The six themes | `backend/apps/themes/builtin/`: `theme.json`, `style.css`, `templates/*.liquid`, the files a designer's theme will have. Five of them start from `basic` and hold only what differs |

## Rules
- **The shop's pages are a service of their own.** No sign-in, cookies, admin or API. Its database connection cannot write, and it gets none of the outside services' keys.
- **A domain of its own (D-026).** The service refuses to start on a domain that carries the back-office, and a company cannot take a shop address as its own domain.
- **A processor limit** (`cpus` in the compose files), and nginx keeps each page for a minute. Why: [LOAD.md](LOAD.md).
- **Price and stock are the till's:** the same price engine and the shelf of the branch the owner chose. Visitors see "in stock", "few left" or "sold out", never the quantity. Promotions, which depend on a whole cart, are not applied.
- **Never shown:** tobacco, energy drinks, a bundle that holds one, supplies, stopped products, and products of a stopped category.
- **A pharmacy cannot open a shop yet:** nothing in the system marks a medicine, so medicines could not be left out.
- **Before opening:** name, licence number, phone, address, returns policy and branch. The seller's details are at the foot of every page, written by the platform and not by the theme.

## Design
| Theme | Made for | What sets it apart |
|---|---|---|
| `basic` | Home, toys, stationery, any shop | Tiles of categories, then products |
| `atelier` | Clothes, shoes, sports | One tall picture, tall photos, sizes on the card |
| `fresh` | Groceries, bakeries, pets | Search first, small cards with an add button |
| `circuit` | Electronics, phones, watches, spare parts | Brands, wide cards, a table of details |
| `bloom` | Perfumes, beauty, flowers, jewellery | Arched pictures, a classic typeface |
| `depot` | Wholesale, building materials | Rows with code, state, price and quantity |

- **A shop opens with the theme of its activity,** already published. The company may choose any other.
- **The sections of the home page belong to the shop, not to the theme** (`sections.py`). Every theme draws every kind, so changing the theme loses nothing. A theme's own options are kept for the day it is chosen again.
- **One draft, and the last 20 published designs.** Visitors see only what is published. Going back makes an older design the draft; it is published like any other. Pictures and categories deleted since are left out.
- **Two people at once:** each save names the version it started from, and the later one is told to load the latest.
- **A preview is an address, `https://<shop>/_p/<key>/`,** that works for 4 hours, before the shop is open too. Only the back-office it was asked from may show it in a frame, nginx never keeps it, and nothing can be ordered from it. Whoever has the address sees the draft until it ends.
- **In `circuit`, a line of the product's description written "name: value" becomes a row** of the details table.
- **Up to** 15 sections and 40 pictures. A picture in the published design or in the draft cannot be deleted.
- **Not built:** pages of the company's own, and choosing what the menu holds. The menu is the categories that have products.

## Orders
- **The checkout is a third service (D-027).** It may write, so it renders no theme and loads no theme's style: a designer's file can neither hide a price nor read an address. No sign-in, admin or API there either.
- **The cart is the visitor's cookie:** product numbers and quantities, never a price. Everything is priced again on the server when the order is placed. If the total is not the one the visitor confirmed, they are shown the new one and asked again.
- **Goods are held at once,** out of what the till may sell. An order nobody accepted, or nobody collected, within the hours the company chose is cancelled by a task that runs every 5 minutes.
- **Placing an order writes nothing in the accounts,** and creates no customer: the phone number was not checked.

| Step | What happens |
|---|---|
| Accept, ready | Nothing but the state. A shop may skip both |
| Given to the driver | The ordinary invoice is issued, unpaid; the goods leave the stock; the customer owes the sum |
| The driver brings the money | An ordinary collection into the open shift |
| Not accepted at the door | A credit note for all of it, and the goods are back. For a part: a return on the invoice, then collect the rest |
| Collected from the branch | The invoice is issued and paid in one step |

- Handing over needs an open shift. "Orders: see and prepare" is a permission of its own; handing over and collecting need the till's, a refusal needs the one for returns.
- **Limits:** 3 waiting orders for a phone, 200 for a shop, 20 orders an hour from one address (`THROTTLE_SHOP_ORDER`), and the most cash the shop or the law allows at the door.
- **Not yet:** promotions and coupons in online orders, messages sent by themselves to the customer (there is a WhatsApp button), delivery companies.
- The delivery price is a line of the invoice, a product with the code `ONLINE-DELIVERY`.

## What each kind of shop adds
All of it is off until the company turns it on («مميزات إضافية» and «التفاصيل» of a product). Any shop may use any of it; the screen only marks what suits the activity (`SUITS` in `manage.py`).

| For | What |
|---|---|
| Clothes | A picture for each colour, size charts, and a sold-out size that is shown but cannot be chosen |
| Groceries | Adding from the list without leaving it, goods by weight, delivery times, what to do when something is missing, the same order again |
| Electronics | Specifications, up to 4 products side by side at `/compare/12-7-40`, warranty, and the serial when it is handed over |
| Gifts | Wrapping at a price, a message for the card, a chosen day |
| Home | Measures in the specifications, installation at a price, more branches to collect from |
| Wholesale | Prices only for customers with a link, prices by quantity, a smallest quantity, an order sheet at `/trade`, price requests |

- **Once a delivery time exists, a delivery order needs one.** `most` counts the open and delivered orders of that day; a cancelled one frees its place.
- **Changing an order while preparing it:** pieces may only go down, a weighed line may be 10% over (`OVER`), and a substitute needs the customer's consent at checkout and never costs more than the line it replaces. The order keeps what was first asked, and the customer's page shows both.
- **Another branch** brings its own shelf and its own prices. They are shown on the review page, before the customer confirms.
- **A trade link is a password.** It is shown once and only its hash is kept. A new link for the same customer ends the old one, and it works for 90 days in a browser. The order goes to that customer's account, whatever phone is typed. Prices come from price lists and customer groups.
- **Hidden prices are nowhere in the page:** not in the cart, the data for search engines or the WhatsApp text.
- **A price request reserves nothing and is not an order.** Answering it makes an ordinary quotation at prices a person typed (needs the feature `quotations`); without that feature it can only be closed. 3 open for a phone, 200 for a shop.
- Wrapping and installation are invoice lines, products with the codes `ONLINE-WRAP` and `ONLINE-INSTALL`.
- A product without a unit keeps the till's limit of 50 in a line. Give wholesale goods a unit.
- **Not built:** ordering by the carton, buying on credit, turning a quotation into an online order, and printing the gift card.

## Switching it on
1. Buy a domain that is not `kuw1.com`. Point `*.<domain>` at the server.
2. Set `QASSA_SHOP_DOMAIN=<domain>` in Coolify.
3. In `docker-compose.prod.yml`, give `web` a second label group beside `caddy_900`, with the domain written out because Coolify escapes `$`:
   ```yaml
   caddy_901: "https://*.<domain>"
   caddy_901.tls: internal
   caddy_901.reverse_proxy: "{{upstreams}}"
   ```
   As with `kuw1.com`, this certificate needs Cloudflare in front with SSL mode "Full".
4. Deploy, then grant the feature «البيع أونلاين» to one trial company from the platform console. It is in no plan until the owner decides which (PLAN.md, 11).
5. The company fills in the details, chooses products and opens the shop at `<its short name>.<domain>`.
6. To take orders: «البيع والتوصيل» on the same screen, with at least one delivery zone if it delivers. Do this after the accountant has answered (QUESTIONS.md).

Until step 2 both services run and answer "no shop at this address" to everything.
