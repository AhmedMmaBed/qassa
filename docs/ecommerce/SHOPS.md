# Online shops: how they run

Phase 1 of [PLAN.md](PLAN.md): a shop to look at. Visitors see products, prices and whether they are available, and order on WhatsApp. There is no cart and no payment yet.

| Part | Where |
|---|---|
| Shop details, listed products, photos | `backend/apps/storefront/models.py` |
| The company's screen | `/shop` in the back-office: `frontend/src/pages/OnlineShop.tsx`, `apps/storefront/api/views.py` |
| Visitors' pages | `apps/storefront/pages.py`, run by the `storefront` service with `qassa.shop_settings` |
| The first theme | `backend/apps/themes/builtin/basic/`: `theme.json`, `style.css`, `templates/*.liquid`, the files a designer's theme will have |

## Rules
- **A service of its own.** No sign-in, cookies, admin or API. Its database connection cannot write, and it gets none of the outside services' keys.
- **A domain of its own (D-025).** The service refuses to start on a domain that carries the back-office, and a company cannot take a shop address as its own domain.
- **A processor limit** (`cpus` in the compose files), and nginx keeps each page for a minute. Why: [LOAD.md](LOAD.md).
- **Price and stock are the till's:** the same price engine and the shelf of the branch the owner chose. Visitors see "in stock", "few left" or "sold out", never the quantity. Promotions, which depend on a whole cart, are not applied.
- **Never shown:** tobacco, energy drinks, a bundle that holds one, supplies, stopped products, and products of a stopped category.
- **A pharmacy cannot open a shop yet:** nothing in the system marks a medicine, so medicines could not be left out.
- **Before opening:** name, licence number, phone, address, returns policy and branch. The seller's details are at the foot of every page, written by the platform and not by the theme.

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

Until step 2 the service runs and answers "no shop at this address" to everything.
