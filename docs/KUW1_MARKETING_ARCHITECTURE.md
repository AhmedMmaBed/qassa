# KUW1 marketing site: how it is built

Plain HTML made at build time from `frontend/site`, served by nginx on the platform address only. No app code, session or tenant data is involved. Salon addresses (`*.kuw1.com`) are untouched.

## Routes

`/` is the Arabic home page and `/en` the English one, as before. New pages use `/ar/…` and `/en/…`.

| Group | Paths (after `/ar` or `/en`) |
|---|---|
| Main | `products` `solutions` `features` `pricing` `integrations` `hardware` `demo` `contact` `about` `security` `support` `faq` `terms` |
| Products | `products/` + `pos` `inventory` `accounting` `loyalty` `analytics` `business` `stock` |
| Industries | `solutions/` + `salons` `multi-branch` `retail` `supermarkets` `wholesale` `restaurants` |
| Published earlier | `barber-pos` `ladies-salon-pos` `kids-salon-pos` `salon-booking` `salon-commissions` (Arabic without a prefix) |
| Elsewhere | `/blog`, `/blog/en`, `/privacy`, `/delete-account` |

Login (`/login`) and every app, payment, rating and API address are as they were. Redirects: `docs/KUW1_SEO_MIGRATION.md`.

`terms` and `solutions/restaurants` are `noindex` and out of the sitemap: the first waits for legal review, the second describes something not built.

## Files in `frontend/site`

| File | Job |
|---|---|
| `brand.ts` | Name, taglines, social links, form switch, **what is released**, analytics address |
| `config.ts` | Languages and how an address is made |
| `content/*.ts` | All copy, Arabic and English side by side. The key is the path. `types.ts` lists the block kinds |
| `pages.ts` | Every page by path; menus, sitemap and build start here |
| `templates.tsx` | Header, footer, form, blocks, home page, structured data |
| `site.css`, `client.ts` | One stylesheet and one small script, inlined in each page |
| `ssi.ts` | The live pieces nginx fills in |
| `textfiles.ts` | `robots.txt`, sitemaps, `llms.txt` |
| `build.mjs` | Builds to `site-dist/`; assets go to `/site/<name>.<hash>.<ext>`, cached for a year |

**A standard page** is: hero (heading, text, screenshot, buttons), blocks in the order of its content file, questions, closing call to action. Blocks: `rows`, `grid`, `steps`, `pairs` (problem and answer), `shot`, `table`, `links`, `text`, `prices`.

**Add a page:** add an entry to a file in `content/`, link it from a menu or another page, and raise the page count in `deploy/test_nginx.py`.

**Release a product:** once its code is on main, set its flag in `RELEASED`. Labels, notices, buttons and structured data follow. Then edit by hand the status columns of the hardware and integrations tables in `content/pages.ts` and any sentence that says "test version", and update `docs/KUW1_FEATURE_VERIFICATION.md`.

## Live pieces

`/api/v1/public/site/<lang>/<part>` returns prices, trial length, the cheapest price, the optional headline, and contact details. nginx keeps each for a minute and serves the last known copy if the backend is down. Prices are therefore always those of Platform → Plans; none is written in the site's code. `plans` is the cards alone (home), `prices` adds the comparison (pricing page).

Contact email and WhatsApp come from Platform → Settings. Until they are set, the site shows the form only.

## Languages

Every text is an `{ ar, en }` pair, so a page cannot exist in one language only. The switcher opens the same page in the other language and stores the choice in `qassa.lang`, which the login page reads. We do not redirect visitors by browser language: search engines would see one version only.

## Requests (leads)

1. The form is on home, pricing, demo and contact. Links to it carry `?product=` and `?industry=`, and it selects them.
2. The browser checks the fields and shows the message under the field. Kuwait numbers are 8 digits; others need a country code. ٥٥٥ is accepted.
3. `POST /api/v1/public/leads` checks everything again. Unknown codes are dropped, never an error. Rate limit: the existing `lead` scope. Hidden field against bots.
4. The same content within 24 hours is saved once.
5. Staff see it in Platform → Leads, with product, current system, contact method, language, source site, campaign and first page.
6. If a sales WhatsApp number and the platform's own number are both set, an outbox message tells sales the request number. It has no name or phone in it.

A form sent without JavaScript reaches the same address and is saved, but the visitor sees the raw reply (as before this work).

## Events

`view_product` `view_solution` `view_pricing` `select_plan` `click_whatsapp` `click_book_demo` `start_demo_form` `submit_demo_form` `demo_form_error` `click_login` `click_get_started` `language_changed`

Each is a `kuw1:track` event on `document` with the page and the product or plan name. **Nothing leaves the page today.** To connect a provider, put its script address in `ANALYTICS.SCRIPT_URL`. Visitors are then asked; only after "Yes" is the script loaded and events pushed to `dataLayer`. Never add a form value to an event. Update the privacy policy first: it says no analytics are used.

`click_whatsapp` and `click_book_demo` are not sent from blog pages, which have their own small script.

## Search

Unique title and description per page, canonical, `hreflang` both ways, breadcrumbs, `Organization`, `WebPage` and `FAQPage` data that matches the visible text. `SoftwareApplication` with offers appears only on pages about something that can be bought today.

## Tests

`deploy/test_nginx.py` (all pages, links, redirects, prices, 404s, salon sites), `backend/tests/test_site_parts.py`, `backend/tests/test_platform_console.py`, `frontend/src/leadSource.test.ts`, `frontend/blog/build.test.mjs`.
