# KUW1 brand guidelines

## Identity

| | |
|---|---|
| Name | KUW1 |
| Never write | Kuwait One, كويت ون, الكويت 1: the owner chose KUW1 alone, in Arabic too, to stay clear of the limits on trade names (Ministerial Decision 127 of 2023) and trademarks |
| Domain | kuw1.com |
| Category | Business Technology & Retail Management Solutions |
| Tagline | One Platform. Every Business. / منصة واحدة لكل أعمالك. |
| Position | One system that connects selling, stock, accounts, customers and reports. Not "a cashier app". |

KUW1 is the public commercial name. **Qassa** stays the internal product name: code, database, API, app package names, customer apps and old records. Never replace one with the other in bulk. Values live in `frontend/site/brand.ts`.

## Logo

The owner's wordmark: "kuw1" in Manrope Bold with two crossed bars before it, the "1" in blue. The shapes are in `frontend/site/logo.ts`. The icon is the crossed bars alone, white on blue.

Files are in `frontend/site/assets/brand/`:

| File | Use |
|---|---|
| `logo.svg` | Primary, on white or light grey |
| `logo-dark.svg` | On dark backgrounds, blue "1" |
| `logo-white.svg` | All white, on photos or colour |
| `logo-mono.svg`, `logo-mono-white.svg` | One colour: receipts, stamps, embroidery |
| `icon.svg`, `icon-48/192/512.png`, `apple-touch-icon.png` | Favicon and browser icons |
| `app-icon.svg`, `app-icon-1024.png` | App icon **concept**. The published apps still use their own icons. |
| `og-ar.png`, `og-en.png` | Social sharing, 1200 × 630 |

- Keep clear space of at least the width of one bar on every side.
- Smallest size: 60 px wide on screen, 15 mm in print. Below that use the icon.
- Do not recolour the "1", tilt or outline the logo, add effects, or write the name in Arabic letters inside it.

## Colour

Tokens are at the top of `frontend/site/site.css`; the blog reads the same ones.

| Token | Value | Use |
|---|---|---|
| `--night` / `--panel` | `#071426` / `#0F2745` | Dark sections and panels |
| `--blue` / `--sky` | `#1364E8` / `#6BA6FF` on dark | The "1", lines, focus ring, marks |
| `--action` / `--action-hover` | `#1364E8` / `#0F50BC` | Buttons with white text |
| `--link` | `#1157CF` | Links |
| `--bg` / `--soft` / `--line` | `#FFFFFF` / `#F3F7FC` / `#DDE7F3` | Backgrounds and borders |
| `--ink` / `--muted` | `#0C2040` / `#51657E` | Text |
| `--good` / `--warn` / `--bad` | `#22C55E` / `#F59E0B` / `#EF4444` | States |

Mix white, light grey and dark sections. A page has one or two dark sections, not more.

## Type

Manrope for English and numbers, Noto Sans Arabic for Arabic. Both are under the Open Font License and served from our own domain. Arabic uses more line height (1.8 against 1.6) and no negative letter spacing. Sizes scale with the screen (`--h1`, `--h2`).

## The falcon

One pose for each product and trade, in `frontend/site/assets/falcon/`, cut from the owner's pictures with `scripts/cut_falcon.py`. Which page shows which pose, and the colour of its light, is `STAGE` in `frontend/site/content/tour.ts`. Every page opens with the falcon on a lit disc over navy and closes with it beside the button. One falcon on a screen at a time, except where trades or products are listed. It never stands for a real person or customer.

## Images

Use real screenshots with sample data. State under the picture whether the screen is live or from the test version. No stock people, no invented customers, no competitor material. There are **no photographs yet**; see the release checklist.

## Voice

- Say what happens, in the owner's words: "Every shortage has a reason, a name and a date."
- State limits plainly. "Coming soon" when it is built but not released; "Planned" when it is not built.
- No percentages, customer counts, reviews, awards or certificates without proof.
- Arabic is written, not translated: clear standard Arabic with the words used in Kuwait (كاشير، كي نت، وردية، فرع).
- Money: three decimals, `16.000 KWD` / `16.000 د.ك`.

## Product names

Keep the names in Latin letters in both languages: KUW1 POS, KUW1 Inventory, KUW1 Accounting, KUW1 Loyalty, KUW1 Analytics, KUW1 Business, KUW1 Stock. They are parts of one platform, not separate purchases; the plans decide what is included.
