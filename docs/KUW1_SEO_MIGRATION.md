# KUW1 search migration

No indexed address was removed or renamed. The site keeps its domain; the brand in titles and text changes.

## Previous addresses

| Address | Now |
|---|---|
| `/`, `/en` | Same address, new KUW1 home page |
| `/barber-pos`, `/ladies-salon-pos`, `/kids-salon-pos`, `/salon-booking`, `/salon-commissions` | Same address and copy, KUW1 design and name |
| `/en/` + the same five | Same |
| `/blog`, `/blog/en`, articles, categories, RSS | Same addresses, KUW1 name and design |
| `/privacy`, `/delete-account` | Same. App stores link to these |
| `/#price`, `/#feat`, `/#signup`, `/?from=…#signup` | Still work on the home page |
| `/#calc` | The no-show calculator is now at `/salon-booking#calc`. Our own links were updated. A fragment never reaches the server, so it cannot be redirected |
| `/login`, `/dashboard`, `/pay/…`, `/rate/…`, app and API addresses | Untouched |

## New addresses

26 new paths, each in `/ar/…` and `/en/…` (list in `docs/KUW1_MARKETING_ARCHITECTURE.md`).

## Redirects (all 301, in `deploy/nginx.conf.template`)

| From | To |
|---|---|
| `/ar` | `/` |
| `/solutions`, `/solutions/*`, `/pricing`, `/integrations`, `/hardware`, `/demo`, `/contact`, `/about`, `/security`, `/faq`, `/terms` | `/ar/…`, query kept |
| `/ar/` + the five salon pages | the page without `/ar` |
| `/ar/privacy`, `/en/privacy`, and the same for `delete-account` | without the prefix |
| `/ar/blog`, `/en/blog` | `/blog`, `/blog/en` |
| any page with a trailing `/` | without it (as before) |

`/support` is **not** redirected: it is an app screen. `/products` and `/features` give 404 without a language, so the app stays free to use those names.

## Canonical and languages

Each page is canonical to itself on `https://kuw1.com`. `hreflang` lists `ar`, `en` and `x-default` (Arabic). Extra addresses such as `www.kuw1.com` and `qassa.kuw1.com` point to the main one through the canonical.

## Sitemap

`/sitemap.xml` → `sitemap-pages.xml` and `sitemap-blog.xml`. It lists 60 pages plus the two policy pages. Left out and `noindex`: `terms` (legal review) and `solutions/restaurants` (not built), in both languages.

## Around deployment

1. Before: in Search Console, export the last three months of queries and pages for comparison.
2. Deploy backend and web together (`docs/KUW1_RELEASE_CHECKLIST.md`).
3. Check `/robots.txt`, `/sitemap.xml`, one old and one new page, and one redirect.
4. In Search Console, send the sitemap again and request indexing for `/`, `/en`, `/ar/pricing` and `/ar/products/pos`.
5. Update the site name in Google Business Profile and social accounts, if they exist.
6. Watch 404s and coverage for four weeks. A few weeks of movement for searches on the name "قصّة" is normal; the footer and `llms.txt` say KUW1 is its new name.
