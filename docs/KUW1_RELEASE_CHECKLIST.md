# KUW1 website release checklist

Branch `feature/kuw1-marketing-website`, checked on 26 December 2026. Not merged and not deployed.

The branch includes `feat/lead-source` ([PR 27](https://github.com/AhmedMmaBed/qassa/pull/27)), because the request form builds on it. Merging this branch brings PR 27 in too.

## Done

- [x] Brand config, logo set, tokens, fonts, social images
- [x] 32 pages × 2 languages, menus, footer, 404, blog in the same design
- [x] Request form, server checks, rate limit, bot field, no duplicates, message to sales without personal data
- [x] Prices read from Platform → Plans only
- [x] Events inside the page, with consent ready; no analytics connected
- [x] Titles, descriptions, canonical, hreflang, sitemap, structured data, redirects
- [x] Documentation

## Test results (local, production build behind nginx)

| Check | Result |
|---|---|
| Backend tests (PostgreSQL) | All pass, after merging `main` at `3b75337` |
| Frontend unit tests | 72 of 72 |
| nginx tests: every page, link, redirect, price, salon site | 16 of 16 |
| Type check, build, `makemigrations --check`, API schema | Clean |
| axe, WCAG 2.2 A/AA and best practice: 68 addresses at 390 and 1440 px, plus open menus and form errors | 0 findings |
| Overflow, clipped text, broken images, console errors at 320, 375, 390, 430, 768, 1024, 1440, 1920 px | 0 findings |
| Menus, tabs, language switch, form (empty, wrong, no connection, sent), plan choice, WhatsApp text, calculator, login link | Pass (Chromium) |
| App through the same nginx: sign in, 8 screens, one cash sale with its receipt | Pass; books stay balanced |
| Rolling back migrations 0010 and 0009, then forward again | Pass |
| Lighthouse mobile, simulated: `/`, `/en`, `/ar/pricing`, `/en/products/pos` | 100 in all four categories; LCP 0.8–1.4 s, CLS ≤ 0.001 |

**Not tested:** Safari and Firefox, real phones, screen readers with a person, the Docker image (CI builds it), real visitors' speed (LCP and INP at the 75th percentile need live traffic), WhatsApp delivery to a real number.

## Before going live: business information needed

| What | Where | Until then |
|---|---|---|
| Sales WhatsApp number, support email | Platform → Settings | Buttons are hidden; the form works |
| Platform WhatsApp connected | Platform | Sales gets no message; check Platform → Leads daily |
| Social accounts | `brand.ts` → `SOCIAL_LINKS` | Hidden |
| Lawyer's review of `/terms` | `content/pages.ts`, then remove it from the `noindex` list in `pages.ts` | Hidden from search |
| Company legal name, licence, address | about and terms pages | Not mentioned |
| Support hours | support page | The page gives no hours |
| Backup schedule and a tested restore | security page | The page promises nothing |
| Photographs of Kuwaiti shops with permission | — | Real screenshots only |

## Decisions for the owner

1. **Plan names.** The brief suggests Starter, Professional, Business, Enterprise. The site shows the names in Platform → Plans. Rename them there and checkout stays in step.
2. **Plan features.** Check that every line in the plans is really delivered, such as WhatsApp support or an account manager. The site repeats them.
3. **Retail pages.** On this branch they say "available". Publish only together with PR 13, after a try on real devices. The shop prices (Shop Basic, Pro, Chains) are approved for the test copy only.
4. **Restaurants.** Decided: the page is off the site until something is built.
5. **Analytics.** Which provider, if any. The privacy policy must change first.
6. **App name.** The apps, login page and customer messages still say Qassa, as the brief asked. Visitors meet both names; the footer explains it.

## Known issue, not from this work

`backend/apps/platform/api/console.py`, in the ticket reply: `send_platform_text` is called without `kind`, so the reply's WhatsApp message fails once the platform number is connected. Fix it separately.

## Pending integrations

Analytics provider, online payment merchant account, official WhatsApp (Meta) API, CRM export (leads are in the platform console).

## Deployment, after approval

1. Back up the database.
2. Merge to `main`. The usual release builds the backend and web images.
3. Run migrations: `platform.0009` (from PR 27) and `platform.0010`. They only add columns.
4. Deploy the backend **first**, then web: new pages ask the backend for the part `plans`.
5. If a CDN caches HTML, purge it.
6. Check `/`, `/en`, `/ar/pricing` (prices show), `/barber-pos`, `/pricing` (redirects), `/login`, a salon address, `/robots.txt`, `/sitemap.xml`.
7. Send one test request and find it in Platform → Leads.
8. Do one sale on a test account.
9. Follow "Around deployment" in `KUW1_SEO_MIGRATION.md`.

## Rollback

Roll back web and backend together: the price cards come from the backend and are styled for the new pages.

1. From the **new** backend image: `python manage.py migrate platform 0008`. The new columns have no database default, so old code cannot save requests while they exist. This deletes the source and extra details of requests received since; export Platform → Leads first if they matter. The requests themselves stay.
2. Put back the previous backend and web images.
3. The new addresses then give 404. Some browsers remember a 301 for a while; the salon pages, blog, login and salon sites are at the same addresses in both versions.
