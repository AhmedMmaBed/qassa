# Online shops: how they run

Phases 1 to 3 of [PLAN.md](PLAN.md). Visitors see products, prices and whether they are available. Where the company turned orders on, they also order for delivery or pickup and pay on receipt. There is no online payment yet: it waits for KlickPay's production address.

| Part | Where |
|---|---|
| Shop details, listed products, photos | `backend/apps/storefront/models.py` |
| The company's screen | `/shop` in the back-office: `frontend/src/pages/OnlineShop.tsx`, `apps/storefront/api/views.py` |
| Visitors' pages | `apps/storefront/pages.py`, run by the `storefront` service with `qassa.shop_settings` |
| Cart, checkout and the customer's order page | `backend/apps/orders/pages.py`, run by the `checkout` service with `qassa.checkout_settings` |
| Orders in the back-office | `/orders`: `frontend/src/pages/Orders.tsx`, `apps/orders/api/views.py`, `apps/orders/services/` |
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
